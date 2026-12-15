"""Review and complete the classification of a company's accounts for the performance statements.

At the Moein level it lists every income and expense ledger account, and every other account
that carries one of the app's categories, with its function category, its expense nature,
where they come from (the account itself or its Kol) and its activity in the period. At the
Kol level it lists the accounts the Moein accounts take their classification from, so a
chart is classified with a few entries. Accounts that would be missing from or misplaced in
a statement come first.

The Cash Flow view does the same for the cash-flow item (financial_reporting/cash_flow.py): every
account cash can move against, other than cash and bank, or its Kol.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt

from rahparvaz.accounting.document_kinds import KINDS, exclusion_sql
from rahparvaz.financial_reporting.classification import (
	EXPENSE_NATURES,
	NATURE_FIELD,
	PERFORMANCE_ROOT_TYPES,
	shipped_category_names,
)
from rahparvaz.financial_reporting.inheritance import OWN_FIELD
from rahparvaz.utils.permissions import and_match_condition

KOL, MOEIN = "Kol", "Moein"

UNCLASSIFIED = "Unclassified"
NO_NATURE = "No Expense Nature"
ROOT_MISMATCH = "Category Root Mismatch"
FOREIGN_CATEGORY = "Category Outside Iranian Set"
DISABLED_WITH_POSTINGS = "Disabled With Postings"
CLASSIFIED = "Classified"
# Most serious first: the order rows are sorted in.
STATUSES = (ROOT_MISMATCH, UNCLASSIFIED, FOREIGN_CATEGORY, NO_NATURE, DISABLED_WITH_POSTINGS, CLASSIFIED)
CASH_FLOW = "Cash Flow"
NO_CASH_FLOW_ITEM = "No Cash Flow Item"
CASH_FLOW_STATUSES = (NO_CASH_FLOW_ITEM, CLASSIFIED)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	level = filters.get("level") or MOEIN
	if filters.get("classification") == CASH_FLOW:
		rows = cash_flow_rows(filters.company, level, filters.get("from_date"), filters.get("to_date"))
		columns, statuses = cash_flow_columns(level), CASH_FLOW_STATUSES
	else:
		rows = (kol_rows if level == KOL else review_rows)(
			filters.company, filters.get("from_date"), filters.get("to_date")
		)
		columns, statuses = get_columns(level), STATUSES
	if cint(filters.get("only_issues")):
		rows = [row for row in rows if row["status"] != CLASSIFIED]
	return columns, rows, None, None, _summary(rows, statuses)


def _status(account, category_roots, iranian, count=0):
	category = account.account_category
	if category and category_roots.get(category) != account.root_type:
		return ROOT_MISMATCH
	if account.root_type in PERFORMANCE_ROOT_TYPES and not category:
		return UNCLASSIFIED
	if category and category not in iranian:
		return FOREIGN_CATEGORY
	if account.root_type == "Expense" and not account.expense_nature:
		return NO_NATURE
	if account.disabled and count:
		return DISABLED_WITH_POSTINGS
	return CLASSIFIED


def _sources(company):
	"""{account: the account its classification is set on}: itself, or the nearest parent
	that set it (inheritance.py)."""
	accounts = {
		row.name: row
		for row in frappe.get_all(
			"Account",
			filters={"company": company},
			fields=["name", "parent_account", OWN_FIELD, "account_category", NATURE_FIELD],
		)
	}
	sources = {}

	def source(name):
		if name in sources:
			return sources[name]
		row = accounts[name]
		if cint(row.get(OWN_FIELD)) or not row.parent_account or row.parent_account not in accounts:
			found = name if (row.account_category or row.get(NATURE_FIELD)) else None
		else:
			found = source(row.parent_account)
		sources[name] = found
		return found

	for name in accounts:
		source(name)
	return sources


def kol_rows(company, from_date=None, to_date=None):
	"""The Kol accounts: the income and expense group accounts directly above ledger accounts."""
	iranian = shipped_category_names()
	category_roots = dict(frappe.get_all("Account Category", fields=["name", "root_type"], as_list=True))
	movement = _movements(company, from_date, to_date)
	kols = frappe.db.sql(
		f"""select account.name, account.account_number, account.account_name, account.root_type,
			account.account_category, account.{NATURE_FIELD} expense_nature, account.disabled,
			parent.account_name parent_name, account.lft, account.rgt
		from tabAccount account left join tabAccount parent on parent.name = account.parent_account
		where account.company = %(company)s and account.is_group = 1
			and coalesce(account.is_memorandum, 0) = 0 and account.root_type in %(roots)s
			and exists (select 1 from tabAccount child where child.parent_account = account.name and child.is_group = 0)
		order by account.lft""",
		{"company": company, "roots": PERFORMANCE_ROOT_TYPES},
		as_dict=True,
	)
	children = {}
	for name, parent, own in frappe.get_all(
		"Account",
		filters={"company": company, "is_group": 0},
		fields=["name", "parent_account", OWN_FIELD],
		as_list=True,
	):
		children.setdefault(parent, []).append((name, cint(own)))
	rows = []
	for kol in kols:
		moeins = children.get(kol.name, [])
		count = sum(movement.get(name, (0, 0))[0] for name, _own in moeins)
		net = sum(movement.get(name, (0, 0))[1] for name, _own in moeins)
		status = _status(kol, category_roots, iranian)
		rows.append(
			{
				"status": status,
				"status_label": _(status),
				"account": kol.name,
				"account_number": kol.account_number,
				"account_name": kol.account_name,
				"parent_name": kol.parent_name,
				"root_type": kol.root_type,
				"account_category": kol.account_category,
				"expense_nature": kol.expense_nature,
				"disabled": kol.disabled,
				"moein_accounts": len(moeins),
				"own_moein_accounts": sum(own for _name, own in moeins),
				"postings": count,
				"net_movement": net,
			}
		)
	order = {status: index for index, status in enumerate(STATUSES)}
	rows.sort(key=lambda row: (order[row["status"]], -abs(row["net_movement"])))
	return rows


def review_rows(company, from_date=None, to_date=None):
	"""Every account relevant to the performance statements, with its classification status."""
	iranian = shipped_category_names()
	category_roots = dict(frappe.get_all("Account Category", fields=["name", "root_type"], as_list=True))
	movement = _movements(company, from_date, to_date)
	sources = _sources(company)
	accounts = frappe.db.sql(
		f"""select account.name, account.account_number, account.account_name, account.root_type,
			account.account_category, account.{NATURE_FIELD} expense_nature, account.disabled,
			parent.account_name parent_name
		from tabAccount account left join tabAccount parent on parent.name = account.parent_account
		where account.company = %(company)s and account.is_group = 0
			and coalesce(account.is_memorandum, 0) = 0
			and (account.root_type in %(roots)s or account.account_category in %(iranian)s)
		order by account.lft""",
		{"company": company, "roots": PERFORMANCE_ROOT_TYPES, "iranian": tuple(iranian) or ("",)},
		as_dict=True,
	)
	rows = []
	for account in accounts:
		count, net = movement.get(account.name, (0, 0))
		category = account.account_category
		status = _status(account, category_roots, iranian, count)
		source = sources.get(account.name)
		rows.append(
			{
				"status": status,
				"status_label": _(status),
				"account": account.name,
				"account_number": account.account_number,
				"account_name": account.account_name,
				"parent_name": account.parent_name,
				"root_type": account.root_type,
				"account_category": category,
				"expense_nature": account.expense_nature,
				"classified_on": source,
				"own_classification": 1 if source == account.name else 0,
				"disabled": account.disabled,
				"postings": count,
				"net_movement": net,
			}
		)
	order = {status: index for index, status in enumerate(STATUSES)}
	rows.sort(key=lambda row: (order[row["status"]], -abs(row["net_movement"])))
	return rows


def _movements(company, from_date, to_date):
	"""Posting count and net (debit − credit) per account; period activity only."""
	conditions, params = "", {"company": company}
	if from_date:
		conditions += " and posting_date >= %(from_date)s"
		params["from_date"] = from_date
	if to_date:
		conditions += " and posting_date <= %(to_date)s"
		params["to_date"] = to_date
	return {
		account: (count, flt(net))
		for account, count, net in frappe.db.sql(
			f"""select account, count(*), sum(debit - credit) from `tabGL Entry`
			where company = %(company)s and is_cancelled = 0{conditions}{exclusion_sql(set(KINDS))}{and_match_condition("GL Entry")}
			group by account""",
			params,
		)
	}


def _summary(rows, statuses=STATUSES):
	counts = {status: 0 for status in statuses}
	for row in rows:
		counts[row["status"]] += 1
	return [
		{
			"label": _(status),
			"value": counts[status],
			"indicator": "green" if status == CLASSIFIED else ("red" if counts[status] else "green"),
			"datatype": "Int",
		}
		for status in statuses
	]


# --- Cash flow --------------------------------------------------------------------------------------------------------------


def cash_flow_rows(company, level=MOEIN, from_date=None, to_date=None):
	"""The accounts cash can move against (not cash or bank), or at the Kol level their Kols, with their cash-flow item."""
	from rahparvaz.financial_reporting import cash_flow as cf

	movement = _movements(company, from_date, to_date)
	cash = cf.cash_accounts(company)
	accounts = {
		row.name: row
		for row in frappe.get_all(
			"Account",
			filters={"company": company, "is_memorandum": 0},
			fields=[
				"name",
				"account_number",
				"account_name",
				"root_type",
				"parent_account",
				"is_group",
				"disabled",
				"lft",
				cf.ITEM_FIELD,
				cf.LOOK_THROUGH_FIELD,
				cf.OWN_FIELD,
			],
			order_by="lft",
		)
	}
	ledgers = [row for row in accounts.values() if not row.is_group and row.name not in cash]
	children = {}
	for row in ledgers:
		children.setdefault(row.parent_account, []).append(row)

	def source(row):
		# The account the settings are set on: itself if its own, else the nearest parent that is, else the top one.
		while not cint(row.get(cf.OWN_FIELD)) and row.parent_account in accounts:
			row = accounts[row.parent_account]
		return row.name if (row.get(cf.ITEM_FIELD) or cint(row.get(cf.LOOK_THROUGH_FIELD))) else None

	if level == KOL:
		listed = sorted(
			(accounts[parent] for parent in children if parent in accounts), key=lambda row: row.lft
		)
	else:
		listed = ledgers
	rows = []
	for account in listed:
		below = children.get(account.name, []) if level == KOL else [account]
		classified = account.get(cf.ITEM_FIELD) or cint(account.get(cf.LOOK_THROUGH_FIELD))
		status = CLASSIFIED if classified else NO_CASH_FLOW_ITEM
		parent = accounts.get(account.parent_account)
		row = {
			"status": status,
			"status_label": _(status),
			"account": account.name,
			"account_number": account.account_number,
			"account_name": account.account_name,
			"parent_name": parent.account_name if parent else None,
			"root_type": account.root_type,
			"cash_flow_item": account.get(cf.ITEM_FIELD),
			"look_through": cint(account.get(cf.LOOK_THROUGH_FIELD)),
			"disabled": account.disabled,
			"postings": sum(movement.get(moein.name, (0, 0))[0] for moein in below),
			"net_movement": sum(movement.get(moein.name, (0, 0))[1] for moein in below),
		}
		if level == KOL:
			row["moein_accounts"] = len(below)
			row["own_moein_accounts"] = sum(cint(moein.get(cf.OWN_FIELD)) for moein in below)
		else:
			row["classified_on"] = source(account)
		rows.append(row)
	order = {status: index for index, status in enumerate(CASH_FLOW_STATUSES)}
	rows.sort(key=lambda row: (order[row["status"]], -abs(row["net_movement"])))
	return rows


def cash_flow_columns(level=MOEIN):
	columns = [
		column
		for column in get_columns(level)
		if column["fieldname"] not in ("account_category", "expense_nature", "classified_on")
	]
	index = next(i for i, column in enumerate(columns) if column["fieldname"] == "root_type") + 1
	added = [
		{"fieldname": "cash_flow_item", "label": _("Cash Flow Item"), "fieldtype": "Data", "width": 220},
		{
			"fieldname": "look_through",
			"label": _("Look Through for Cash Flow"),
			"fieldtype": "Check",
			"width": 110,
		},
	]
	if level != KOL:
		added.append(
			{
				"fieldname": "classified_on",
				"label": _("Classified On"),
				"fieldtype": "Link",
				"options": "Account",
				"width": 220,
			}
		)
	columns[index:index] = added
	return columns


def get_columns(level=MOEIN):
	columns = [
		{"fieldname": "status_label", "label": _("Status"), "fieldtype": "Data", "width": 170},
		{
			"fieldname": "account",
			"label": _("Account"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 260,
		},
		{"fieldname": "account_number", "label": _("Account Number"), "fieldtype": "Data", "width": 110},
		{"fieldname": "parent_name", "label": _("Parent Account"), "fieldtype": "Data", "width": 200},
		{"fieldname": "root_type", "label": _("Root Type"), "fieldtype": "Data", "width": 90},
		{
			"fieldname": "account_category",
			"label": _("Account Category"),
			"fieldtype": "Link",
			"options": "Account Category",
			"width": 220,
		},
		{"fieldname": "expense_nature", "label": _("Expense Nature"), "fieldtype": "Data", "width": 200},
	]
	if level == KOL:
		columns += [
			{"fieldname": "moein_accounts", "label": _("Moein Accounts"), "fieldtype": "Int", "width": 110},
			{
				"fieldname": "own_moein_accounts",
				"label": _("Moein Accounts With Own Classification"),
				"fieldtype": "Int",
				"width": 150,
			},
		]
	else:
		columns.append(
			{
				"fieldname": "classified_on",
				"label": _("Classified On"),
				"fieldtype": "Link",
				"options": "Account",
				"width": 220,
			}
		)
	columns += [
		{"fieldname": "postings", "label": _("Postings"), "fieldtype": "Int", "width": 90},
		{
			"fieldname": "net_movement",
			"label": _("Net Movement (Debit - Credit)"),
			"fieldtype": "Currency",
			"width": 170,
		},
	]
	return columns


@frappe.whitelist()
def assign_classification(accounts, account_category=None, expense_nature=None, cash_flow_item=None):
	"""Give the selected accounts a category, an expense nature and/or a cash-flow item, through Account validation."""
	from rahparvaz.financial_reporting import cash_flow as cf

	if isinstance(accounts, str):
		accounts = json.loads(accounts)
	if not accounts or not (account_category or expense_nature or cash_flow_item):
		frappe.throw(_("Select accounts and a category or an expense nature."))
	if cash_flow_item and cash_flow_item not in cf.ITEM_NAMES:
		frappe.throw(_("Unknown cash-flow item {0}.").format(cash_flow_item))
	if expense_nature and expense_nature not in EXPENSE_NATURES:
		frappe.throw(_("Unknown expense nature {0}.").format(expense_nature))
	updated = []
	for name in accounts:
		account = frappe.get_doc("Account", name)
		account.check_permission("write")
		if account_category:
			account.account_category = account_category
		if expense_nature:
			if account.root_type != "Expense":
				frappe.throw(_("Account {0} is not an expense account.").format(frappe.bold(name)))
			account.set(NATURE_FIELD, expense_nature)
		if cash_flow_item:
			account.set(cf.ITEM_FIELD, cash_flow_item)
		account.save()
		updated.append(name)
	return {"updated": updated}


@frappe.whitelist()
def inherit_classification(accounts, classification=None):
	"""Give the selected accounts their parent's (Kol's) classification, or cash-flow settings, again."""
	from rahparvaz.financial_reporting import cash_flow as cf

	own_field = cf.OWN_FIELD if classification == CASH_FLOW else OWN_FIELD
	if isinstance(accounts, str):
		accounts = json.loads(accounts)
	if not accounts:
		frappe.throw(_("Select one or more accounts first."))
	updated = []
	for name in accounts:
		account = frappe.get_doc("Account", name)
		account.check_permission("write")
		if not cint(account.get(own_field)):
			continue
		account.set(own_field, 0)
		account.save()
		updated.append(name)
	return {"updated": updated}
