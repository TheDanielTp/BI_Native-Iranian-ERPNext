"""Opening balances from an Excel sheet (roadmap C4): account, the Tafsili accounts of each layer, party, debit, credit.

One sheet row is one line of the opening balance: the account (its code or its name), the Tafsili account of each layer
(``9501/1001``, or just the code when the layer accepts one account with it), the party for a receivable or payable account,
a cost center, the debit or the credit. The rows are completed and checked exactly as a voucher would be (a person derived
from the party, a mandatory layer refused with the reason), the whole sheet must balance, and the lines are posted as Journal
Entries of the type Opening Entry in chunks that ERPNext submits at once (more than 100 rows is queued in the background), each
balanced against the temporary opening account so the chunks net to zero together. The result is tied out against the sheet,
account by account and Tafsili account by Tafsili account.

Only balance-sheet accounts can be in an opening entry (ERPNext refuses profit and loss there); a company that starts in the middle
of a year carries the year's income and expense in the closing/opening tools of phase H.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from rahparvaz.tafsili import completion, settings
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.text import normalize_digits, normalize_text

CHUNK = 90
HEADERS = {
	"account": ("account", "حساب", "کد حساب", "account code", "کد"),
	"party_type": ("party type", "نوع طرف حساب", "نوع طرف‌حساب"),
	"party": ("party", "طرف حساب", "طرف‌حساب"),
	"cost_center": ("cost center", "مرکز هزینه"),
	"debit": ("debit", "بدهکار", "بدهکار"),
	"credit": ("credit", "بستانکار"),
	"remarks": ("remarks", "توضیحات", "شرح"),
}


def _columns(header):
	"""{field: index} from the header row; Tafsili columns are 'Tafsili 1'..N (or 'تفصیلی ۱')."""
	mapping = {}
	for index, name in enumerate(header or []):
		key = normalize_text(_text(name))
		for field, names in HEADERS.items():
			if key in {normalize_text(item) for item in names} and field not in mapping:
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


def _text(value):
	if value is None:
		return ""
	if isinstance(value, float) and value.is_integer():
		value = int(value)
	return normalize_digits(str(value)).strip()


def _amount(value):
	text = _text(value).replace(",", "").replace("٬", "")
	if not text:
		return 0.0
	try:
		return flt(text)
	except Exception:
		raise ValueError(_("{0} is not a number.").format(text)) from None


def template_rows():
	"""The header of the sheet: account, the Tafsili columns, party, cost center, debit, credit, remarks."""
	layers = [f"Tafsili {layer}" for layer in range(1, settings.max_layers() + 1)]
	return [["Account", *layers, "Party Type", "Party", "Cost Center", "Debit", "Credit", "Remarks"]]


def resolve_account(company, text):
	"""The ledger account a code or a name stands for in this company."""
	text = _text(text)
	if not text:
		frappe.throw(_("The account is empty."))
	for filters in ({"account_number": text}, {"name": text}, {"account_name": text}):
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
		if len(found) == 1:
			account = found[0]
			if account.is_group:
				frappe.throw(_("{0} is a group: post to a ledger account.").format(text))
			if account.is_memorandum:
				frappe.throw(
					_("{0} is a memorandum account: it has its own opening in the memorandum ledger.").format(
						text
					)
				)
			if account.disabled:
				frappe.throw(_("{0} is disabled.").format(text))
			# The sheet's amounts are in the company's currency; an account in another currency needs its own amount and
			# rate, which the sheet does not have.
			company_currency = frappe.get_cached_value("Company", company, "default_currency")
			if account.account_currency and account.account_currency != company_currency:
				frappe.throw(
					_(
						"{0} is in {1}: enter the opening balance of a foreign-currency account by hand, with its exchange rate."
					).format(text, account.account_currency)
				)
			if account.report_type != "Balance Sheet":
				frappe.throw(
					_(
						"{0} is an income or expense account: an opening entry carries balance-sheet accounts only."
					).format(text)
				)
			return account
		if len(found) > 1:
			frappe.throw(_("{0} matches more than one account.").format(text))
	frappe.throw(_("Account {0} does not exist in company {1}.").format(text, company))


def prepare(company, rows):
	"""Check every row. Returns {"lines": [...], "errors": [{row, message}], "debit", "credit"} (nothing is written)."""
	if not rows:
		frappe.throw(_("The sheet is empty."))
	mapping = _columns(rows[0])
	lines, errors = [], []
	for number, row in enumerate(rows[1:], start=2):
		cells = {field: (row[index] if index < len(row) else None) for field, index in mapping.items()}
		if not any(_text(value) for value in cells.values()):
			continue
		try:
			lines.append({"row": number, **_line(company, cells)})
		except (frappe.ValidationError, ValueError) as error:
			frappe.clear_last_message()
			errors.append({"row": number, "message": str(error)})
	debit = round(sum(line["debit"] for line in lines), 6)
	credit = round(sum(line["credit"] for line in lines), 6)
	return {"lines": lines, "errors": errors, "debit": debit, "credit": credit}


def _line(company, cells):
	account = resolve_account(company, cells.get("account"))
	debit, credit = _amount(cells.get("debit")), _amount(cells.get("credit"))
	if (debit > 0) == (credit > 0):
		frappe.throw(_("Exactly one of debit and credit must be filled, with a positive amount."))
	if debit < 0 or credit < 0:
		frappe.throw(_("Amounts must be positive."))
	explicit = {}
	for layer in range(1, settings.max_layers() + 1):
		text = _text(cells.get(f"tafsili_{layer}"))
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
	party_type, party = _text(cells.get("party_type")), _text(cells.get("party"))
	if account.account_type in ("Receivable", "Payable") and not party:
		frappe.throw(_("{0} needs a party.").format(account.name))
	if party and not party_type:
		party_type = (
			"Customer"
			if account.account_type == "Receivable"
			else "Supplier"
			if account.account_type == "Payable"
			else ""
		)
	if party and (not party_type or not frappe.db.exists(party_type, party)):
		party = _party_by_title(party_type, party)
	cost_center = _text(cells.get("cost_center")) or None
	result = completion.complete_row(
		company,
		account.name,
		explicit,
		{"party_type": party_type or None, "party": party or None, "cost_center": cost_center},
		completion.STAGE_A,
	)
	if result.problem:
		frappe.throw(result.problem.message)
	return {
		"account": account.name,
		"party_type": party_type or None,
		"party": party or None,
		"cost_center": cost_center,
		"debit": debit,
		"credit": credit,
		"values": result.values,
		"typed": explicit,
		"filled": sorted(result.filled),
		"remarks": _text(cells.get("remarks")) or None,
	}


def _party_by_title(party_type, text):
	if not party_type or not frappe.db.exists("DocType", party_type):
		frappe.throw(_("{0} is not a party type.").format(party_type or _("The party type")))
	title_field = {"Customer": "customer_name", "Supplier": "supplier_name", "Employee": "employee_name"}.get(
		party_type, "name"
	)
	found = frappe.get_all(party_type, filters={title_field: text}, pluck="name", limit_page_length=2)
	if len(found) != 1:
		frappe.throw(
			_("Party {0} {1} does not exist (or matches more than one).").format(_(party_type), text)
		)
	return found[0]


def temporary_account(company):
	"""The company's temporary opening account (ERPNext's 'Temporary Opening'), if it has one ledger account of that type."""
	found = frappe.get_all(
		"Account",
		filters={"company": company, "account_type": "Temporary", "is_group": 0, "disabled": 0},
		pluck="name",
		limit_page_length=3,
	)
	return found[0] if len(found) == 1 else None


def import_opening(company, rows, posting_date, temp_account=None, dry_run=True):
	"""Check the sheet and, unless ``dry_run``, post it. Returns the check, the vouchers made and the tie-out."""
	frappe.has_permission("Journal Entry", "create", throw=True)
	checked = prepare(company, rows)
	temp_account = temp_account or temporary_account(company)
	problems = list(checked["errors"])
	if abs(checked["debit"] - checked["credit"]) >= _tolerance(company):
		problems.append(
			{
				"row": None,
				"message": _(
					"Debit {0} and credit {1} of the sheet differ by {2}: an opening balance must balance."
				).format(
					checked["debit"], checked["credit"], round(abs(checked["debit"] - checked["credit"]), 6)
				),
			}
		)
	if not temp_account:
		problems.append({"row": None, "message": _("Choose the temporary opening account.")})
	result = {
		"dry_run": bool(dry_run),
		"rows": len(checked["lines"]),
		"errors": problems,
		"debit": checked["debit"],
		"credit": checked["credit"],
		"vouchers": [],
		"tie_out": None,
		"entries": -(-len(checked["lines"]) // CHUNK) if checked["lines"] else 0,
	}
	if dry_run or problems:
		return result
	posting_date = getdate(posting_date)
	frappe.db.savepoint("tafsili_opening_import")
	try:
		for start in range(0, len(checked["lines"]), CHUNK):
			result["vouchers"].append(
				_post(company, checked["lines"][start : start + CHUNK], posting_date, temp_account)
			)
		result["tie_out"] = tie_out(company, checked["lines"], result["vouchers"], temp_account)
	except Exception:
		frappe.db.rollback(save_point="tafsili_opening_import")
		raise
	frappe.db.release_savepoint("tafsili_opening_import")
	return result


def _tolerance(company):
	from rahparvaz.tafsili.health import tolerance

	return tolerance(company)


def _post(company, lines, posting_date, temp_account):
	doc = frappe.new_doc("Journal Entry")
	doc.update(
		{
			"company": company,
			"posting_date": posting_date,
			"voucher_type": "Opening Entry",
			"is_opening": "Yes",
			"user_remark": _("Opening balances imported from Excel"),
		}
	)
	debit = credit = 0.0
	for line in lines:
		row = {
			"account": line["account"],
			"party_type": line["party_type"],
			"party": line["party"],
			"cost_center": line["cost_center"],
			"debit_in_account_currency": line["debit"],
			"credit_in_account_currency": line["credit"],
			"user_remark": line["remarks"],
		}
		for layer, leaf in line[
			"typed"
		].items():  # what the sheet named; the voucher derives the rest as it always does
			row[f"tafsili_{layer}"] = leaf
		doc.append("accounts", row)
		debit += line["debit"]
		credit += line["credit"]
	difference = round(debit - credit, 6)
	if difference:
		doc.append(
			"accounts",
			{
				"account": temp_account,
				"debit_in_account_currency": -difference if difference < 0 else 0,
				"credit_in_account_currency": difference if difference > 0 else 0,
			},
		)
	doc.insert()
	doc.submit()
	return doc.name


def tie_out(company, lines, vouchers, temp_account):
	"""The sheet against the ledger of the vouchers made.

	Each account's total, and its balance on every Tafsili account the sheet named or derived, must be reproduced by the ledger;
	the temporary account must net to zero. What the voucher added on its own (a cost center's Tafsili account the sheet did not
	mention) is reported, not refused: the company's rules fill it as they do for any voucher.
	"""
	count = settings.max_layers()
	expected = {}
	for line in lines:
		amount = round(line["debit"] - line["credit"], 6)
		for key in _marginals(
			line["account"], [line["values"].get(layer) or "" for layer in range(1, count + 1)]
		):
			expected[key] = round(expected.get(key, 0.0) + amount, 6)
	columns = [f"tafsili_{layer}" for layer in range(1, count + 1)]
	selected = ", ".join(f"ifnull(`{column}`, '')" for column in columns)
	grouped = ", ".join(f"`{column}`" for column in columns)
	actual, temporary = {}, 0.0
	for row in frappe.db.sql(
		f"select account, {selected}, sum(debit - credit) from `tabGL Entry` "  # nosec B608 - column names come from settings
		f"where voucher_type = 'Journal Entry' and voucher_no in %s and is_cancelled = 0 group by account, {grouped}",
		(tuple(vouchers),),
	):
		amount = round(flt(row[-1]), 6)
		if row[0] == temp_account:
			temporary += amount
			continue
		for key in _marginals(row[0], list(row[1:-1])):
			actual[key] = round(actual.get(key, 0.0) + amount, 6)
	differences = [key for key in expected if abs(expected[key] - actual.get(key, 0.0)) > 0.005]
	if differences or abs(temporary) >= _tolerance(company):
		shown = "; ".join(
			f"{key[0]}{' / ' + key[2] if key[2] else ''}: {expected[key]} -> {actual.get(key, 0.0)}"
			for key in sorted(differences)[:5]
		)
		frappe.throw(
			_(
				"The ledger does not match the sheet: {0} differences ({1}); the temporary account nets {2}."
			).format(len(differences), shown, temporary)
		)
	added = [key for key in actual if key not in expected]
	return {
		"accounts": len({key[0] for key in expected}),
		"temporary_net": temporary,
		"added_by_rules": len(added),
	}


def _marginals(account, values):
	"""(account, 0, '') for the account's total and (account, layer, leaf) for each Tafsili account on the row."""
	yield (account, 0, "")
	for layer, leaf in enumerate(values, start=1):
		if leaf:
			yield (account, layer, leaf)
