"""Iranian chart-of-accounts templates (HK-A11 in docs/hamkaran_gap_analysis.md; roadmap C1).

A template is a JSON file in ``templates/``: a tree of accounts, each with its number, name and the settings the app gives an
account (ERPNext's account type and category, the expense nature, the balance nature, the cash-flow item, the memorandum flag)
and its roles. ``base.json`` holds what every template shares and is never offered itself; an activity's template names it in
``extends`` and lists what it changes (``change``, by account number), adds (``add``, under a parent number) or removes
(``remove``).

Values are inherited down the tree as on a real chart: an account without its own value takes its parent's. Every account
number is unique within a template, which is how the creation step finds the accounts again.

A **role** says what an account is for:

* ``COMPANY_ROLES``: a default account field of the Company (ERPNext's and, with HRMS, the payroll payable and employee advance
  accounts), filled when the company is created;
* ``CHEQUE_ROLES``: the company's rows in Cheque Settings;
* ``EXPENSE_CLAIM_ROLE``: the account of every Expense Claim Type for the company;
* ``STORED_ROLES``: kept on the account itself (``ROLE_FIELD``), for what ERPNext has no field for: the year-end accounts, VAT,
  payroll (HK-P4).
"""

import copy
import json
import os

import frappe
from frappe import _
from frappe.utils.caching import request_cache

TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "templates")
COUNTRY = "Iran"

ROLE_FIELD = "rahparvaz_account_role"

# Company field: (root types allowed, account type required). The requirements are ERPNext's own (Company's
# validate_default_accounts) and HRMS's; the creation step checks them before it sets a field.
COMPANY_ROLES = {
	"default_receivable_account": (("Asset",), "Receivable"),
	"default_payable_account": (("Liability",), "Payable"),
	"default_cash_account": (None, "Cash"),
	"default_income_account": (("Income",), None),
	"default_expense_account": (("Expense",), None),
	"round_off_account": (("Expense", "Income"), None),
	"write_off_account": (("Expense",), None),
	"exchange_gain_loss_account": (("Expense", "Income"), None),
	"unrealized_exchange_gain_loss_account": (("Expense", "Income", "Equity", "Liability"), None),
	"accumulated_depreciation_account": (("Asset",), "Accumulated Depreciation"),
	"depreciation_expense_account": (("Expense",), "Depreciation"),
	"disposal_account": (("Income", "Expense"), None),
	"capital_work_in_progress_account": (None, "Capital Work in Progress"),
	"asset_received_but_not_billed": (None, "Asset Received But Not Billed"),
	"default_inventory_account": (None, "Stock"),
	"stock_adjustment_account": (("Expense",), "Stock Adjustment"),
	"stock_received_but_not_billed": (("Liability",), "Stock Received But Not Billed"),
	"default_operating_cost_account": (("Expense",), None),
	# HRMS
	"default_payroll_payable_account": (("Liability",), None),
	"default_employee_advance_account": (("Asset",), None),
}
# Template role: the role of a row of Cheque Settings.
CHEQUE_ROLES = {
	"notes_receivable": "Notes Receivable",
	"notes_in_collection": "Notes In Collection",
	"returned_cheques": "Returned Cheques",
	"notes_payable": "Notes Payable",
	"cheques_in_legal_action": "Cheques in Legal Action",
	"written_off_cheques": "Written-Off Cheques",
	"long_term_notes_receivable": "Long-Term Notes Receivable",
	"long_term_notes_in_collection": "Long-Term Notes In Collection",
	"long_term_notes_payable": "Long-Term Notes Payable",
}
EXPENSE_CLAIM_ROLE = "expense_claim"
STORED_ROLES = (
	"Profit and Loss Summary",
	"Closing and Opening",
	"Retained Earnings",
	"VAT Input",
	"VAT Output",
	"VAT Non-recoverable",
	"Wages Expense",
	"Employer Insurance Expense",
	"Social Security Payable",
	"Salary Tax Payable",
	"Employee Loans",
	"Savings Fund Payable",
	"Payroll Rounding",
	"Eid Provision Expense",
	"Eid Provision",
	"Severance Provision Expense",
	"Severance Provision",
	"Leave Pay Provision Expense",
	"Leave Pay Provision",
)
ROLES = (*COMPANY_ROLES, *CHEQUE_ROLES, EXPENSE_CLAIM_ROLE, *STORED_ROLES)

# Template key: what it is. Inherited keys pass from an account to those below it that do not set their own.
INHERITED_KEYS = (
	"category",
	"expense_nature",
	"nature",
	"control",
	"cash_flow",
	"look_through",
	"memorandum",
)
OWN_KEYS = ("number", "name", "root_type", "account_type", "group", "roles", "children")
KEYS = (*OWN_KEYS, *INHERITED_KEYS)


def _read(name):
	path = os.path.join(TEMPLATE_DIR, f"{name}.json")
	with open(path, encoding="utf-8") as handle:
		return json.load(handle)


def _files():
	return sorted(fname[:-5] for fname in os.listdir(TEMPLATE_DIR) if fname.endswith(".json"))


@request_cache
def templates():
	"""{template name: resolved template} of every template offered (not ``abstract``), by ``sequence``: the wizard selects
	the first one."""
	offered = [data for data in map(_read, _files()) if not data.get("abstract")]
	offered.sort(key=lambda data: data.get("sequence", 99))
	return {data["name"]: resolve(data) for data in offered}


def template_names(country=None):
	"""The names of the templates offered for ``country`` (all of them without one)."""
	return [name for name, data in templates().items() if not country or data.get("country") == country]


def is_template(name):
	return bool(name) and name in templates()


def get_template(name):
	"""The resolved template, a deep copy the caller may change."""
	if not is_template(name):
		frappe.throw(_("{0} is not a chart template of this app.").format(name))
	return copy.deepcopy(templates()[name])


def resolve(data):
	"""The template with its ``extends`` applied: a full tree under ``accounts``."""
	data = copy.deepcopy(data)
	parent_name = data.pop("extends", None)
	if not parent_name:
		data.setdefault("accounts", [])
		return data
	accounts = resolve(_read(parent_name))["accounts"]
	by_number = {account["number"]: account for account in walk(accounts)}
	for number, values in (data.pop("change", None) or {}).items():
		_known(number, by_number, data)
		by_number[number].update(values)
	for parent, children in (data.pop("add", None) or {}).items():
		_known(parent, by_number, data)
		by_number[parent].setdefault("children", []).extend(children)
		by_number.update({account["number"]: account for account in walk(children)})
	removed = set(data.pop("remove", None) or ())
	for number in removed:
		_known(number, by_number, data)
	data["accounts"] = _without(accounts, removed)
	return data


def _known(number, by_number, data):
	if number not in by_number:
		frappe.throw(
			_("Chart template {0} names account {1}, which its base does not have.").format(
				data["name"], number
			)
		)


def _without(accounts, removed):
	result = []
	for account in accounts:
		if account["number"] in removed:
			continue
		if account.get("children"):
			account["children"] = _without(account["children"], removed)
		result.append(account)
	return result


def walk(accounts, parent=None):
	"""Every account of the tree, parents before children."""
	for account in accounts:
		yield account
		yield from walk(account.get("children") or (), account)


def effective(accounts, inherited=None):
	"""[(account, parent number or None, {inherited key: value})], with each account's values after inheritance (and its
	top account's ``root_type``)."""
	result = []

	def visit(children, parent_number, values):
		for account in children:
			own = dict(values)
			own.update({key: account[key] for key in INHERITED_KEYS if key in account})
			if account.get("root_type"):
				own["root_type"] = account["root_type"]
			result.append((account, parent_number, own))
			visit(account.get("children") or (), account["number"], own)

	visit(accounts, None, dict(inherited or {}))
	return result


def is_group(account):
	return bool(account.get("children") or account.get("group"))


def erpnext_tree(template):
	"""The template as ERPNext's ``create_charts(custom_chart=...)`` reads it: the account name as the key, and only the keys
	ERPNext knows (any other key would become a child account). Our own settings are set afterwards, by account number."""

	def node(account, root):
		result = {"account_number": account["number"]}
		if root:
			result["root_type"] = account["root_type"]
		if account.get("account_type"):
			result["account_type"] = account["account_type"]
		children = account.get("children") or ()
		if is_group(account) and not children:
			result["is_group"] = 1
		for child in children:
			result[child["name"]] = node(child, False)
		return result

	return {account["name"]: node(account, True) for account in template["accounts"]}


def problems(template):
	"""What is wrong with a resolved template, as a list of messages (empty when it is sound)."""
	from rahparvaz.accounting import nature
	from rahparvaz.financial_reporting import cash_flow
	from rahparvaz.financial_reporting.classification import EXPENSE_NATURES, shipped_category_names

	found = []
	numbers = set()
	categories = shipped_category_names()
	stored = {}
	single = {}
	for account, parent, values in effective(template["accounts"]):
		number = account.get("number")
		label = f"{number} {account.get('name')}"
		unknown = set(account) - set(KEYS)
		if unknown:
			found.append(f"{label}: unknown keys {sorted(unknown)}")
		if not number or not account.get("name"):
			found.append(f"{label}: an account needs a number and a name")
		if number in numbers:
			found.append(f"{label}: the number is used twice")
		numbers.add(number)
		if parent is None and account.get("root_type") not in (
			"Asset",
			"Liability",
			"Equity",
			"Income",
			"Expense",
		):
			found.append(f"{label}: a top account needs a root type")
		if parent is not None and "root_type" in account:
			found.append(f"{label}: only a top account has a root type")
		if values.get("category") and values["category"] not in categories:
			found.append(f"{label}: unknown category {values['category']}")
		if values.get("expense_nature") and values["expense_nature"] not in EXPENSE_NATURES:
			found.append(f"{label}: unknown expense nature {values['expense_nature']}")
		if values.get("nature") and values["nature"] not in nature.NATURES:
			found.append(f"{label}: unknown balance nature {values['nature']}")
		if values.get("control") and values["control"] not in nature.CONTROLS:
			found.append(f"{label}: unknown nature control {values['control']}")
		if values.get("cash_flow") and values["cash_flow"] not in cash_flow.ITEM_NAMES:
			found.append(f"{label}: unknown cash-flow item {values['cash_flow']}")
		for role in account.get("roles") or ():
			if role not in ROLES:
				found.append(f"{label}: unknown role {role}")
			elif is_group(account):
				found.append(f"{label}: a group cannot have the role {role}")
			elif role in STORED_ROLES:
				if number in stored:
					found.append(f"{label}: an account keeps one role only ({stored[number]}, {role})")
				stored[number] = role
			if role in COMPANY_ROLES:
				roots, account_type = COMPANY_ROLES[role]
				if roots and values.get("root_type") not in roots:
					found.append(f"{label}: role {role} needs root type {' or '.join(roots)}")
				if account_type and account.get("account_type") != account_type:
					found.append(f"{label}: role {role} needs account type {account_type}")
			if role in single:
				found.append(f"{label}: role {role} is also on {single[role]}")
			single.setdefault(role, number)
	return found


def validate_account_role(doc, method=None):
	"""Account ``validate``: a stored role belongs to one ledger account of the company."""
	role = doc.get(ROLE_FIELD)
	if not role:
		return
	if doc.is_group or doc.get("is_memorandum"):
		frappe.throw(_("Only a ledger account that carries balances can have the role {0}.").format(_(role)))
	other = frappe.db.get_value(
		"Account", {"company": doc.company, ROLE_FIELD: role, "name": ("!=", doc.name or "")}, "name"
	)
	if other:
		frappe.throw(_("Account {0} already has the role {1} in this company.").format(other, _(role)))
