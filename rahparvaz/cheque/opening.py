"""Open cheques from an Excel sheet (onboarding, extends C4): the cheques the company already holds when its books open.

One sheet row is one cheque with the status it has on the opening date. The cheques are registered as *opening cheques*: they
post nothing themselves, because their balance comes with the opening entry (C4: the notes accounts with the person and the
cheque's Tafsili account). A column names the cheque's Tafsili account by code (``group/code``) so the sheet and the opening
entry agree; nothing is created for it. ``reconcile`` then ties the two together: each open cheque's balance on the account that
holds it, for its Tafsili account, must equal its amount.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from rahparvaz.cheque import (
	ALL_OPEN_STATUSES,
	FIRST_STATUS,
	IN_COLLECTION,
	IN_HAND,
	IN_LEGAL_ACTION,
	ISSUED,
	ISSUED_STATUS,
	LONG_TERM,
	RECEIVED,
	RETURNED,
	SHORT_TERM,
	is_open,
)
from rahparvaz.tafsili import numbering, settings
from rahparvaz.tafsili.sheet import cell_text, party_by_title
from rahparvaz.tafsili.text import normalize_text

HEADERS = {
	"cheque_type": ("type", "نوع"),
	"cheque_number": ("cheque number", "شماره چک"),
	"sayad_id": ("sayad id", "شناسه صیاد", "صیاد"),
	"amount": ("amount", "مبلغ"),
	"issue_date": ("issue date", "تاریخ صدور"),
	"due_date": ("due date", "تاریخ سررسید", "سررسید"),
	"agreement_date": ("agreement date", "تاریخ توافق"),
	"term": ("cheque term", "مدت", "مدت چک"),
	"bank_name": ("bank", "بانک"),
	"branch": ("branch", "شعبه"),
	"drawer_account_number": ("drawer account number", "شماره حساب"),
	"party_type": ("party type", "نوع طرف حساب"),
	"party": ("party", "طرف حساب"),
	"own_bank_account": ("company bank account", "حساب بانکی شرکت"),
	"status": ("status", "وضعیت"),
	"tafsili": ("tafsili account", "تفصیلی"),
	"remarks": ("remarks", "توضیحات"),
}
TYPES = {"received": RECEIVED, "دریافتنی": RECEIVED, "issued": ISSUED, "پرداختنی": ISSUED, "صادر شده": ISSUED}
# A cell is matched normalized (no half-space), so these texts are kept normalized too.
STATUSES = {
	normalize_text(text): status
	for text, status in {
		"in hand": IN_HAND,
		"نزد صندوق": IN_HAND,
		"in collection": IN_COLLECTION,
		"در جریان وصول": IN_COLLECTION,
		"returned": RETURNED,
		"برگشت‌خورده": RETURNED,
		"in legal action": IN_LEGAL_ACTION,
		"در اقدام حقوقی": IN_LEGAL_ACTION,
		"issued": ISSUED_STATUS,
		"صادر شده": ISSUED_STATUS,
	}.items()
}
TERMS = {
	normalize_text(text): term
	for text, term in {
		"short-term": SHORT_TERM,
		"کوتاه‌مدت": SHORT_TERM,
		"long-term": LONG_TERM,
		"بلندمدت": LONG_TERM,
		"بلند مدت": LONG_TERM,
	}.items()
}


def _columns(header):
	mapping = {}
	for index, name in enumerate(header or []):
		key = normalize_text(cell_text(name))
		for field, names in HEADERS.items():
			if key in {normalize_text(item) for item in names} and field not in mapping:
				mapping[field] = index
	missing = [
		field for field in ("cheque_type", "cheque_number", "amount", "due_date") if field not in mapping
	]
	if missing:
		frappe.throw(
			_("The sheet needs the columns {0}.").format(
				", ".join(_(HEADERS[field][0].title()) for field in missing)
			)
		)
	return mapping


def parse_date(value):
	"""A date cell: an Excel date, an ISO text, or a Jalali text such as 1405/08/28 (Persian digits accepted)."""
	if hasattr(value, "year") and hasattr(value, "month"):
		return getdate(value)
	text = cell_text(value)
	if not text:
		return None
	parts = [part for part in text.replace("-", "/").replace(".", "/").split("/") if part]
	if len(parts) != 3 or not all(part.isdigit() for part in parts):
		raise ValueError(_("{0} is not a date.").format(text))
	year, month, day = (int(part) for part in parts)
	if year < 1700:  # a Jalali year
		from rahparvaz.localization.calendar import from_jalali

		try:
			return from_jalali(year, month, day)
		except ValueError:
			raise ValueError(_("{0} is not a date.").format(text)) from None
	try:
		return getdate(f"{year:04d}-{month:02d}-{day:02d}")
	except Exception:
		raise ValueError(_("{0} is not a date.").format(text)) from None


def _leaf_by_code(company, text):
	"""The Tafsili account a ``group/code`` names, and its group; the group must take cheques."""
	group_code, _slash, code = cell_text(text).partition("/")
	group = frappe.db.get_value(
		"Tafsili Group", {"company": company, "group_code": group_code.strip(), "disabled": 0}, "name"
	)
	if not group or not code.strip().isdigit():
		frappe.throw(_("{0} is not a Tafsili account code (group/code).").format(text))
	if not frappe.db.exists(
		"Tafsili Group Master", {"parent": group, "parenttype": "Tafsili Group", "master_doctype": "Cheque"}
	):
		frappe.throw(_("Tafsili group {0} does not take cheques.").format(group_code.strip()))
	leaf = frappe.db.get_value(
		"Tafsili Leaf", {"tafsili_group": group, "code_number": numbering.to_number(code.strip())}, "name"
	)
	if not leaf:
		frappe.throw(_("Tafsili account {0} does not exist.").format(text))
	taken = frappe.db.get_value(
		"Tafsili Leaf Reference",
		{"parent": leaf, "parenttype": "Tafsili Leaf", "reference_doctype": "Cheque"},
		"reference_name",
	)
	if taken:
		frappe.throw(_("Tafsili account {0} already belongs to cheque {1}.").format(text, taken))
	return leaf


def prepare(company, rows):
	"""Check every row. Returns {"cheques": [...], "errors": [{row, message}]} (nothing is written)."""
	if not rows:
		frappe.throw(_("The sheet is empty."))
	mapping = _columns(rows[0])
	cheques, errors, used = [], [], set()
	for number, row in enumerate(rows[1:], start=2):
		cells = {field: (row[index] if index < len(row) else None) for field, index in mapping.items()}
		if not any(cell_text(value) for value in cells.values()):
			continue
		try:
			cheque = _row(company, cells)
			leaf = cheque["_leaf"]
			if leaf and leaf in used:
				frappe.throw(
					_("Tafsili account {0} is on another row of the sheet.").format(cells.get("tafsili"))
				)
			used.add(leaf)
			cheques.append({"row": number, **cheque})
		except (frappe.ValidationError, ValueError) as error:
			frappe.clear_last_message()
			errors.append({"row": number, "message": str(error)})
	return {"cheques": cheques, "errors": errors}


def _row(company, cells):
	cheque_type = TYPES.get(normalize_text(cell_text(cells.get("cheque_type"))))
	if not cheque_type:
		frappe.throw(
			_("{0} is not a cheque type (Received or Issued).").format(cell_text(cells.get("cheque_type")))
		)
	status = (
		STATUSES.get(normalize_text(cell_text(cells.get("status"))))
		if cell_text(cells.get("status"))
		else FIRST_STATUS[cheque_type]
	)
	if not status:
		frappe.throw(
			_("{0} is not a status an opening cheque can have.").format(cell_text(cells.get("status")))
		)
	term = (
		TERMS.get(normalize_text(cell_text(cells.get("term"))))
		if cell_text(cells.get("term"))
		else SHORT_TERM
	)
	if not term:
		frappe.throw(
			_("{0} is not a cheque term (Short-Term or Long-Term).").format(cell_text(cells.get("term")))
		)
	party_type = cell_text(cells.get("party_type")) or ("Customer" if cheque_type == RECEIVED else "Supplier")
	party = cell_text(cells.get("party"))
	if not party:
		frappe.throw(_("The cheque needs a party."))
	if not (frappe.db.exists("DocType", party_type) and frappe.db.exists(party_type, party)):
		party = party_by_title(party_type, party)
	amount, due, issued = (
		flt(cell_text(cells.get("amount")).replace(",", "")),
		parse_date(cells.get("due_date")),
		parse_date(cells.get("issue_date")),
	)
	if not due:
		frappe.throw(_("The cheque needs a due date."))
	own = cell_text(cells.get("own_bank_account")) or None
	if own and not frappe.db.exists("Bank Account", own):
		own = frappe.db.get_value(
			"Bank Account", {"account_name": own, "company": company, "is_company_account": 1}, "name"
		)
		if not own:
			frappe.throw(
				_("{0} is not a bank account of {1}.").format(
					cell_text(cells.get("own_bank_account")), company
				)
			)
	leaf = _leaf_by_code(company, cells["tafsili"]) if cell_text(cells.get("tafsili")) else None
	return {
		"_leaf": leaf,
		"doc": {
			"doctype": "Cheque",
			"company": company,
			"cheque_type": cheque_type,
			"opening_balance": 1,
			"status": status,
			"cheque_number": cell_text(cells.get("cheque_number")),
			"sayad_id": cell_text(cells.get("sayad_id")),
			"amount": amount,
			"issue_date": issued or due,
			"due_date": due,
			"agreement_date": parse_date(cells.get("agreement_date")),
			"term": term,
			"transaction_date": issued or due,
			"bank_name": cell_text(cells.get("bank_name")),
			"branch": cell_text(cells.get("branch")),
			"drawer_account_number": cell_text(cells.get("drawer_account_number")),
			"party_type": party_type,
			"party": party,
			"own_bank_account": own,
			"remarks": cell_text(cells.get("remarks")) or None,
		},
	}


def import_open_cheques(company, rows, dry_run=True):
	"""Check the sheet and, unless ``dry_run``, register the cheques. Everything is one savepoint."""
	frappe.has_permission("Cheque", "create", throw=True)
	frappe.get_doc("Company", company).check_permission("read")
	checked = prepare(company, rows)
	result = {
		"dry_run": bool(dry_run),
		"rows": len(checked["cheques"]),
		"errors": list(checked["errors"]),
		"cheques": [],
	}
	frappe.db.savepoint("cheque_opening_import")
	try:
		for item in checked["cheques"]:
			if result["errors"] and not dry_run:
				break
			try:
				doc = frappe.get_doc(item["doc"]).insert()
			except (frappe.ValidationError, ValueError) as error:
				frappe.clear_last_message()
				result["errors"].append({"row": item["row"], "message": str(error)})
				continue
			if item["_leaf"]:
				leaf = frappe.get_doc("Tafsili Leaf", item["_leaf"])
				leaf.append("references", {"reference_doctype": "Cheque", "reference_name": doc.name})
				leaf.save()
			if not dry_run and not result["errors"]:
				doc.submit()
			result["cheques"].append(
				{"row": item["row"], "cheque": doc.name, "tafsili_account": item["_leaf"]}
			)
	except Exception:
		frappe.db.rollback(save_point="cheque_opening_import")
		raise
	if dry_run or result["errors"]:
		frappe.db.rollback(save_point="cheque_opening_import")
		if result["errors"] and not dry_run:
			result["cheques"] = []
	else:
		frappe.db.release_savepoint("cheque_opening_import")
	return result


def reconcile(company, as_on=None):
	"""Each open opening cheque against the ledger: [{cheque, status, account, expected, actual, difference}] for the ones that differ.

	An opening cheque must have its amount on the account that holds it (by its status) for its Tafsili account; a cheque
	without a Tafsili account is checked against the account's whole balance only by the report reader, so it is listed as
	``unconnected``.
	"""
	from rahparvaz.cheque import vouchers

	problems = []
	for cheque in frappe.get_all(
		"Cheque",
		filters={
			"company": company,
			"opening_balance": 1,
			"docstatus": 1,
			"status": ["in", ALL_OPEN_STATUSES],
		},
		fields=["name", "status", "amount", "cheque_type"],
		order_by="due_date, name",
	):
		if not is_open(cheque.cheque_type, cheque.status):
			continue
		doc = frappe.get_doc("Cheque", cheque.name)
		leaf = frappe.db.get_value(
			"Tafsili Leaf Reference",
			{"reference_doctype": "Cheque", "reference_name": cheque.name, "parenttype": "Tafsili Leaf"},
			"parent",
		)
		account = vouchers.holding_account(doc)
		if not leaf:
			problems.append(
				{
					"cheque": cheque.name,
					"status": cheque.status,
					"account": account,
					"expected": flt(cheque.amount),
					"actual": None,
					"difference": None,
					"note": "unconnected",
				}
			)
			continue
		sign = -1 if cheque.cheque_type == ISSUED else 1
		condition = "and posting_date <= %(as_on)s" if as_on else ""
		on_leaf = " or ".join(f"`{column}` = %(leaf)s" for column in settings.layer_fieldnames())
		actual = (
			flt(
				frappe.db.sql(
					f"select ifnull(sum(debit - credit), 0) from `tabGL Entry` where account = %(account)s and is_cancelled = 0 and ({on_leaf}) {condition}",  # nosec B608 - column names come from settings, values bound
					{"account": account, "leaf": leaf, "as_on": as_on},
				)[0][0]
			)
			* sign
		)
		if abs(actual - flt(cheque.amount)) > 0.005:
			problems.append(
				{
					"cheque": cheque.name,
					"status": cheque.status,
					"account": account,
					"expected": flt(cheque.amount),
					"actual": actual,
					"difference": actual - flt(cheque.amount),
					"note": "",
				}
			)
	return problems
