"""Posting rows from an Excel sheet: what the opening-balance import and the rows of a voucher share.

One sheet row is one posting: the account (its code or its name), the Tafsili account of each layer (``9501/1001``, or just the
code when the layer accepts one account with it), the party, the cost center, the debit or the credit, the description. The
headings are read in Persian or in English, in any order. A row is completed and checked exactly as a voucher's row would be.
"""

import math

import frappe
from frappe import _

from rahparvaz.tafsili import completion, settings
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.text import normalize_digits, normalize_text

HEADERS = {
	"account": ("account", "حساب", "کد حساب", "account code", "کد"),
	"party_type": ("party type", "نوع طرف حساب", "نوع طرف‌حساب"),
	"party": ("party", "طرف حساب", "طرف‌حساب"),
	"cost_center": ("cost center", "مرکز هزینه"),
	"project": ("project", "پروژه"),
	"debit": ("debit", "بدهکار", "بدهکار"),
	"credit": ("credit", "بستانکار"),
	"remarks": ("remarks", "description", "توضیحات", "شرح"),
}


def columns(header):
	"""{field: index} from the header row; Tafsili columns are 'Tafsili 1'..N (or 'تفصیلی ۱')."""
	mapping = {}
	known = {
		field: {normalize_text(name) for name in (*names, _(names[0].title()))}
		for field, names in HEADERS.items()
	}
	for index, name in enumerate(header or []):
		key = normalize_text(cell_text(name))
		for field, names in known.items():
			if key in names and field not in mapping:
				mapping[field] = index
		for layer in range(1, settings.HARD_MAX_LAYERS + 1):
			if key in (f"tafsili {layer}", f"تفصیلی {layer}"):
				mapping[f"tafsili_{layer}"] = index
	missing = [field for field in ("account", "debit", "credit") if field not in mapping]
	if missing:
		frappe.throw(
			_("The sheet needs the columns {0}.").format(
				", ".join(_(HEADERS[field][0].title()) for field in missing)
			)
		)
	return mapping


def cell_text(value):
	"""A cell as text with Latin digits: a code, a number, a word that is looked up."""
	return normalize_digits(written_text(value))


def written_text(value):
	"""A cell as the person wrote it, Persian digits included."""
	if value is None:
		return ""
	if isinstance(value, float) and value.is_integer():
		value = int(value)
	return str(value).strip()


def _spellings(value):
	"""A name as written, then with Latin digits: a record's name can hold either («انبار ۲»)."""
	return dict.fromkeys(filter(None, (written_text(value), cell_text(value))))


def cell_amount(value):
	text = cell_text(value).replace(",", "").replace("٬", "").replace("٫", ".")
	if not text:
		return 0.0
	try:
		number = float(text)
	except ValueError:
		number = math.nan
	if not math.isfinite(number):
		raise ValueError(_("{0} is not a number.").format(text))
	return number


def read_rows(rows, line):
	"""Check every row after the header with ``line(cells)``. Returns {"lines", "errors": [{row, message}], "debit", "credit"}."""
	if not rows:
		frappe.throw(_("The sheet is empty."))
	mapping = columns(rows[0])
	lines, errors = [], []
	for number, row in enumerate(rows[1:], start=2):
		cells = {field: (row[index] if index < len(row) else None) for field, index in mapping.items()}
		if not any(cell_text(value) for value in cells.values()):
			continue
		try:
			lines.append({"row": number, **line(cells)})
		except (frappe.ValidationError, ValueError) as error:
			frappe.clear_last_message()
			errors.append({"row": number, "message": str(error)})
	return {
		"lines": lines,
		"errors": errors,
		"debit": round(sum(row["debit"] for row in lines), 6),
		"credit": round(sum(row["credit"] for row in lines), 6),
	}


def resolve_account(company, text):
	"""The ledger account a code or a name stands for in this company."""
	spellings = _spellings(text)
	text = cell_text(text)
	if not text:
		frappe.throw(_("The account is empty."))
	for filters in (
		{"account_number": text},
		*({field: name} for field in ("name", "account_name") for name in spellings),
	):
		found = frappe.get_all(
			"Account",
			filters={"company": company, **filters},
			fields=[
				"name",
				"is_group",
				"is_memorandum",
				"report_type",
				"account_type",
				"disabled",
				"account_currency",
			],
			limit_page_length=2,
		)
		if len(found) > 1:
			frappe.throw(_("{0} matches more than one account.").format(text))
		if found:
			account = found[0]
			if account.is_group:
				frappe.throw(_("{0} is a group: post to a ledger account.").format(text))
			if account.disabled:
				frappe.throw(_("{0} is disabled.").format(text))
			# The sheet's amounts are in the company's currency; an account in another currency needs its own amount and
			# rate, which the sheet does not have.
			company_currency = frappe.get_cached_value("Company", company, "default_currency")
			if account.account_currency and account.account_currency != company_currency:
				frappe.throw(
					_(
						"{0} is in {1}: enter a row on a foreign-currency account by hand, with its exchange rate."
					).format(text, account.account_currency)
				)
			return account
	frappe.throw(_("Account {0} does not exist in company {1}.").format(text, company))


def posting(company, account, cells, defaults=None):
	"""One checked posting on ``account`` (from ``resolve_account``). ``defaults`` holds what the form would set by itself on the
	row (its cost center, its bank account)."""
	defaults = defaults or {}
	debit, credit = cell_amount(cells.get("debit")), cell_amount(cells.get("credit"))
	if debit < 0 or credit < 0:
		frappe.throw(_("Amounts must be positive."))
	if (debit > 0) == (credit > 0):
		frappe.throw(_("Exactly one of debit and credit must be filled, with a positive amount."))
	explicit = _typed_leaves(account, cells)
	party_type, party = _party(account, cells)
	cost_center = _company_record(company, "Cost Center", cells.get("cost_center")) or defaults.get(
		"cost_center"
	)
	project = _company_record(company, "Project", cells.get("project"))
	result = completion.complete_row(
		company,
		account.name,
		explicit,
		{
			"party_type": party_type,
			"party": party,
			"cost_center": cost_center,
			"project": project,
			"bank_account": defaults.get("bank_account"),
		},
		completion.STAGE_A,
	)
	if result.problem:
		frappe.throw(result.problem.message)
	return {
		"account": account.name,
		"party_type": party_type,
		"party": party,
		"cost_center": cost_center,
		"project": project,
		"debit": debit,
		"credit": credit,
		"values": result.values,
		"typed": explicit,
		"filled": sorted(result.filled),
		"remarks": written_text(cells.get("remarks")) or None,
	}


def _typed_leaves(account, cells):
	explicit = {}
	for layer in range(1, settings.max_layers() + 1):
		text = cell_text(cells.get(f"tafsili_{layer}"))
		if not text:
			continue
		if layer not in rules.get_layers(account.name):
			frappe.throw(
				_("Account {0} has no Tafsili layer {1}, but the sheet names {2}.").format(
					account.name, layer, text
				)
			)
		leaf = rules.resolve_leaf(account.name, layer, text)
		if not leaf:
			frappe.throw(
				_("{0} is not a Tafsili account that layer {1} of {2} takes (or it is ambiguous).").format(
					text, layer, account.name
				)
			)
		explicit[layer] = leaf
	return explicit


def _party(account, cells):
	party_type, party = cell_text(cells.get("party_type")), cell_text(cells.get("party"))
	if account.account_type in ("Receivable", "Payable") and not party:
		frappe.throw(_("{0} needs a party.").format(account.name))
	if not party:
		return None, None
	party_type = _party_type(party_type) or {"Receivable": "Customer", "Payable": "Supplier"}.get(
		account.account_type, ""
	)
	spellings = _spellings(cells.get("party"))
	if not party_type or not frappe.db.exists("Party Type", party_type):
		frappe.throw(_("{0} is not a party type.").format(party_type or _("The party type")))
	named = next((name for name in spellings if frappe.db.exists(party_type, name)), None)
	return party_type, named or party_by_title(party_type, *spellings)


def _party_type(text):
	"""The party type a cell names, by its own name or by its name in the user's language."""
	if not text or frappe.db.exists("Party Type", text):
		return text
	return next((name for name in frappe.get_all("Party Type", pluck="name") if _(name) == text), text)


def party_by_title(party_type, *spellings):
	"""The one party with this title, written in any of these ways."""
	if not party_type or not frappe.db.exists("DocType", party_type):
		frappe.throw(_("{0} is not a party type.").format(party_type or _("The party type")))
	title_field = {"Customer": "customer_name", "Supplier": "supplier_name", "Employee": "employee_name"}.get(
		party_type, "name"
	)
	found = frappe.get_all(
		party_type, filters={title_field: ("in", spellings)}, pluck="name", limit_page_length=2
	)
	if len(found) != 1:
		frappe.throw(
			_("Party {0} {1} does not exist (or matches more than one).").format(_(party_type), spellings[0])
		)
	return found[0]


def _company_record(company, doctype, value):
	"""The cost center or project a cell names, by its name or its title, or None for an empty cell."""
	spellings = _spellings(value)
	if not spellings:
		return None
	title = {"Cost Center": "cost_center_name", "Project": "project_name"}[doctype]
	for filters in ({field: name} for field in ("name", title) for name in spellings):
		if doctype == "Cost Center":
			filters = {**filters, "company": company}
		found = frappe.get_all(doctype, filters=filters, pluck="name", limit_page_length=2)
		if len(found) == 1:
			return found[0]
	frappe.throw(
		_("{0} {1} does not exist (or matches more than one).").format(_(doctype), next(iter(spellings)))
	)
