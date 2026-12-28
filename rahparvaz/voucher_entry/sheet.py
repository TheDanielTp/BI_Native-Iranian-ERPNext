"""The rows of a voucher from an Excel sheet, and a voucher's rows as a sheet of the same shape.

The sheet is read by the parser of the opening balances (``tafsili/sheet.py``), so both take the same columns. Rows on
memorandum accounts go to the voucher's memorandum section. The form adds the checked rows to the open voucher, where the person
can still change them; nothing is saved here and the file is not kept.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from rahparvaz.tafsili import settings, sheet
from rahparvaz.tafsili.completion import auto_bits
from rahparvaz.tafsili.leaves import leaf_labels


def read(company, rows):
	"""Check the sheet's rows. Returns {"accounts", "memorandum_accounts": [row values], "errors", "debit", "credit",
	"memorandum_debit", "memorandum_credit"}."""
	currency = frappe.get_cached_value("Company", company, "default_currency")
	checked = sheet.read_rows(rows, lambda cells: _line(company, currency, cells))
	result = {
		"accounts": [],
		"memorandum_accounts": [],
		"errors": checked["errors"],
		"debit": 0.0,
		"credit": 0.0,
		"memorandum_debit": 0.0,
		"memorandum_credit": 0.0,
	}
	for line in checked["lines"]:
		memorandum = line["table"] == "memorandum_accounts"
		result[line["table"]].append(line["values"])
		prefix = "memorandum_" if memorandum else ""
		result[f"{prefix}debit"] += line["debit"]
		result[f"{prefix}credit"] += line["credit"]
	return result


def _line(company, currency, cells):
	account = sheet.resolve_account(company, cells.get("account"))
	memorandum = bool(cint(account.is_memorandum))
	if memorandum and any(
		sheet.cell_text(cells.get(field)) for field in ("party_type", "party", "cost_center", "project")
	):
		frappe.throw(
			_("{0} is a memorandum account: its rows have no party, cost center or project.").format(
				account.name
			)
		)
	posting = sheet.posting(
		company, account, cells, {} if memorandum else _form_defaults(company, account.name)
	)
	values = {f"tafsili_{layer}": leaf for layer, leaf in posting["values"].items() if leaf}
	values.update({"account": account.name, "tafsili_auto": auto_bits(posting["filled"])})
	if memorandum:
		values.update({"debit": posting["debit"], "credit": posting["credit"], "remark": posting["remarks"]})
	else:
		values.update(
			{
				"account_type": account.account_type,
				"account_currency": account.account_currency or currency,
				"exchange_rate": 1,
				"party_type": posting["party_type"],
				"party": posting["party"],
				"cost_center": posting["cost_center"],
				"project": posting["project"],
				"bank_account": _bank_account(company, account.name),
				"debit_in_account_currency": posting["debit"],
				"credit_in_account_currency": posting["credit"],
				"debit": posting["debit"],
				"credit": posting["credit"],
				"user_remark": posting["remarks"],
			}
		)
	return {
		"table": "memorandum_accounts" if memorandum else "accounts",
		"debit": posting["debit"],
		"credit": posting["credit"],
		"values": {key: value for key, value in values.items() if value not in (None, "")},
	}


def _form_defaults(company, account):
	"""What the form sets on a new row by itself."""
	from erpnext import get_default_cost_center

	return {
		"cost_center": get_default_cost_center(company),
		"bank_account": _bank_account(company, account),
	}


def _bank_account(company, account):
	return frappe.db.get_value("Bank Account", {"account": account, "company": company}, cache=True) or None


def header():
	"""The headings, in the user's language: the parser reads them back in either language."""
	layers = [_("Tafsili {0}").format(layer) for layer in range(1, settings.max_layers() + 1)]
	return [
		_("Account"),
		*layers,
		_("Party Type"),
		_("Party"),
		_("Cost Center"),
		_("Project"),
		_("Debit"),
		_("Credit"),
		_("Description"),
	]


def write(company, accounts, memorandum_accounts):
	"""The heading row and one row per voucher row (both tables), with codes where there is a code."""
	rows = [
		*({**row, "description": row.get("user_remark")} for row in accounts),
		*({**row, "description": row.get("remark")} for row in memorandum_accounts),
	]
	numbers = dict(
		frappe.get_all(
			"Account",
			filters={"company": company, "name": ("in", [row.get("account") for row in rows] or [""])},
			fields=["name", "account_number"],
			as_list=True,
			limit_page_length=0,
		)
	)
	fields = [f"tafsili_{layer}" for layer in range(1, settings.max_layers() + 1)]
	labels = leaf_labels(row.get(field) for row in rows for field in fields)
	result = [header()]
	for row in rows:
		leaves = [labels.get(row.get(field)) for field in fields]
		result.append(
			[
				numbers.get(row.get("account")) or row.get("account") or "",
				*(leaf.code if leaf else "" for leaf in leaves),
				row.get("party_type") or "",
				row.get("party") or "",
				row.get("cost_center") or "",
				row.get("project") or "",
				_side(row, "debit"),
				_side(row, "credit"),
				row.get("description") or "",
			]
		)
	return result


def _side(row, side):
	"""An amount in the company's currency (the memorandum rows and the rows of a one-currency voucher have no other)."""
	amount = flt(row.get(side) or 0)
	return (int(amount) if amount.is_integer() else amount) if amount else ""
