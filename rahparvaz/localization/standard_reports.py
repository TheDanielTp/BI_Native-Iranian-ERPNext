"""Jalali adapters for standard ERPNext reports; no report metadata is replaced."""

import frappe
from frappe import _

from erpnext.accounts.report import financial_statements
from erpnext.accounts.report.cash_flow import cash_flow as upstream_cash_flow
from erpnext.accounts.report.gross_and_net_profit_report import (
	gross_and_net_profit_report as upstream_gross_profit,
)
from erpnext.accounts.report.profit_and_loss_statement import profit_and_loss_statement as upstream_profit_and_loss

from rahparvaz.rah_parvaz.report.statement_of_financial_position.statement_of_financial_position import (
	_execute_with_jalali_periods,
	_periods,
	JalaliFinancialReportEngine,
)


def execute_balance_sheet(filters=None):
	"""Preserve ERPNext Balance Sheet calculations with Jalali period boundaries."""
	return _execute_with_jalali_periods(frappe._dict(filters or {}))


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
