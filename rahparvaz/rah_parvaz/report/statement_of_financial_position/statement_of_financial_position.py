"""Iranian presentation of ERPNext's Balance Sheet, without changing its calculations."""

import frappe
from frappe import _
from frappe.utils import cint

from erpnext.accounts.doctype.financial_report_template.financial_report_engine import (
	FinancialReportEngine,
	get_xlsx_styles,  # noqa: F401 - report export hook
)
from erpnext.accounts.report import financial_statements
from erpnext.accounts.report.balance_sheet import balance_sheet as upstream_balance_sheet

from rahparvaz.localization.calendar import get_jalali_period_list


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)

	_check_memorandum_is_separate(filters.company)
	level = _requested_level(filters)
	result = list(_execute_with_jalali_periods(filters))
	if len(result) < 4:
		frappe.throw(_("Unexpected Balance Sheet report result."))
	data = result[1] or []
	if filters.get("report_template"):
		# Financial Report Templates have their own hierarchy; the stock engine
		# already restricts account selections to enabled leaf accounts.
		return tuple(result)

	excluded = _former_memorandum_accounts(filters.company)
	data = [row for row in data if not row.get("account") or row.get("account") not in excluded]
	equity_label = _equity_label(filters.company, excluded)
	for row in data:
		_translate_special_row(row, equity_label)
	if level is not None:
		data = _at_exact_level(data, level)
	result[1] = data
	_translate_chart(result[3], equity_label)
	if len(result) > 4:
		_translate_summary(result[4], equity_label)
	return tuple(result)


class JalaliFinancialReportEngine(FinancialReportEngine):
	"""Keep template calculations while replacing only the period construction."""

	def _initialize_context(self, filters):
		context = super()._initialize_context(filters)
		context.period_list = _periods(filters)
		context.raw_data["period_keys"] = [period.key for period in context.period_list]
		return context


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


def _execute_with_jalali_periods(filters):
	if filters.get("report_template"):
		return JalaliFinancialReportEngine().execute(filters)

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
	if provisional:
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


def _requested_level(filters):
	if filters.get("report_template"):
		return None
	value = filters.get("account_level") or "All Levels"
	if value == "All Levels":
		return None
	level = cint(value)
	if str(level) != str(value) or not 1 <= level <= 20:
		frappe.throw(_("Account Level must be between 1 and 20."))
	return level


def _at_exact_level(data, level):
	rows = []
	for row in data:
		if row.get("indent") is not None:
			if cint(row.get("indent")) != level - 1:
				continue
			# There are no visible ancestors in an exact-level view. Suppress the
			# tree metadata so Frappe does not render orphaned tree nodes.
			row = dict(row)
			row.pop("indent", None)
			row.pop("parent_account", None)
		rows.append(row)
	return rows


def _equity_label(company, excluded):
	roots = frappe.get_all(
		"Account",
		filters={"company": company, "root_type": "Equity", "parent_account": ["is", "not set"]},
		fields=["name", "account_name"],
	)
	return _("Shareholders' equity") if any("سهام" in row.account_name for row in roots if row.name not in excluded) else _("Equity ownership")


def _translate_special_row(row, equity_label):
	if not row.get("account_name"):
		return
	stock_label = str(row.get("account_name")).strip("'")
	labels = {
		"Total Asset (Debit)": _("Total assets"),
		"Total Liability (Credit)": _("Total liabilities"),
		"Total Equity (Credit)": _("Total shareholders' equity") if equity_label == _("Shareholders' equity") else _("Total equity"),
		"Total (Credit)": _("Total liabilities and equity"),
		"Provisional Profit / Loss (Credit)": _("Provisional profit (loss)"),
		"Unclosed Fiscal Years Profit / Loss (Credit)": _("Unclosed prior years' profit (loss)"),
	}
	for english, persian in labels.items():
		if stock_label in (english, _(english)):
			row["account_name"] = persian
			# ERPNext uses a synthetic account name for totals. It must not
			# navigate to a nonexistent Account when the user clicks it.
			if str(row.get("account") or "").startswith("'"):
				row["account"] = None
			break
	else:
		# financial_statements.add_total_row assembles this label from separately
		# translated words, so translating the complete English phrase will not
		# match it on a Persian site.
		for root_type, balance, label in (
			("Asset", "Debit", _("Total assets")),
			("Liability", "Credit", _("Total liabilities")),
			("Equity", "Credit", _("Total shareholders' equity") if equity_label == _("Shareholders' equity") else _("Total equity")),
		):
			assembled = _("Total {0} ({1})").format(_(root_type), _(balance))
			if stock_label == assembled:
				row["account_name"] = label
				row["account"] = None
				break


def _translate_chart(chart, equity_label):
	if not chart:
		return
	labels = {
		"Assets": _("Assets"),
		"Liabilities": _("Liabilities"),
		"Equity": equity_label,
	}
	for dataset in (chart.get("data") or {}).get("datasets") or []:
		for english, persian in labels.items():
			if dataset.get("name") in (english, _(english)):
				dataset["name"] = persian
				break


def _translate_summary(summary, equity_label):
	labels = {
		"Total Asset": _("Total assets"),
		"Total Liability": _("Total liabilities"),
		"Total Equity": _("Total shareholders' equity") if equity_label == _("Shareholders' equity") else _("Total equity"),
		"Provisional Profit / Loss (Credit)": _("Provisional profit (loss)"),
	}
	for item in summary or []:
		for english, persian in labels.items():
			if item.get("label") in (english, _(english)):
				item["label"] = persian
				break


def _check_memorandum_is_separate(company):
	if not frappe.db.exists("DocType", "Memorandum Account"):
		return
	for table, active_condition in (("GL Entry", "gl.is_cancelled = 0"), ("Account Closing Balance", "1 = 1")):
		if not frappe.db.table_exists(table):
			continue
		posted = frappe.db.sql(
			f"""select count(*) from `tab{table}` gl
			inner join `tabMemorandum Account` memo on memo.source_account = gl.account
			where memo.company = %s and gl.company = %s and {active_condition}""",
			(company, company),
		)[0][0]
		if posted:
			frappe.throw(_("Active memorandum entries remain in the financial general ledger; reconcile them before generating this statement."))


def _former_memorandum_accounts(company):
	"""Hide historical Account shells retained for canceled-voucher audit."""
	if not frappe.db.exists("DocType", "Memorandum Account"):
		return set()
	excluded = set(frappe.get_all(
		"Memorandum Account",
		filters={"company": company, "source_account": ["is", "set"]},
		pluck="source_account",
	))
	if not excluded:
		return excluded
	accounts = frappe.get_all("Account", filters={"company": company}, fields=["name", "parent_account"])
	children = {}
	for account in accounts:
		children.setdefault(account.parent_account, []).append(account.name)
	changed = True
	while changed:
		changed = False
		for account in accounts:
			if account.name not in excluded and children.get(account.name) and all(child in excluded for child in children[account.name]):
				excluded.add(account.name)
				changed = True
	return excluded
