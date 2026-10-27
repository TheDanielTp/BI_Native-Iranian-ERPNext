from collections import defaultdict

import erpnext
import frappe
from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import (
	get_accounting_dimensions,
	get_dimension_with_children,
)
from erpnext.accounts.report.financial_statements import get_cost_centers_with_children
from erpnext.accounts.utils import FiscalYearError, get_fiscal_year, get_zero_cutoff
from frappe import _
from frappe.utils import cint, flt, getdate

from rahparvaz.accounting.document_kinds import CLOSING_ENTRY, exclusion_sql
from rahparvaz.tafsili.leaves import CODE_SQL, ORDER_SQL
from rahparvaz.tafsili.settings import layer_fieldnames
from rahparvaz.utils.permissions import match_condition

ACCOUNT_LEVELS = {"Group", "Kol", "Moein"}
TAFSILI_LEVELS = {"Tafsili Account"}
COLUMN_FORMATS = {"2", "4", "6", "8"}
MEASURE_FIELDS = (
	"opening_debit",
	"opening_credit",
	"before_debit",
	"before_credit",
	"period_debit",
	"period_credit",
	"turnover_debit",
	"turnover_credit",
	"closing_debit",
	"closing_credit",
)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	rows = get_data(filters)
	return get_columns(filters), rows


def validate_filters(filters):
	for fieldname in ("company", "fiscal_year", "from_date", "to_date", "column_format", "report_level"):
		if not filters.get(fieldname):
			frappe.throw(_("{0} is required.").format(_(fieldname.replace("_", " ").title())))

	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)
	frappe.get_doc("Company", filters.company).check_permission("read")
	fiscal_year = frappe.get_cached_value(
		"Fiscal Year", filters.fiscal_year, ["year_start_date", "year_end_date"], as_dict=True
	)
	if not fiscal_year:
		frappe.throw(_("Fiscal Year {0} does not exist.").format(filters.fiscal_year))

	filters.year_start_date = getdate(fiscal_year.year_start_date)
	filters.year_end_date = getdate(fiscal_year.year_end_date)
	filters.from_date = getdate(filters.from_date)
	filters.to_date = getdate(filters.to_date)

	if filters.from_date > filters.to_date:
		frappe.throw(_("From Date cannot be greater than To Date."))
	if filters.from_date < filters.year_start_date or filters.to_date > filters.year_end_date:
		frappe.throw(_("The report date range must be inside the selected Fiscal Year."))
	validate_company_fiscal_year(filters)
	if str(filters.column_format) not in COLUMN_FORMATS:
		frappe.throw(_("Trial Balance Columns must be 2, 4, 6, or 8."))
	if filters.report_level not in ACCOUNT_LEVELS | TAFSILI_LEVELS:
		frappe.throw(_("The selected report level is invalid."))

	if filters.report_level in TAFSILI_LEVELS:
		if not filters.get("tafsili_group"):
			frappe.throw(_("Tafsili Group is required for a Tafsili-level Trial Balance."))
		group = frappe.get_doc("Tafsili Group", filters.tafsili_group)
		group.check_permission("read")
		if group.company != filters.company:
			frappe.throw(_("The selected Tafsili Group must belong to the report company."))

	if filters.get("account"):
		account_company = frappe.db.get_value("Account", filters.account, "company")
		if account_company != filters.company:
			frappe.throw(_("The selected Account must belong to the report company."))
		frappe.get_doc("Account", filters.account).check_permission("read")

	if frappe.db.count("Finance Book") and filters.get("finance_book"):
		company_book = frappe.get_cached_value("Company", filters.company, "default_finance_book")
		if cint(filters.get("include_default_book_entries", 1)) and company_book != filters.finance_book:
			frappe.throw(
				_(
					"To use a Finance Book other than the company default, disable Include Default Finance Book Entries."
				)
			)


def validate_company_fiscal_year(filters):
	"""The selected fiscal year must be the company's own for the report's start date.

	Opening balances and income and expense are split on the year's start date, so a year of
	another company, or a global year where the company keeps its own (a July-June company
	against the global March years), would put movements on the wrong side of that date.
	"""
	company_year = get_fiscal_year(filters.from_date, company=filters.company, raise_on_missing=False)
	if company_year and company_year[0] == filters.fiscal_year:
		return
	if company_year:
		frappe.throw(
			_("Fiscal Year {0} is not the fiscal year of {1} on {2}: use {3}.").format(
				filters.fiscal_year, filters.company, filters.from_date, company_year[0]
			)
		)
	frappe.throw(
		_("{0} has no fiscal year for {1}.").format(filters.company, filters.from_date),
		FiscalYearError,
	)


def get_data(filters):
	structure = get_account_structure(filters.company)
	allowed_accounts = get_allowed_accounts(filters, structure)
	if filters.report_level in ACCOUNT_LEVELS:
		rows = get_account_level_rows(filters, structure, allowed_accounts)
	else:
		rows = get_tafsili_level_rows(filters, structure, allowed_accounts)

	if not cint(filters.get("show_zero_values")):
		cutoff = get_zero_cutoff(erpnext.get_company_currency(filters.company))
		rows = [row for row in rows if any(abs(flt(row.get(field))) >= cutoff for field in MEASURE_FIELDS)]

	rows.append(make_total_row(rows, filters))
	return rows


def get_account_structure(company):
	accounts = frappe.get_all(
		"Account",
		# Memorandum (انتظامی) accounts belong to their own ledger only.
		filters={"company": company, "is_memorandum": 0},
		fields=[
			"name",
			"account_number",
			"account_name",
			"parent_account",
			"is_group",
			"lft",
			"rgt",
			"report_type",
		],
		order_by="lft asc",
	)
	by_name = {row.name: row for row in accounts}
	leaves = [row for row in accounts if not cint(row.is_group)]
	leaf_to_kol = {}
	leaf_to_group = {}
	for leaf in leaves:
		kol = by_name.get(leaf.parent_account)
		if kol and cint(kol.is_group):
			leaf_to_kol[leaf.name] = kol.name
			group = by_name.get(kol.parent_account)
			if group and cint(group.is_group):
				leaf_to_group[leaf.name] = group.name

	return frappe._dict(
		accounts=accounts,
		by_name=by_name,
		leaves=leaves,
		leaf_to_kol=leaf_to_kol,
		leaf_to_group=leaf_to_group,
	)


def get_allowed_accounts(filters, structure):
	if not filters.get("account"):
		return {leaf.name for leaf in structure.leaves}
	selected = structure.by_name.get(filters.account)
	if not selected:
		return set()
	return {leaf.name for leaf in structure.leaves if leaf.lft >= selected.lft and leaf.rgt <= selected.rgt}


def get_account_level_rows(filters, structure, allowed_accounts):
	level_map = {
		"Moein": {leaf.name: leaf.name for leaf in structure.leaves},
		"Kol": structure.leaf_to_kol,
		"Group": structure.leaf_to_group,
	}[filters.report_level]
	missing = sorted(account for account in allowed_accounts if account not in level_map)
	if missing:
		frappe.throw(
			_("The Account hierarchy does not provide a {0} parent for: {1}").format(
				_(filters.report_level), ", ".join(missing[:10])
			)
		)

	target_names = {level_map[account] for account in allowed_accounts}
	metrics_by_source = query_metrics(filters, allowed_accounts)
	aggregated = defaultdict(_empty_raw_metrics)
	for account, metrics in metrics_by_source.items():
		_add_raw_metrics(aggregated[level_map[account]], metrics)

	rows = []
	for account in structure.accounts:
		if account.name not in target_names:
			continue
		row = {
			"account": account.name,
			"account_code": account.account_number,
			"account_title": account.account_name,
			"currency": erpnext.get_company_currency(filters.company),
		}
		row.update(finalize_metrics(aggregated[account.name]))
		rows.append(row)
	return rows


def get_tafsili_level_rows(filters, structure, allowed_accounts):
	group = frappe.get_cached_doc("Tafsili Group", filters.tafsili_group)
	metrics_by_leaf = query_metrics(filters, allowed_accounts, tafsili_group=group.name)
	currency = erpnext.get_company_currency(filters.company)

	leaves = frappe.db.sql(
		f"""select leaf.name, {CODE_SQL} as code, leaf.leaf_title
		from `tabTafsili Leaf` leaf inner join `tabTafsili Group` grp on grp.name = leaf.tafsili_group
		where leaf.company = %s and leaf.tafsili_group = %s order by {ORDER_SQL}, leaf.leaf_title""",  # nosec B608
		(filters.company, group.name),
		as_dict=True,
	)
	rows = []
	for leaf in leaves:
		row = {
			"tafsili_leaf": leaf.name,
			"account_code": leaf.code,
			"account_title": leaf.leaf_title,
			"currency": currency,
		}
		row.update(finalize_metrics(metrics_by_leaf.get(leaf.name, _empty_raw_metrics())))
		rows.append(row)
	remainder = get_remainder_row(filters, group.name, allowed_accounts, currency)
	if remainder:
		rows.append(remainder)
	return rows


def get_remainder_row(filters, group, allowed_accounts, currency):
	"""What the accounts that use this Tafsili group carry outside the group's accounts (postings with no value in it).

	For every account that lists the group, the leaves of the group plus this row equal the account's own figures, so
	the Tafsili level never silently drops a posting. Zero rows are hidden with the other zero rows.
	"""
	accounts = set(
		frappe.get_all(
			"Account Tafsili Target",
			filters={"parenttype": "Account", "tafsili_group": group},
			pluck="parent",
			limit_page_length=0,
		)
	) & set(allowed_accounts)
	if not accounts:
		return None
	totals = query_metrics(filters, accounts)
	listed = query_metrics(filters, accounts, tafsili_group=group)
	raw = _empty_raw_metrics()
	for source, sign in ((totals, 1), (listed, -1)):
		for metrics in source.values():
			for field in raw:
				raw[field] += sign * flt(metrics.get(field))
	row = {
		"tafsili_leaf": None,
		"account_code": "",
		"account_title": _("Without a Tafsili account of this group"),
		"currency": currency,
	}
	row.update(finalize_metrics(raw))
	return row


def query_metrics(filters, allowed_accounts, tafsili_group=None):
	if not allowed_accounts:
		return {}

	params = {
		"company": filters.company,
		"year_start_date": filters.year_start_date,
		"from_date": filters.from_date,
		"to_date": filters.to_date,
	}
	conditions = [
		"gle.company = %(company)s",
		"gle.is_cancelled = 0",
		"gle.posting_date <= %(to_date)s",
	]
	_add_in_condition(conditions, params, "gle.account", "accounts", sorted(allowed_accounts))
	add_optional_conditions(conditions, params, filters)
	if permitted := match_condition("GL Entry", "gle"):
		conditions.append(f"({permitted})")

	opening_history = "gle.posting_date < %(year_start_date)s"
	if not cint(filters.get("show_unclosed_fy_pl_balances")):
		opening_history = f"({opening_history} and account.report_type = 'Balance Sheet')"
	opening = (
		f"({opening_history} or "
		"(coalesce(gle.is_opening, 'No') = 'Yes' and gle.posting_date >= %(year_start_date)s))"
	)
	pre_period = (
		"(gle.posting_date >= %(year_start_date)s and gle.posting_date < %(from_date)s "
		"and coalesce(gle.is_opening, 'No') != 'Yes')"
	)
	current_period = (
		"(gle.posting_date between %(from_date)s and %(to_date)s and coalesce(gle.is_opening, 'No') != 'Yes')"
	)
	# «بستن حساب‌ها» is a Period Closing Voucher or an Account Closing Entry Journal Entry.
	without_account_closing = exclusion_sql({"account_closing"}, "gle.")
	if not cint(filters.get("with_period_closing_entry_for_opening", 1)):
		opening = f"({opening}{without_account_closing})"
		pre_period = f"({pre_period}{without_account_closing})"
	if not cint(filters.get("with_period_closing_entry_for_current_period", 1)):
		current_period = f"({current_period}{without_account_closing})"
	if cint(filters.get("exclude_closing_documents")):
		# The year's own closing document (اختتامیه) zeroes every balance on its last day; left
		# out, the closing columns show the balances before it. An earlier year's closing
		# document stays: this year's opening document (افتتاحیه) reopens what it closed.
		conditions.append(
			f"not (coalesce(gle.voucher_subtype, '') = '{CLOSING_ENTRY}'"
			" and gle.posting_date >= %(from_date)s)"
		)

	join = ""
	group_field = "gle.account"
	if tafsili_group:
		params["tafsili_group"] = tafsili_group
		# A posting carries its Tafsili accounts in the layer columns; the one of this group is the row.
		columns = ", ".join(f"gle.`{column}`" for column in layer_fieldnames())
		join = (
			" inner join `tabTafsili Leaf` leaf"
			f" on leaf.tafsili_group = %(tafsili_group)s and leaf.name in ({columns})"
		)
		group_field = "leaf.name"
		_refuse_postings_with_two_leaves(conditions, params, join)

	data = frappe.db.sql(
		f"""
		select {group_field} as row_key,
			sum(case when {opening} then gle.debit else 0 end) as opening_debit_raw,
			sum(case when {opening} then gle.credit else 0 end) as opening_credit_raw,
			sum(case when {pre_period} then gle.debit else 0 end) as pre_debit,
			sum(case when {pre_period} then gle.credit else 0 end) as pre_credit,
			sum(case when {current_period} then gle.debit else 0 end) as period_debit,
			sum(case when {current_period} then gle.credit else 0 end) as period_credit
		from `tabGL Entry` gle
		inner join `tabAccount` account on account.name = gle.account
		{join}
		where {" and ".join(conditions)}
		group by {group_field}
		""",  # nosec B608 - clauses are fixed and all values are parameterized
		params,
		as_dict=True,
	)
	return {row.row_key: row for row in data if row.row_key}


def _refuse_postings_with_two_leaves(conditions, params, join):
	"""A posting carrying two Tafsili accounts of the group would count under both: refuse,
	as the Tafsili ledger does."""
	double = frappe.db.sql(
		f"""
		select gle.name
		from `tabGL Entry` gle
		inner join `tabAccount` account on account.name = gle.account
		{join}
		where {" and ".join(conditions)}
		group by gle.name
		having count(*) > 1
		limit 1
		""",  # nosec B608 - clauses are fixed and all values are parameterized
		params,
	)
	if double:
		frappe.throw(
			_(
				"Some postings contain multiple Tafsili accounts from this group, so the Tafsili trial "
				"balance would count them twice. View them in the Iranian Accounting Ledger by Tafsili layer."
			)
		)


def add_optional_conditions(conditions, params, filters):
	if filters.get("cost_center"):
		cost_centers = get_cost_centers_with_children(_as_list(filters.cost_center))
		_add_in_condition(conditions, params, "gle.cost_center", "cost_centers", cost_centers)
	if filters.get("project"):
		_add_in_condition(conditions, params, "gle.project", "projects", _as_list(filters.project))

	if frappe.db.count("Finance Book"):
		company_book = frappe.get_cached_value("Company", filters.company, "default_finance_book")
		books = [filters.get("finance_book") or ""]
		if cint(filters.get("include_default_book_entries", 1)) and company_book:
			books.append(company_book)
		books.append("")
		_add_in_condition(conditions, params, "coalesce(gle.finance_book, '')", "finance_books", books)

	for dimension in get_accounting_dimensions(as_list=False):
		values = _as_list(filters.get(dimension.fieldname))
		if not values:
			continue
		if frappe.get_cached_value("DocType", dimension.document_type, "is_tree"):
			values = get_dimension_with_children(dimension.document_type, values)
		_add_in_condition(
			conditions,
			params,
			f"gle.`{dimension.fieldname}`",
			f"dimension_{dimension.fieldname}",
			values,
		)


def _as_list(value):
	if not value:
		return []
	if isinstance(value, str):
		try:
			value = frappe.parse_json(value)
		except ValueError:
			value = [value]
	return list(value) if isinstance(value, (list, tuple, set)) else [value]


def _add_in_condition(conditions, params, sql_field, parameter_prefix, values):
	values = list(dict.fromkeys(values or []))
	if not values:
		conditions.append("1 = 0")
		return
	placeholders = []
	for index, value in enumerate(values):
		key = f"{parameter_prefix}_{index}"
		params[key] = value
		placeholders.append(f"%({key})s")
	conditions.append(f"{sql_field} in ({', '.join(placeholders)})")


def _empty_raw_metrics():
	return {
		"opening_debit_raw": 0.0,
		"opening_credit_raw": 0.0,
		"pre_debit": 0.0,
		"pre_credit": 0.0,
		"period_debit": 0.0,
		"period_credit": 0.0,
	}


def _add_raw_metrics(target, source):
	for field in _empty_raw_metrics():
		target[field] += flt(source.get(field))


def finalize_metrics(raw):
	opening_signed = flt(raw.get("opening_debit_raw")) - flt(raw.get("opening_credit_raw"))
	opening_debit, opening_credit = split_balance(opening_signed)
	pre_debit = flt(raw.get("pre_debit"))
	pre_credit = flt(raw.get("pre_credit"))
	period_debit = flt(raw.get("period_debit"))
	period_credit = flt(raw.get("period_credit"))
	closing_signed = opening_signed + pre_debit - pre_credit + period_debit - period_credit
	closing_debit, closing_credit = split_balance(closing_signed)
	return {
		"opening_debit": opening_debit,
		"opening_credit": opening_credit,
		"before_debit": pre_debit,
		"before_credit": pre_credit,
		"period_debit": period_debit,
		"period_credit": period_credit,
		"previous_debit": opening_debit + pre_debit,
		"previous_credit": opening_credit + pre_credit,
		"turnover_debit": opening_debit + pre_debit + period_debit,
		"turnover_credit": opening_credit + pre_credit + period_credit,
		"closing_debit": closing_debit,
		"closing_credit": closing_credit,
	}


def split_balance(value):
	return (value, 0.0) if value >= 0 else (0.0, abs(value))


def make_total_row(rows, filters):
	total = {
		"account_title": _("Total"),
		"is_total_row": 1,
		"currency": erpnext.get_company_currency(filters.company),
	}
	if filters.report_level in ACCOUNT_LEVELS:
		total["account"] = "'" + _("Total") + "'"
	else:
		total["tafsili_leaf"] = "'" + _("Total") + "'"
	for field in (*MEASURE_FIELDS, "previous_debit", "previous_credit"):
		total[field] = sum(flt(row.get(field)) for row in rows)
	return total


def get_columns(filters):
	level = filters.report_level
	if level in ACCOUNT_LEVELS:
		identity = [
			{"fieldname": "account_code", "label": _("Account Code"), "fieldtype": "Data", "width": 120},
			{
				"fieldname": "account",
				"label": _("Account Title"),
				"fieldtype": "Link",
				"options": "Account",
				"width": 280,
			},
		]
	else:
		identity = [
			{
				"fieldname": "account_code",
				"label": _("Tafsili Account Code"),
				"fieldtype": "Data",
				"width": 150,
			},
			{
				"fieldname": "tafsili_leaf",
				"label": _("Tafsili Account"),
				"fieldtype": "Link",
				"options": "Tafsili Leaf",
				"width": 280,
			},
		]

	format_fields = {
		"2": [("closing_debit", "Closing Debit"), ("closing_credit", "Closing Credit")],
		"4": [
			("turnover_debit", "Turnover Debit"),
			("turnover_credit", "Turnover Credit"),
			("closing_debit", "Closing Debit"),
			("closing_credit", "Closing Credit"),
		],
		"6": [
			("previous_debit", "Before Period Turnover Debit"),
			("previous_credit", "Before Period Turnover Credit"),
			("period_debit", "Period Turnover Debit"),
			("period_credit", "Period Turnover Credit"),
			("closing_debit", "Closing Debit"),
			("closing_credit", "Closing Credit"),
		],
		"8": [
			("opening_debit", "Opening Debit"),
			("opening_credit", "Opening Credit"),
			("before_debit", "Before Period Turnover Debit"),
			("before_credit", "Before Period Turnover Credit"),
			("period_debit", "Period Turnover Debit"),
			("period_credit", "Period Turnover Credit"),
			("closing_debit", "Closing Debit"),
			("closing_credit", "Closing Credit"),
		],
	}[str(filters.column_format)]
	columns = identity + [
		{
			"fieldname": fieldname,
			"label": _(label),
			"fieldtype": "Currency",
			"options": "currency",
			"width": 145,
		}
		for fieldname, label in format_fields
	]
	columns.append(
		{
			"fieldname": "currency",
			"label": _("Currency"),
			"fieldtype": "Link",
			"options": "Currency",
			"hidden": 1,
		}
	)
	return columns
