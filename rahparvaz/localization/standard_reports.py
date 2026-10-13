"""Jalali adapters for standard ERPNext reports; no report metadata is replaced."""

import frappe
from frappe import _

from erpnext.accounts.doctype.financial_report_template.financial_report_engine import (
	DataCollector,
	FinancialQueryBuilder,
	FinancialReportEngine,
)
from erpnext.accounts.report import financial_statements
from erpnext.accounts.report.balance_sheet import balance_sheet as upstream_balance_sheet
from erpnext.accounts.report.cash_flow import cash_flow as upstream_cash_flow
from erpnext.accounts.report.financial_ratios import financial_ratios as upstream_ratios
from erpnext.accounts.report.gross_and_net_profit_report import (
	gross_and_net_profit_report as upstream_gross_profit,
)
from erpnext.accounts.report.profit_and_loss_statement import profit_and_loss_statement as upstream_profit_and_loss

from rahparvaz.accounting.document_kinds import excluded_kinds, exclusion_query, excluding
from rahparvaz.localization.calendar import get_jalali_period_list


class JalaliFinancialReportEngine(FinancialReportEngine):
	"""Keep template calculations while replacing only the period construction."""

	def _initialize_context(self, filters):
		context = super()._initialize_context(filters)
		context.period_list = _periods(filters)
		context.raw_data["period_keys"] = [period.key for period in context.period_list]
		return context

	def collect_financial_data(self, context):
		"""The stock collection, with queries that can leave out opening and closing documents."""
		collector = JalaliDataCollector(context.filters, context.period_list)
		for row in context.template.rows:
			if row.data_source == "Account Data":
				collector.add_account_request(row)
		all_data = collector.collect_all_data()
		context.account_data = all_data["account_data"]
		context.raw_data.update(all_data)
		return context


class JalaliFinancialQueryBuilder(FinancialQueryBuilder):
	def _apply_standard_filters(self, query, table, doctype: str = "GL Entry"):
		"""Also leave out the opening, closing or account-closing documents the user chose."""
		query = super()._apply_standard_filters(query, table, doctype)
		return exclusion_query(query, table, excluded_kinds(self.filters), doctype)


class JalaliDataCollector(DataCollector):
	def __init__(self, filters, periods):
		super().__init__(filters, periods)
		self.query_builder = JalaliFinancialQueryBuilder(filters, periods)


def _periods(filters):
	return get_jalali_period_list(
		filters.get("from_fiscal_year"),
		filters.get("to_fiscal_year"),
		filters.get("period_start_date"),
		filters.get("period_end_date"),
		filters.get("filter_based_on"),
		filters.get("periodicity"),
		company=filters.company,
	)


def execute_balance_sheet(filters=None):
	"""Preserve ERPNext Balance Sheet calculations with Jalali period boundaries."""
	filters = frappe._dict(filters or {})
	if filters.get("report_template"):
		return JalaliFinancialReportEngine().execute(filters)

	# Closing documents zero every balance on the last day of a year; the statement can
	# leave out whichever kinds the user chose, in ERPNext's own account queries.
	with excluding(excluded_kinds(filters)):
		period_list = _periods(filters)
		filters.period_start_date = period_list[0].year_start_date
		currency = filters.get("presentation_currency") or frappe.get_cached_value(
			"Company", filters.company, "default_currency"
		)
		asset = financial_statements.get_data(
			filters.company, "Asset", "Debit", period_list,
			only_current_fiscal_year=False, filters=filters,
			accumulated_values=filters.accumulated_values,
		)
		liability = financial_statements.get_data(
			filters.company, "Liability", "Credit", period_list,
			only_current_fiscal_year=False, filters=filters,
			accumulated_values=filters.accumulated_values,
		)
		equity = financial_statements.get_data(
			filters.company, "Equity", "Credit", period_list,
			only_current_fiscal_year=False, filters=filters,
			accumulated_values=filters.accumulated_values,
		)
		provisional, total_credit = upstream_balance_sheet.get_provisional_profit_loss(
			asset, liability, equity, period_list, filters.company, currency
		)
		message, opening_balance = upstream_balance_sheet.check_opening_balance(asset, liability, equity)
		data = [*(asset or []), *(liability or []), *(equity or [])]
		if opening_balance and round(opening_balance, 2) != 0:
			unclosed = {
				"account_name": "'" + _("Unclosed Fiscal Years Profit / Loss (Credit)") + "'",
				"account": "'" + _("Unclosed Fiscal Years Profit / Loss (Credit)") + "'",
				"warn_if_negative": True,
				"currency": currency,
			}
			for period in period_list:
				unclosed[period.key] = opening_balance
				if provisional:
					provisional[period.key] -= opening_balance
			unclosed["total"] = opening_balance
			data.append(unclosed)
		# ERPNext returns a nameless row of zeros when there is no provisional result.
		if provisional and provisional.get("account_name"):
			data.append(provisional)
		if total_credit:
			data.append(total_credit)
		columns = financial_statements.get_columns(
			filters.periodicity, period_list, filters.accumulated_values, company=filters.company
		)
		chart = upstream_balance_sheet.get_chart_data(
			filters, period_list, asset, liability, equity, currency
		)
		summary, primitive_summary = upstream_balance_sheet.get_report_summary(
			period_list, asset, liability, equity, provisional, currency, filters
		)
		if filters.get("selected_view") == "Growth":
			financial_statements.compute_growth_view_data(data, period_list)
	return columns, data, message, chart, summary, primitive_summary


def execute_profit_and_loss(filters=None):
	"""Run the stock Profit and Loss calculations on Jalali calendar periods."""
	filters = frappe._dict(filters or {})
	if filters.get("report_template"):
		return JalaliFinancialReportEngine().execute(filters)

	period_list = _periods(filters)
	income = financial_statements.get_data(
		filters.company,
		"Income",
		"Credit",
		period_list,
		filters=filters,
		accumulated_values=filters.accumulated_values,
		ignore_closing_entries=True,
	)
	expense = financial_statements.get_data(
		filters.company,
		"Expense",
		"Debit",
		period_list,
		filters=filters,
		accumulated_values=filters.accumulated_values,
		ignore_closing_entries=True,
	)
	net_profit_loss = upstream_profit_and_loss.get_net_profit_loss(
		income, expense, period_list, filters.company, filters.presentation_currency
	)
	data = [*(income or []), *(expense or [])]
	if net_profit_loss:
		data.append(net_profit_loss)
	columns = financial_statements.get_columns(
		filters.periodicity, period_list, filters.accumulated_values, filters.company
	)
	currency = filters.presentation_currency or frappe.get_cached_value(
		"Company", filters.company, "default_currency"
	)
	chart = upstream_profit_and_loss.get_chart_data(
		filters, period_list, income, expense, net_profit_loss, currency
	)
	summary, primitive_summary = upstream_profit_and_loss.get_report_summary(
		period_list, filters.periodicity, income, expense, net_profit_loss, currency, filters
	)
	if filters.get("selected_view") == "Growth":
		financial_statements.compute_growth_view_data(data, period_list)
	if filters.get("selected_view") == "Margin":
		financial_statements.compute_margin_view_data(data, period_list, filters.accumulated_values)
	return columns, data, None, chart, summary, primitive_summary


def execute_cash_flow(filters=None):
	"""Keep ERPNext's cash-flow sections and calculations, using Jalali periods."""
	filters = frappe._dict(filters or {})
	if filters.get("report_template"):
		return JalaliFinancialReportEngine().execute(filters)

	period_list = _periods(filters)
	sections = upstream_cash_flow.get_cash_flow_accounts()
	income = financial_statements.get_data(
		filters.company, "Income", "Credit", period_list,
		filters=filters, accumulated_values=filters.accumulated_values,
		ignore_closing_entries=True, ignore_accumulated_values_for_fy=True,
	)
	expense = financial_statements.get_data(
		filters.company, "Expense", "Debit", period_list,
		filters=filters, accumulated_values=filters.accumulated_values,
		ignore_closing_entries=True, ignore_accumulated_values_for_fy=True,
	)
	profit = upstream_profit_and_loss.get_net_profit_loss(
		income, expense, period_list, filters.company
	)
	data = []
	summary_data = {}
	currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	for section in sections:
		section_data = []
		data.append({
			"section_name": "'" + section["section_header"] + "'",
			"parent_section": None,
			"indent": 0.0,
			"section": section["section_header"],
			"currency": currency,
		})
		if len(data) == 1 and profit:
			profit.update({
				"indent": 1,
				"parent_section": sections[0]["section_header"],
				"section": profit["account"],
			})
			data.append(profit)
			section_data.append(profit)
		for row in section["account_types"]:
			row_data = upstream_cash_flow.get_account_type_based_data(
				filters.company, row["account_type"], period_list,
				filters.accumulated_values, filters,
			)
			accounts = frappe.get_all(
				"Account", filters={"account_type": row["account_type"], "is_group": 0},
				pluck="name",
			)
			row_data.update({
				"section_name": row["label"],
				"section": row["label"],
				"indent": 1,
				"accounts": accounts,
				"parent_section": section["section_header"],
				"currency": currency,
			})
			data.append(row_data)
			section_data.append(row_data)
		upstream_cash_flow.add_total_row_account(
			data, section_data, section["section_footer"], period_list,
			currency, summary_data, filters,
		)

	change = upstream_cash_flow.add_total_row_account(
		data, data, _("Net Change in Cash"), period_list,
		currency, summary_data, filters, add_blank_row=False,
	)
	if filters.show_opening_and_closing_balance:
		upstream_cash_flow.show_opening_and_closing_balance(
			data, period_list, currency, change, filters
		)
	columns = financial_statements.get_columns(
		filters.periodicity, period_list, filters.accumulated_values, filters.company, True
	)
	chart = upstream_cash_flow.get_chart_data(period_list, data, currency)
	summary = upstream_cash_flow.get_report_summary(summary_data, currency)
	return columns, data, None, chart, summary


def execute_gross_and_net_profit(filters=None):
	"""Retain the stock gross/net account classification with Jalali periods."""
	filters = frappe._dict(filters or {})
	period_list = _periods(filters)
	income = financial_statements.get_data(
		filters.company, "Income", "Credit", period_list,
		filters=filters, accumulated_values=filters.accumulated_values,
		ignore_closing_entries=True, ignore_accumulated_values_for_fy=True, total=False,
	)
	expense = financial_statements.get_data(
		filters.company, "Expense", "Debit", period_list,
		filters=filters, accumulated_values=filters.accumulated_values,
		ignore_closing_entries=True, ignore_accumulated_values_for_fy=True, total=False,
	)
	columns = financial_statements.get_columns(
		filters.periodicity, period_list, filters.accumulated_values, filters.company
	)
	gross_income = upstream_gross_profit.get_revenue(income, period_list)
	gross_expense = upstream_gross_profit.get_revenue(expense, period_list)
	if not gross_income and not gross_expense:
		label = "'" + _("Nothing is included in gross") + "'"
		return columns, [{"account_name": label, "account": label}]
	if not gross_income:
		gross_income = [{}]
	if not gross_expense:
		gross_expense = [{}]
	label = "'" + _("Included in Gross Profit") + "'"
	data = [{"account_name": label, "account": label}, {}, *gross_income, {}, *gross_expense, {}]
	data.append(upstream_gross_profit.get_profit(
		gross_income, gross_expense, period_list, filters.company,
		"Gross Profit", filters.presentation_currency,
	))
	non_gross_income = upstream_gross_profit.get_revenue(income, period_list, 0)
	data.extend([{}, *non_gross_income])
	non_gross_expense = upstream_gross_profit.get_revenue(expense, period_list, 0)
	data.extend([{}, *non_gross_expense])
	data.append({})
	data.append(upstream_gross_profit.get_net_profit(
		non_gross_income, gross_income, gross_expense, non_gross_expense,
		period_list, filters.company, filters.presentation_currency,
	))
	return columns, data


def execute_financial_ratios(filters=None):
	"""Use Jalali periods and tolerate account types absent from a company."""
	filters = frappe._dict(filters or {})
	filters.filter_based_on = "Fiscal Year"
	upstream_ratios.setup_filters(filters)
	period_list = _periods(filters)
	columns, keys = upstream_ratios.get_columns(period_list)
	return columns, _get_ratios_data(filters, period_list, keys)


def _get_ratios_data(filters, period_list, keys):
	data = []
	assets, liabilities, income, expense = upstream_ratios.get_gl_data(filters, period_list, keys)
	current_asset, total_asset = {}, {}
	current_liability, total_liability = {}, {}
	net_sales, total_income = {}, {}
	cogs, total_expense = {}, {}
	quick_asset, direct_expense, fixed_asset = {}, {}, {}
	for key in keys:
		for target, total, account_type, entries, root, net, initial in (
			(current_asset, total_asset, "Current Asset", assets, "Asset", quick_asset, 0),
			(fixed_asset, total_asset, "Fixed Asset", assets, "Asset", {}, 0),
			(current_liability, total_liability, "Current Liability", liabilities, "Liability", {}, 0),
			(cogs, total_expense, "Cost of Goods Sold", expense, "Expense", {}, 0),
			(direct_expense, direct_expense, "Direct Expense", expense, "Expense", {}, 0),
			(net_sales, total_income, "Direct Income", income, "Income", {}, 0),
		):
			upstream_ratios.update_balances(
				target, total, account_type, key, entries or [], root, net, initial
			)
	upstream_ratios.add_liquidity_ratios(
		data, keys, current_asset, current_liability, quick_asset
	)
	upstream_ratios.add_solvency_ratios(
		data, keys, total_asset, total_liability, net_sales,
		cogs, total_income, total_expense,
	)
	_add_safe_turnover_ratios(
		data, keys, period_list, filters, fixed_asset, net_sales, cogs, direct_expense
	)
	return data


def _add_safe_turnover_ratios(
	data, keys, period_list, filters, fixed_asset, net_sales, cogs, direct_expense
):
	precision = frappe.db.get_single_value("System Settings", "float_precision")
	data.append({"ratio": _("Turnover Ratios")})
	averages = {}
	for account_type in ("Receivable", "Payable", "Stock"):
		if frappe.db.exists("Account", {
			"company": filters.company,
			"account_type": account_type,
			"is_group": 0,
		}):
			averages[account_type] = upstream_ratios.avg_ratio_balance(
				account_type, period_list, precision, filters
			)
		else:
			averages[account_type] = {key: 0 for key in keys}
	for label, numerator, denominator in (
		(_("Fixed Asset Turnover Ratio"), net_sales, fixed_asset),
		(_("Debtor Turnover Ratio"), net_sales, averages["Receivable"]),
		(_("Creditor Turnover Ratio"), direct_expense, averages["Payable"]),
		(_("Inventory Turnover Ratio"), cogs, averages["Stock"]),
	):
		row = {"ratio": label}
		for key in keys:
			row[key] = upstream_ratios.calculate_ratio(
				numerator.get(key, 0), denominator.get(key, 0), precision
			)
		data.append(row)
