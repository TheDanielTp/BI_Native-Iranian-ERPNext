"""A company made from an Iranian chart template, through ERPNext's own setup wizard and Company form (HK-A11).

Nothing of ERPNext's is replaced; the app adds to its flow at three points:

* **List and preview** (``override_whitelisted_methods``): ``get_charts_for_country`` offers our templates for Iran, first, and
  ERPNext's own after them (the owner's answer to Q10); ``get_coa`` shows our tree for our names and ERPNext's otherwise.
* **Company ``after_insert``**: when the chosen chart is ours, ERPNext's own ``ignore_chart_of_accounts`` flag is set, so its
  ``on_update`` makes no chart, no warehouses, no «Iran Tax» rows or «VAT» account and no default accounts, and HRMS makes no
  «Expense Claims» account and no HR defaults. The cost center and departments are still made.
* **Company ``on_update``** (after ERPNext's own): builds the chart with ERPNext's ``create_charts(custom_chart=...)``, sets the
  app's settings on each account by number, makes the warehouses, fills the company's default accounts, Cheque Settings and the
  Expense Claim Types from the template's roles, then lets ERPNext fill what the roles left (``set_default_accounts``,
  ``set_mode_of_payment_account``). The flag is restored in a ``finally``.

HRMS's Company hooks may run before or after ours (the order of the installed apps decides it, and it differs between sites).
Either way they do nothing: before ours they see the flag; after ours they find the payroll payable and employee advance accounts
set and every Expense Claim Type with its account for the company.
"""

import frappe
from frappe import _

from rahparvaz.accounting import charts

STATE_FLAG = "rahparvaz_chart_template"


# --- List and preview -----------------------------------------------------------------------------------------------------------


@frappe.whitelist()
def get_charts_for_country(country, with_standard=False):
	from erpnext.accounts.doctype.account.chart_of_accounts.chart_of_accounts import (
		get_charts_for_country as erpnext_charts,
	)

	return [*charts.template_names(country), *erpnext_charts(country, with_standard)]


@frappe.whitelist()
def get_coa(doctype, parent, is_root=None, chart=None):
	from erpnext.accounts.doctype.account.chart_of_accounts.chart_of_accounts import build_tree_from_json
	from erpnext.accounts.utils import get_coa as erpnext_get_coa

	chart = chart or frappe.flags.chart
	if not charts.is_template(chart):
		return erpnext_get_coa(doctype, parent, is_root, chart)
	# As ERPNext's: the dialog's "expand all" calls again without the chart.
	frappe.flags.chart = chart
	parent = None if parent == _("All Accounts") else parent
	accounts = build_tree_from_json(None, chart_data=charts.erpnext_tree(charts.get_template(chart)))
	return [account for account in accounts if account["parent_account"] == parent]


# --- Company hooks --------------------------------------------------------------------------------------------------------------


def uses_template(company):
	return (
		charts.is_template(company.chart_of_accounts)
		and company.create_chart_of_accounts_based_on != "Existing Company"
		and not company.existing_company
	)


def flag_template_company(doc, method=None):
	"""Company ``after_insert``: ERPNext skips its chart for a company made from our template."""
	if not uses_template(doc) or frappe.local.flags.ignore_chart_of_accounts:
		# A caller that asked for no chart at all keeps it so.
		return
	doc.flags[STATE_FLAG] = True
	frappe.local.flags.ignore_chart_of_accounts = True
	# Should the insert fail before our on_update, a rollback still restores the flag.
	frappe.db.after_rollback.add(_restore_flag)


def _restore_flag():
	frappe.local.flags.ignore_chart_of_accounts = False


def build_template_chart(doc, method=None):
	"""Company ``on_update``: build the chart of the insert that ``flag_template_company`` flagged."""
	if not doc.flags.pop(STATE_FLAG, None):
		return
	try:
		build(doc)
	finally:
		_restore_flag()


# --- Building -------------------------------------------------------------------------------------------------------------------


def build(company):
	from erpnext.accounts.doctype.account.chart_of_accounts.chart_of_accounts import create_charts
	from erpnext.accounts.doctype.financial_report_template.financial_report_template import (
		sync_financial_report_templates,
	)

	template = charts.get_template(company.chart_of_accounts)
	# As ERPNext's creation does: the account categories (ours among them) and report templates of every app.
	sync_financial_report_templates()
	previous = frappe.local.flags.ignore_root_company_validation
	frappe.local.flags.ignore_root_company_validation = True
	try:
		create_charts(company.name, custom_chart=charts.erpnext_tree(template))
	finally:
		frappe.local.flags.ignore_root_company_validation = previous

	accounts = dict(
		frappe.get_all(
			"Account",
			filters={"company": company.name},
			fields=["account_number", "name"],
			as_list=True,
			limit_page_length=0,
		)
	)
	apply_settings(template, accounts)
	company.create_default_warehouses()
	apply_roles(company, template, accounts)
	# ERPNext fills, by account type, what the roles left; and gives the Cash mode of payment the company's cash account.
	company.set_default_accounts()
	if company.default_cash_account:
		company.set_mode_of_payment_account()
	_install_fixtures(company)


def settings_of(template):
	"""{account number: {Account field: value}} of the app's own settings, as the account hooks would have stored them."""
	from rahparvaz.accounting import nature
	from rahparvaz.financial_reporting import cash_flow, inheritance
	from rahparvaz.financial_reporting.classification import NATURE_FIELD as EXPENSE_NATURE_FIELD

	def classification(values):
		expense = values.get("root_type") == "Expense"
		return (values.get("category"), values.get("expense_nature") if expense else None)

	def balance(values):
		return (values.get("nature"), values.get("control"))

	def flow(values):
		return (values.get("cash_flow"), 1 if values.get("look_through") else 0)

	rows = charts.effective(template["accounts"])
	by_number = {account["number"]: values for account, _parent, values in rows}
	result = {}
	for account, parent, values in rows:
		above = by_number.get(parent, {"root_type": values.get("root_type")})
		row = {"is_memorandum": 1 if values.get("memorandum") else 0}
		stored = [role for role in account.get("roles") or () if role in charts.STORED_ROLES]
		row[charts.ROLE_FIELD] = stored[0] if stored else None
		if not values.get("memorandum"):
			category, expense_nature = classification(values)
			row.update(
				{
					"account_category": category,
					EXPENSE_NATURE_FIELD: expense_nature,
					inheritance.OWN_FIELD: int(classification(values) != classification(above)),
					nature.NATURE_FIELD: values.get("nature"),
					nature.CONTROL_FIELD: values.get("control"),
					nature.OWN_FIELD: int(balance(values) != balance(above)),
					cash_flow.ITEM_FIELD: values.get("cash_flow"),
					cash_flow.LOOK_THROUGH_FIELD: flow(values)[1],
					cash_flow.OWN_FIELD: int(flow(values) != flow(above)),
				}
			)
		result[account["number"]] = row
	return result


def apply_settings(template, accounts):
	"""The app's settings on each new account, by number. Written directly: the accounts are new, have no entries, and the
	values already are what the inheritance hooks would store."""
	meta = frappe.get_meta("Account")
	for number, values in settings_of(template).items():
		values = {field: value for field, value in values.items() if meta.has_field(field)}
		if values:
			frappe.db.set_value("Account", accounts[number], values, update_modified=False)
	frappe.clear_document_cache("Account")


def apply_roles(company, template, accounts):
	"""The company's default accounts, Cheque Settings rows and Expense Claim Type accounts from the template's roles."""
	meta = frappe.get_meta("Company")
	cheque_rows = []
	claim_account = None
	for account in charts.walk(template["accounts"]):
		name = accounts[account["number"]]
		for role in account.get("roles") or ():
			if role in charts.COMPANY_ROLES:
				if meta.has_field(role) and not company.get(role):
					company.db_set(role, name)
			elif role in charts.CHEQUE_ROLES:
				cheque_rows.append((charts.CHEQUE_ROLES[role], name))
			elif role == charts.EXPENSE_CLAIM_ROLE:
				claim_account = name
	_set_cheque_accounts(company.name, cheque_rows)
	if claim_account:
		_set_expense_claim_accounts(company.name, claim_account)


def _set_cheque_accounts(company, rows):
	if not rows or not frappe.db.exists("DocType", "Cheque Settings"):
		return
	settings = frappe.get_single("Cheque Settings")
	present = {(row.company, row.role) for row in settings.accounts}
	missing = [(role, account) for role, account in rows if (company, role) not in present]
	if not missing:
		return
	for role, account in missing:
		settings.append("accounts", {"company": company, "role": role, "account": account})
	settings.save(ignore_permissions=True)


def _set_expense_claim_accounts(company, account):
	if not frappe.db.exists("DocType", "Expense Claim Type"):
		return
	for claim_type in frappe.get_all("Expense Claim Type", pluck="name"):
		if frappe.db.exists("Expense Claim Account", {"parent": claim_type, "company": company}):
			continue
		doc = frappe.get_doc("Expense Claim Type", claim_type)
		doc.append("accounts", {"company": company, "default_account": account})
		doc.save(ignore_permissions=True)


def _install_fixtures(company):
	"""What ERPNext and HRMS install for a new company's country, except the taxes (the template's VAT setup replaces the 7%
	«Iran Tax» seed). They run on a new company only when ERPNext makes its chart, which the flag stopped."""
	from erpnext.setup.doctype.company.company import install_country_fixtures

	install_country_fixtures(company.name, company.country)
	if "hrms" in frappe.get_installed_apps():
		from hrms.overrides.company import make_salary_components, run_regional_setup

		run_regional_setup(company.country)
		make_salary_components(company.country)
