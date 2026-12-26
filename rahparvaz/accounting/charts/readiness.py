"""Is a company's chart ready for ERPNext's own flows and the app's? (HK-A11, roadmap C2.)

Works on any chart, made from a template or not: it lists what the documents, the statements, the year end and payroll need
from the chart (the company's default accounts, the Bank-type group, Cheque Settings, the Expense Claim Types, the account
roles, a fiscal year, the classifications) with each one's status, and assigns an account to a role (``assign_role``) through
the owning document's own validation.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, today

from rahparvaz.accounting import charts

OK, MISSING, WRONG, NOT_NEEDED = "Ready", "Not Set", "Not Valid", "Not Needed"

COMPANY_AREA = "Company Default Accounts"
CHEQUE_AREA = "Cheque Settings"
CLAIM_AREA = "Expense Claim Types"
ROLE_AREA = "Account Roles"
VAT_AREA = "VAT"
CHART_AREA = "Chart of Accounts"

# Company field: what needs it.
NEEDED_FOR = {
	"default_receivable_account": "Sales",
	"default_payable_account": "Purchases",
	"default_cash_account": "Receipts and Payments",
	"default_income_account": "Sales",
	"default_expense_account": "Purchases",
	"round_off_account": "Sales",
	"write_off_account": "Receipts and Payments",
	"exchange_gain_loss_account": "Receipts and Payments",
	"unrealized_exchange_gain_loss_account": "Foreign Currency",
	"accumulated_depreciation_account": "Fixed Assets",
	"depreciation_expense_account": "Fixed Assets",
	"disposal_account": "Fixed Assets",
	"capital_work_in_progress_account": "Fixed Assets",
	"asset_received_but_not_billed": "Fixed Assets",
	"default_inventory_account": "Stock",
	"stock_adjustment_account": "Stock",
	"stock_received_but_not_billed": "Stock",
	"default_operating_cost_account": "Manufacturing",
	"default_payroll_payable_account": "Payroll",
	"default_employee_advance_account": "Payroll",
}
STOCK_FIELDS = ("default_inventory_account", "stock_adjustment_account", "stock_received_but_not_billed")
MANUFACTURING_FIELDS = ("default_operating_cost_account",)
YEAR_END_ROLES = ("Profit and Loss Summary", "Closing and Opening", "Retained Earnings")
VAT_ROLES = ("VAT Input", "VAT Output", "VAT Non-recoverable")


def _row(
	area,
	requirement,
	status,
	account=None,
	needed_for=None,
	role=None,
	roots=None,
	account_type=None,
	note=None,
):
	return {
		"area": area,
		"requirement": requirement,
		"status": status,
		"account": account,
		"needed_for": needed_for,
		"role": role,
		"root_types": ",".join(roots or ()),
		"account_type": account_type,
		"note": note,
	}


def account_problem(company, account, roots=None, account_type=None):
	"""Why ``account`` cannot serve the company in this place, or None."""
	values = frappe.db.get_value(
		"Account",
		account,
		["company", "is_group", "root_type", "account_type", "is_memorandum", "disabled"],
		as_dict=True,
	)
	if not values:
		return _("The account does not exist.")
	if values.company != company:
		return _("The account belongs to another company.")
	if values.is_group or values.is_memorandum:
		return _("The account must be a ledger that carries balances.")
	if values.disabled:
		return _("The account is disabled.")
	if roots and values.root_type not in roots:
		return _("The account must be of root type {0}.").format(" / ".join(_(root) for root in roots))
	if account_type and values.account_type != account_type:
		return _("The account must be of account type {0}.").format(_(account_type))
	return None


def requirements(company):
	"""The readiness rows of ``company``."""
	doc = frappe.get_doc("Company", company)
	optional = {
		**dict.fromkeys(STOCK_FIELDS, not cint(doc.enable_perpetual_inventory)),
		**dict.fromkeys(MANUFACTURING_FIELDS, not frappe.db.exists("BOM", {"company": company})),
	}
	rows = []
	for field, (roots, account_type) in charts.COMPANY_ROLES.items():
		if not doc.meta.has_field(field):
			continue
		account = doc.get(field)
		if not account and optional.get(field):
			status, note = NOT_NEEDED, None
		elif not account:
			status, note = MISSING, None
		else:
			note = account_problem(company, account, roots, account_type)
			status = WRONG if note else OK
		rows.append(
			_row(
				COMPANY_AREA,
				doc.meta.get_label(field),
				status,
				account,
				NEEDED_FOR.get(field),
				field,
				roots,
				account_type,
				note,
			)
		)
	rows.append(
		_row(
			COMPANY_AREA,
			doc.meta.get_label("cost_center"),
			OK if doc.cost_center else MISSING,
			doc.cost_center,
			"Sales",
		)
	)
	rows.extend(_chart_rows(company, doc))
	rows.extend(_cheque_rows(company))
	rows.extend(_claim_rows(company))
	rows.extend(_role_rows(company))
	rows.extend(_vat_rows(company))
	return rows


def _chart_rows(company, doc):
	from rahparvaz.financial_reporting import cash_flow
	from rahparvaz.financial_reporting.classification import NATURE_FIELD

	rows = []
	bank = frappe.db.get_value(
		"Account", {"company": company, "is_group": 1, "root_type": "Asset", "account_type": "Bank"}, "name"
	)
	rows.append(
		_row(
			CHART_AREA,
			"Bank-Type Group",
			OK if bank else MISSING,
			bank,
			"Bank Accounts",
			note=None if bank else _("Set the account type Bank on the group that holds the bank accounts."),
		)
	)
	cash_mode = frappe.db.get_value("Mode of Payment", {"type": "Cash"}, "name")
	if cash_mode:
		row = frappe.db.get_value(
			"Mode of Payment Account", {"parent": cash_mode, "company": company}, "default_account"
		)
		rows.append(
			_row(
				CHART_AREA,
				"Cash Mode of Payment",
				OK if row else MISSING,
				row,
				"Receipts and Payments",
				note=None if row else _("Set the default cash account and save the company."),
			)
		)
	try:
		from erpnext.accounts.utils import get_fiscal_year

		year = get_fiscal_year(today(), company=company)[0]
	except Exception:
		frappe.clear_messages()
		year = None
	rows.append(_row(CHART_AREA, "Fiscal Year", OK if year else MISSING, None, "Sales", note=year))
	unclassified = frappe.db.sql(
		f"""select count(*) from `tabAccount`
		where company = %(company)s and is_group = 0 and ifnull(is_memorandum, 0) = 0
			and root_type in ('Income', 'Expense')
			and (ifnull(account_category, '') = ''
				or (root_type = 'Expense' and ifnull(`{NATURE_FIELD}`, '') = ''))""",
		{"company": company},
	)[0][0]
	rows.append(
		_row(
			CHART_AREA,
			"Income and Expense Classification",
			OK if not unclassified else MISSING,
			None,
			"Financial Statements",
			note=_("{0} accounts; see the Account Classification Review.").format(unclassified)
			if unclassified
			else None,
		)
	)
	untagged = frappe.db.sql(
		f"""select count(*) from `tabAccount`
		where company = %(company)s and is_group = 0 and ifnull(is_memorandum, 0) = 0
			and ifnull(account_type, '') not in %(cash)s and ifnull(`{cash_flow.ITEM_FIELD}`, '') = ''""",
		{"company": company, "cash": cash_flow.CASH_ACCOUNT_TYPES},
	)[0][0]
	rows.append(
		_row(
			CHART_AREA,
			"Cash Flow Items",
			OK if not untagged else MISSING,
			None,
			"Financial Statements",
			note=_("{0} accounts; see the Cash Flow view of the Account Classification Review.").format(
				untagged
			)
			if untagged
			else None,
		)
	)
	return rows


def _cheque_rows(company):
	if not frappe.db.exists("DocType", "Cheque Settings"):
		return []
	from rahparvaz.cheque import OPTIONAL_ROLES, ROLE_ACCOUNT_TYPES, terms

	present = {
		row.role: row.account
		for row in frappe.get_single("Cheque Settings").accounts
		if row.company == company
	}
	rows = []
	for key, role in charts.CHEQUE_ROLES.items():
		account = present.get(role)
		roots = ROLE_ACCOUNT_TYPES[role]
		note = account_problem(company, account, roots) if account else None
		missing = NOT_NEEDED if role in OPTIONAL_ROLES else MISSING
		if not account and role in terms.STARTING_ROLES:
			count = terms.count_after_a_year(company, terms.STARTING_ROLES[role])
			if count:
				note = _("{0} cheques due after more than twelve months are shown as current.").format(count)
		rows.append(
			_row(
				CHEQUE_AREA,
				role,
				(WRONG if note else OK) if account else missing,
				account,
				"Cheques",
				key,
				roots,
				None,
				note,
			)
		)
	return rows


def _claim_rows(company):
	if not frappe.db.exists("DocType", "Expense Claim Type"):
		return []
	rows = []
	for claim_type in frappe.get_all("Expense Claim Type", pluck="name"):
		account = frappe.db.get_value(
			"Expense Claim Account", {"parent": claim_type, "company": company}, "default_account"
		)
		note = account_problem(company, account, ("Expense",)) if account else None
		rows.append(
			_row(
				CLAIM_AREA,
				claim_type,
				(WRONG if note else OK) if account else MISSING,
				account,
				"Expense Claims",
				charts.EXPENSE_CLAIM_ROLE,
				("Expense",),
				None,
				note,
			)
		)
	return rows


def _role_rows(company):
	if not frappe.get_meta("Account").has_field(charts.ROLE_FIELD):
		return []
	held = role_accounts(company)
	rows = []
	for role in charts.STORED_ROLES:
		needed_for = "Year End" if role in YEAR_END_ROLES else "VAT" if role in VAT_ROLES else "Payroll"
		account = held.get(role)
		note = account_problem(company, account) if account else None
		rows.append(
			_row(
				ROLE_AREA,
				role,
				(WRONG if note else OK) if account else MISSING,
				account,
				needed_for,
				role,
				None,
				None,
				note,
			)
		)
	return rows


def _vat_rows(company):
	"""The default sales and purchase templates carry VAT on the role's account at the rate in force (accounting/charts/vat.py)."""
	from rahparvaz.accounting.charts import vat

	roles = role_accounts(company)
	rate = vat.rate_on()
	rows = []
	for doctype, role, requirement in (
		(vat.SALES, "VAT Output", "Default Sales Taxes and Charges Template"),
		(vat.PURCHASE, "VAT Input", "Default Purchase Taxes and Charges Template"),
	):
		template, template_rate = (
			vat.default_rate(company, doctype, roles.get(role)) if roles.get(role) else (None, None)
		)
		if not template:
			status, note = MISSING, None
		elif template_rate is None:
			status, note = WRONG, _("The template has no row on the {0} account.").format(_(role))
		elif rate is not None and flt(template_rate) != flt(rate):
			status = WRONG
			note = _("The template's rate is {0}%; the rate in force is {1}%.").format(
				flt(template_rate), flt(rate)
			)
		else:
			status, note = OK, None
		rows.append(_row(VAT_AREA, requirement, status, None, "VAT", None, None, None, note or template))
	return rows


def role_accounts(company):
	"""{stored role: account} of the company: what payroll and the year end read."""
	return dict(
		frappe.get_all(
			"Account",
			filters={"company": company, charts.ROLE_FIELD: ("is", "set")},
			fields=[charts.ROLE_FIELD, "name"],
			as_list=True,
		)
	)


@frappe.whitelist()
def get_role_accounts(company):
	frappe.get_doc("Company", company).check_permission("read")
	return role_accounts(company)


@frappe.whitelist()
def assign_role(company, role, account):
	"""Give ``role`` of ``company`` to ``account``, through the validation of the document that keeps it."""
	if role not in charts.ROLES:
		frappe.throw(_("Unknown role {0}.").format(role))
	if role in charts.COMPANY_ROLES:
		doc = frappe.get_doc("Company", company)
		doc.check_permission("write")
		doc.set(role, account)
		doc.save()
	elif role in charts.CHEQUE_ROLES:
		settings = frappe.get_single("Cheque Settings")
		settings.check_permission("write")
		name = charts.CHEQUE_ROLES[role]
		row = next((row for row in settings.accounts if row.company == company and row.role == name), None)
		if row:
			row.account = account
		else:
			settings.append("accounts", {"company": company, "role": name, "account": account})
		settings.save()
	elif role == charts.EXPENSE_CLAIM_ROLE:
		problem = account_problem(company, account, ("Expense",))
		if problem:
			frappe.throw(problem)
		for claim_type in frappe.get_all("Expense Claim Type", pluck="name"):
			doc = frappe.get_doc("Expense Claim Type", claim_type)
			doc.check_permission("write")
			row = next((row for row in doc.accounts if row.company == company), None)
			if row:
				row.default_account = account
			else:
				doc.append("accounts", {"company": company, "default_account": account})
			doc.save()
	else:
		target = frappe.get_doc("Account", account)
		target.check_permission("write")
		if target.company != company:
			frappe.throw(_("The account belongs to another company."))
		holder = role_accounts(company).get(role)
		if holder and holder != account:
			previous = frappe.get_doc("Account", holder)
			previous.check_permission("write")
			previous.set(charts.ROLE_FIELD, None)
			previous.save()
		target.set(charts.ROLE_FIELD, role)
		target.save()
	return requirements(company)
