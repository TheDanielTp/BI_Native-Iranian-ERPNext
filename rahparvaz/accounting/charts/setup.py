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

**A company made from an existing one** (ERPNext's "Existing Company" option, which a child company always uses) takes the same
route when the source company was made from one of our templates or the new company is in Iran: ERPNext's own copy keeps only
nine fields of each account and brings back the 7% rows and the «Expense Claims» account. Ours copies every field of each account,
remaps the accounts that point at other accounts, and maps the source company's default accounts, Cheque Settings rows and Expense
Claim Type rows to the new accounts. The Tafsili structure is not copied: each company decides its own.

HRMS's Company hooks may run before or after ours (the order of the installed apps decides it, and it differs between sites).
Either way they do nothing: before ours they see the flag; after ours they find the payroll payable and employee advance accounts
set and every Expense Claim Type with its account for the company.
"""

import frappe
from frappe import _

from rahparvaz.accounting import charts
from rahparvaz.accounting.charts import vat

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


TEMPLATE, COPY = "template", "copy"


def uses_template(company):
	return (
		charts.is_template(company.chart_of_accounts)
		and company.create_chart_of_accounts_based_on != "Existing Company"
		and not company.existing_company
	)


def uses_copy(company):
	source = company.existing_company
	if company.create_chart_of_accounts_based_on != "Existing Company" or not source:
		return False
	return company.country == charts.COUNTRY or charts.is_template(
		frappe.db.get_value("Company", source, "chart_of_accounts")
	)


def flag_template_company(doc, method=None):
	"""Company ``after_insert``: ERPNext skips its chart for a company made from our template, or copied our way."""
	route = TEMPLATE if uses_template(doc) else COPY if uses_copy(doc) else None
	if not route or frappe.local.flags.ignore_chart_of_accounts:
		# A caller that asked for no chart at all keeps it so.
		return
	doc.flags[STATE_FLAG] = route
	frappe.local.flags.ignore_chart_of_accounts = True
	# Should the insert fail before our on_update, a rollback still restores the flag.
	frappe.db.after_rollback.add(_restore_flag)


def _restore_flag():
	frappe.local.flags.ignore_chart_of_accounts = False


def build_template_chart(doc, method=None):
	"""Company ``on_update``: build the chart of the insert that ``flag_template_company`` flagged."""
	route = doc.flags.pop(STATE_FLAG, None)
	if not route:
		return
	try:
		(build if route == TEMPLATE else build_copy)(doc)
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
	vat.seed(company.name)
	_install_fixtures(company)


def build_copy(company):
	"""The chart of ``company.existing_company``, copied with every field, and the source company's account settings."""
	from erpnext.accounts.doctype.financial_report_template.financial_report_template import (
		sync_financial_report_templates,
	)

	source = frappe.get_doc("Company", company.existing_company)
	sync_financial_report_templates()
	mapping = copy_chart(company, source)
	company.create_default_warehouses()
	_copy_company_accounts(company, source, mapping)
	_copy_cheque_accounts(company.name, source.name, mapping)
	_copy_expense_claim_accounts(company.name, source.name, mapping)
	company.set_default_accounts()
	if company.default_cash_account:
		company.set_mode_of_payment_account()
	vat.seed(company.name)
	_install_fixtures(company)


def copy_chart(company, source):
	"""{source account: new account}: every account of ``source``, parents first, with all its fields and its standard
	descriptions; the Tafsili tables and the nature's Tafsili group stay behind (company settings), and accounts named on accounts
	are remapped."""
	from frappe.model import no_value_fields, table_fields

	from rahparvaz.accounting import nature
	from rahparvaz.voucher_entry import descriptions

	skip = {
		"name",
		"company",
		"parent_account",
		"lft",
		"rgt",
		"old_parent",
		nature.GROUP_FIELD,
		nature.COUNTER_FIELD,
	}
	fields = [
		field.fieldname
		for field in frappe.get_meta("Account").fields
		if field.fieldtype not in no_value_fields
		and field.fieldtype not in table_fields
		and field.fieldname not in skip
	]
	counter = frappe.get_meta("Account").has_field(nature.COUNTER_FIELD)
	rows = frappe.get_all(
		"Account",
		filters={"company": source.name},
		fields=["name", "parent_account", *([nature.COUNTER_FIELD] if counter else []), *fields],
		order_by="lft",
		limit_page_length=0,
	)
	mapping = {}
	previous = frappe.local.flags.ignore_root_company_validation
	frappe.local.flags.ignore_root_company_validation = True
	try:
		for row in rows:
			values = {field: row[field] for field in fields}
			if values.get("account_currency") == source.default_currency:
				values["account_currency"] = company.default_currency
			doc = frappe.get_doc(
				{
					"doctype": "Account",
					**values,
					"company": company.name,
					"parent_account": mapping.get(row.parent_account),
				}
			)
			doc.flags.ignore_permissions = True
			doc.flags.ignore_mandatory = not row.parent_account
			doc.insert()
			mapping[row.name] = doc.name
	finally:
		frappe.local.flags.ignore_root_company_validation = previous
	if counter:
		for row in rows:
			if row[nature.COUNTER_FIELD] in mapping:
				frappe.db.set_value(
					"Account", mapping[row.name], nature.COUNTER_FIELD, mapping[row[nature.COUNTER_FIELD]]
				)
	descriptions.copy_to(mapping)
	return mapping


def _copy_company_accounts(company, source, mapping):
	for field in company.meta.get_link_fields():
		if (
			field.options == "Account"
			and source.get(field.fieldname) in mapping
			and not company.get(field.fieldname)
		):
			company.db_set(field.fieldname, mapping[source.get(field.fieldname)])


def _copy_cheque_accounts(company, source, mapping):
	if not frappe.db.exists("DocType", "Cheque Settings"):
		return
	rows = [
		(row.role, mapping[row.account])
		for row in frappe.get_single("Cheque Settings").accounts
		if row.company == source and row.account in mapping
	]
	_set_cheque_accounts(company, rows)


def _copy_expense_claim_accounts(company, source, mapping):
	if not frappe.db.exists("DocType", "Expense Claim Type"):
		return
	for claim_type in frappe.get_all("Expense Claim Type", pluck="name"):
		account = frappe.db.get_value(
			"Expense Claim Account", {"parent": claim_type, "company": source}, "default_account"
		)
		if account not in mapping or frappe.db.exists(
			"Expense Claim Account", {"parent": claim_type, "company": company}
		):
			continue
		doc = frappe.get_doc("Expense Claim Type", claim_type)
		doc.append("accounts", {"company": company, "default_account": mapping[account]})
		doc.save(ignore_permissions=True)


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
