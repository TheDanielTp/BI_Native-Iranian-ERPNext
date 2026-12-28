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

from rahparvaz.tafsili import settings, sheet

CHUNK = 90


def template_rows():
	"""The header of the sheet: account, the Tafsili columns, party, cost center, debit, credit, remarks."""
	layers = [f"Tafsili {layer}" for layer in range(1, settings.max_layers() + 1)]
	return [["Account", *layers, "Party Type", "Party", "Cost Center", "Debit", "Credit", "Remarks"]]


def prepare(company, rows):
	"""Check every row. Returns {"lines": [...], "errors": [{row, message}], "debit", "credit"} (nothing is written)."""
	return sheet.read_rows(rows, lambda cells: _line(company, cells))


def _line(company, cells):
	account = sheet.resolve_account(company, cells.get("account"))
	text = sheet.cell_text(cells.get("account"))
	if account.is_memorandum:
		frappe.throw(
			_("{0} is a memorandum account: it has its own opening in the memorandum ledger.").format(text)
		)
	if account.report_type != "Balance Sheet":
		frappe.throw(
			_(
				"{0} is an income or expense account: an opening entry carries balance-sheet accounts only."
			).format(text)
		)
	return sheet.posting(company, account, cells)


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
			"project": line["project"],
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
