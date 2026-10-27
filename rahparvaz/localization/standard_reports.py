"""Jalali adapters for standard ERPNext reports; no report metadata is replaced."""

import copy
from contextlib import contextmanager

import frappe
from erpnext.accounts.doctype.financial_report_template.financial_report_engine import (
	DataCollector,
	FilterExpressionParser,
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
from erpnext.accounts.report.profit_and_loss_statement import (
	profit_and_loss_statement as upstream_profit_and_loss,
)
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import flt, getdate

from rahparvaz.accounting.document_kinds import (
	active_exclusions,
	closing_only_query,
	defers_closing,
	excluded_kinds,
	excluding,
	exclusion_query,
	exclusion_sql,
	flow_excluded_kinds,
	reopening_date,
)
from rahparvaz.localization.calendar import get_jalali_period_list

# Set on the filters of a flow statement (profit and loss, cash flow) before its template
# runs, so the template's queries use the flow default for opening and closing documents.
FLOW_STATEMENT = "_flow_statement"
# A Financial Report Row field: which operations the row counts.
SCOPE_FIELD = "rahparvaz_operation_scope"
# A Financial Report Row field: the row takes only the accounts of its filter that no other
# shown row of the same operations takes, so a statement always adds up to the ledger.
REMAINING_FIELD = "rahparvaz_remaining_accounts"
# A Cost Center field: the date its component was classified as discontinued.
DISCONTINUED_FIELD = "rahparvaz_discontinued_from"


def statement_kinds(filters):
	"""The document kinds a statement leaves out: the flow default, or the user's choice."""
	return flow_excluded_kinds(filters) if (filters or {}).get(FLOW_STATEMENT) else excluded_kinds(filters)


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
	def __init__(self, filters, periods, scope=""):
		super().__init__(filters, periods)
		# "", "Continuing" or "Discontinued" (Iranian Accounting Standard 31).
		self.scope = scope or ""
		self._closing_only = False
		self._deferred = {}

	def _apply_standard_filters(self, query, table, doctype: str = "GL Entry"):
		"""Also leave out the chosen document kinds, and keep only the row's operations."""
		query = super()._apply_standard_filters(query, table, doctype)
		kinds = statement_kinds(self.filters)
		if self._closing_only and doctype == "GL Entry":
			query = closing_only_query(query, table, kinds)
		else:
			query = exclusion_query(query, table, kinds, doctype)
		if self.scope and doctype == "GL Entry":
			discontinued = discontinued_cost_centers(self.company, self.filters.get("period_end_date"))
			if self.scope == "Discontinued":
				query = query.where(table.cost_center.isin(discontinued or [""]))
			elif discontinued:
				query = query.where(table.cost_center.isnull() | table.cost_center.notin(discontinued))
		return query

	# A left-out closing document still counts from the company's next opening document on
	# (document_kinds.defers_closing): its amounts move into the opening balance or the
	# period that contains that opening date.

	def _defers_closing(self):
		return not self.filters.get(FLOW_STATEMENT) and defers_closing(statement_kinds(self.filters))

	def _get_opening_balances(self, accounts):
		balances = super()._get_opening_balances(accounts)
		if self._defers_closing():
			start, key = getdate(self.periods[0]["from_date"]), self.periods[0]["key"]
			for account, effective, amount in self._deferred_closing(accounts):
				opening = balances[account].get_period(key) if account in balances else None
				if effective < start and opening:
					opening.opening += amount
		return balances

	def _get_gl_movements(self, account_names):
		rows = super()._get_gl_movements(account_names)
		if self._defers_closing():
			by_account = {row["account"]: row for row in rows}
			for account, effective, amount in self._deferred_closing(account_names):
				period = next(
					(
						p
						for p in self.periods
						if getdate(p["from_date"]) <= effective <= getdate(p["to_date"])
					),
					None,
				)
				if not period:
					continue
				if account not in by_account:
					by_account[account] = frappe._dict(
						account=account, **{p["key"]: 0.0 for p in self.periods}
					)
					rows.append(by_account[account])
				row = by_account[account]
				row[period["key"]] = flt(row.get(period["key"])) + amount
		return rows

	def _deferred_closing(self, account_names):
		"""(account, effective date, amount) of the left-out closing rows that take effect."""
		key = tuple(sorted(account_names))
		if key not in self._deferred:
			gl = frappe.qb.DocType("GL Entry")
			query = (
				frappe.qb.from_(gl)
				.select(gl.account, gl.posting_date, Sum(gl.debit - gl.credit).as_("amount"))
				.where(gl.company == self.company)
				.where(gl.is_cancelled == 0)
				.where(gl.account.isin(list(account_names) or [""]))
				.where(gl.posting_date <= self.periods[-1]["to_date"])
				.groupby(gl.account, gl.posting_date)
			)
			self._closing_only = True
			try:
				query = self._apply_standard_filters(query, gl)
			finally:
				self._closing_only = False
			deferred = []
			for row in self._execute_with_permissions(query, "GL Entry"):
				effective = reopening_date(self.company, row["posting_date"])
				if effective:
					deferred.append((row["account"], effective, flt(row["amount"])))
			self._deferred[key] = deferred
		return self._deferred[key]


class JalaliDataCollector(DataCollector):
	def __init__(self, filters, periods):
		super().__init__(filters, periods)
		self.query_builder = JalaliFinancialQueryBuilder(filters, periods)

	@staticmethod
	def _parse_account_filter(company, report_row):
		"""The stock account selection, with disabled accounts.

		An account disabled after it was used keeps its postings in the periods it was used
		in, as ERPNext's statements without a template count them; leaving it out would make
		the statement differ from the ledger.
		"""
		account = frappe.qb.DocType("Account")
		query = (
			frappe.qb.from_(account)
			.select(account.name, account.account_name, account.account_number)
			.where(account.is_group == 0)
		)
		if company:
			query = query.where(account.company == company)
		condition = FilterExpressionParser().build_condition(report_row, account)
		if condition is None:
			return []
		return query.where(condition).orderby(account.name).run(as_dict=True)

	def _resolve_remaining_accounts(self):
		"""Keep on each remaining-accounts row only the accounts no other shown row places.

		Rows of continuing (or all) operations place accounts for each other; a row of
		discontinued operations places them only for the discontinued rows.
		"""

		def discontinued(request):
			return (request["row"].get(SCOPE_FIELD) or "") == "Discontinued"

		for request in self.account_requests:
			if not request["row"].get(REMAINING_FIELD):
				continue
			placed = {
				account.name
				for other in self.account_requests
				if other is not request
				and not other["row"].get(REMAINING_FIELD)
				and not other["row"].hidden_calculation
				and discontinued(other) == discontinued(request)
				for account in other["accounts"]
			}
			request["accounts"] = [account for account in request["accounts"] if account.name not in placed]

	def collect_all_data(self):
		"""The stock collection, run once per operation scope of the rows and merged."""
		self._resolve_remaining_accounts()
		by_scope = {}
		for request in self.account_requests:
			by_scope.setdefault(request["row"].get(SCOPE_FIELD) or "", []).append(request)
		if set(by_scope) <= {""}:
			return super().collect_all_data()
		merged = {"account_data": {}, "summary": {}, "account_details": {}}
		requests = self.account_requests
		try:
			for scope, scoped_requests in by_scope.items():
				self.account_requests = scoped_requests
				self.query_builder = JalaliFinancialQueryBuilder(self.filters, self.periods, scope)
				for key, values in super().collect_all_data().items():
					merged[key].update(values)
		finally:
			self.account_requests = requests
			self.query_builder = JalaliFinancialQueryBuilder(self.filters, self.periods)
		return merged


def discontinued_cost_centers(company, on_date=None):
	"""Cost centers of components classified as discontinued by ``on_date``, with their children.

	A component is discontinued in every period of a statement whose last date is on or after
	its classification date, so the comparative is re-presented too (Iranian Accounting
	Standard 31). An earlier statement keeps presenting it as continuing.
	"""
	from erpnext.accounts.report.financial_statements import get_cost_centers_with_children

	if not frappe.get_meta("Cost Center").has_field(DISCONTINUED_FIELD):
		return []
	# Both conditions: Frappe compares an empty date as 0001-01-01, so "<=" alone would
	# take every cost center without a date.
	filters = [["company", "=", company], [DISCONTINUED_FIELD, "is", "set"]]
	if on_date:
		filters.append([DISCONTINUED_FIELD, "<=", on_date])
	roots = frappe.get_all("Cost Center", filters=filters, pluck="name")
	return list(get_cost_centers_with_children(roots)) if roots else []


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


_FAST_FLAG = "rahparvaz_fast_statement_queries"


@contextmanager
def _fast_account_queries():
	"""Make ERPNext's per-root GL queries cheap without changing what they return.

	``get_data`` queries every root account of the root type, of every company, and
	forces ``posting_date_company_index``. With all of a company's rows before the
	report date in range, that index reads the whole company's GL once per root (about
	1.3 s each for the Fund's 107k rows, 15 roots). Inside this block, roots of other
	companies are skipped (their accounts cannot carry this company's GL rows; ERPNext
	would reject such a row anyway), and the database picks the index, which for a
	subtree is the account index. Index hints never change a query's result.
	"""
	_install_fast_query_hooks()
	previous = frappe.flags.get(_FAST_FLAG)
	frappe.flags[_FAST_FLAG] = True
	try:
		yield
	finally:
		frappe.flags[_FAST_FLAG] = previous


def _install_fast_query_hooks():
	original_entries = financial_statements.set_gl_entries_by_account
	if getattr(original_entries, "_rahparvaz_fast", False):
		return
	original_conditions = financial_statements.apply_additional_conditions

	def set_gl_entries_by_account(
		company,
		from_date,
		to_date,
		filters,
		gl_entries_by_account,
		root_lft=None,
		root_rgt=None,
		*args,
		**kwargs,
	):
		if (
			frappe.flags.get(_FAST_FLAG)
			and root_lft
			and root_rgt
			and not frappe.db.exists(
				"Account", {"company": company, "lft": (">=", root_lft), "rgt": ("<=", root_rgt)}
			)
		):
			return gl_entries_by_account
		return original_entries(
			company, from_date, to_date, filters, gl_entries_by_account, root_lft, root_rgt, *args, **kwargs
		)

	def apply_additional_conditions(doctype, query, from_date, ignore_closing_entries, filters):
		query = original_conditions(doctype, query, from_date, ignore_closing_entries, filters)
		if frappe.flags.get(_FAST_FLAG) and getattr(query, "_force_indexes", None):
			query = copy.copy(query)
			query._force_indexes = []
		return query

	set_gl_entries_by_account._rahparvaz_fast = True
	financial_statements.set_gl_entries_by_account = set_gl_entries_by_account
	financial_statements.apply_additional_conditions = apply_additional_conditions


_CASH_FLOW_KINDS = "rahparvaz_cash_flow_excluded_kinds"


def _install_cash_flow_hook():
	"""Make the cash flow's account-type sums honour the active document-kind exclusions.

	ERPNext computes them in one query-builder query of its own, which only knows Period
	Closing Vouchers, so the shared query hook does not reach them. Its only extension
	point is the GL Entry permission condition it fetches from ``build_match_conditions``:
	while the wrapped function runs inside an ``excluding`` block, that condition also
	carries the exclusions. Everything else (finance book, cost center, project,
	dimensions, permissions) stays ERPNext's own; outside a block it is the original.
	"""
	from frappe.desk import reportview

	original = upstream_cash_flow.get_account_type_based_gl_data
	if getattr(original, "_rahparvaz_kinds", False):
		return
	original_match = reportview.build_match_conditions

	def build_match_conditions(doctype, *args, **kwargs):
		conditions = original_match(doctype, *args, **kwargs)
		kinds = frappe.flags.get(_CASH_FLOW_KINDS)
		if not kinds or doctype != "GL Entry" or not isinstance(conditions, str):
			return conditions
		return f"({conditions or '1=1'}){exclusion_sql(kinds, '`tabGL Entry`.')}"

	def get_account_type_based_gl_data(company, filters=None):
		kinds = active_exclusions()
		if not kinds:
			return original(company, filters)
		previous = frappe.flags.get(_CASH_FLOW_KINDS)
		frappe.flags[_CASH_FLOW_KINDS] = kinds
		try:
			return original(company, filters)
		finally:
			frappe.flags[_CASH_FLOW_KINDS] = previous

	build_match_conditions._rahparvaz_kinds = True
	get_account_type_based_gl_data._rahparvaz_kinds = True
	if not getattr(original_match, "_rahparvaz_kinds", False):
		reportview.build_match_conditions = build_match_conditions
	upstream_cash_flow.get_account_type_based_gl_data = get_account_type_based_gl_data


def execute_balance_sheet(filters=None):
	"""Preserve ERPNext Balance Sheet calculations with Jalali period boundaries."""
	filters = frappe._dict(filters or {})
	if filters.get("report_template"):
		return JalaliFinancialReportEngine().execute(filters)

	# Closing documents zero every balance on the last day of a year; the statement can
	# leave out whichever kinds the user chose, in ERPNext's own account queries. A left-out
	# closing document still counts once the next year is opened (document_kinds).
	with excluding(excluded_kinds(filters), defer_closing=True), _fast_account_queries():
		period_list = _periods(filters)
		filters.period_start_date = period_list[0].year_start_date
		currency = filters.get("presentation_currency") or frappe.get_cached_value(
			"Company", filters.company, "default_currency"
		)
		asset = financial_statements.get_data(
			filters.company,
			"Asset",
			"Debit",
			period_list,
			only_current_fiscal_year=False,
			filters=filters,
			accumulated_values=filters.accumulated_values,
		)
		liability = financial_statements.get_data(
			filters.company,
			"Liability",
			"Credit",
			period_list,
			only_current_fiscal_year=False,
			filters=filters,
			accumulated_values=filters.accumulated_values,
		)
		equity = financial_statements.get_data(
			filters.company,
			"Equity",
			"Credit",
			period_list,
			only_current_fiscal_year=False,
			filters=filters,
			accumulated_values=filters.accumulated_values,
		)
		provisional, total_credit = upstream_balance_sheet.get_provisional_profit_loss(
			asset,
			liability,
			equity,
			period_list,
			filters.company,
			currency,
			accumulated_values=filters.accumulated_values,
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
			filters.periodicity,
			period_list,
			filters.accumulated_values,
			company=filters.company,
			selected_view=filters.get("selected_view"),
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
	"""Run the stock Profit and Loss calculations on Jalali calendar periods.

	Year-end closing documents are left out (``flow_excluded_kinds``), so a closed year
	shows its result instead of zero.
	"""
	filters = frappe._dict(filters or {})
	filters[FLOW_STATEMENT] = 1
	if filters.get("report_template"):
		return JalaliFinancialReportEngine().execute(filters)

	period_list = _periods(filters)
	with excluding(flow_excluded_kinds(filters)), _fast_account_queries():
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
		income,
		expense,
		period_list,
		filters.company,
		filters.presentation_currency,
		accumulated_values=bool(filters.accumulated_values),
	)
	data = [*(income or []), *(expense or [])]
	if net_profit_loss:
		data.append(net_profit_loss)
	columns = financial_statements.get_columns(
		filters.periodicity,
		period_list,
		filters.accumulated_values,
		filters.company,
		selected_view=filters.get("selected_view"),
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
		financial_statements.compute_margin_view_data(data, period_list)
	return columns, data, None, chart, summary, primitive_summary


def execute_cash_flow(filters=None):
	"""Keep ERPNext's cash-flow sections and calculations, using Jalali periods.

	Opening, closing and account-closing documents are not cash flows and are left out
	(``flow_excluded_kinds``), in the profit line and in the account-type rows alike.
	"""
	filters = frappe._dict(filters or {})
	filters[FLOW_STATEMENT] = 1
	if filters.get("report_template"):
		return JalaliFinancialReportEngine().execute(filters)

	_install_cash_flow_hook()
	with excluding(flow_excluded_kinds(filters)), _fast_account_queries():
		return _execute_cash_flow(filters)


def _execute_cash_flow(filters):
	period_list = _periods(filters)
	sections = upstream_cash_flow.get_cash_flow_accounts()
	income = financial_statements.get_data(
		filters.company,
		"Income",
		"Credit",
		period_list,
		filters=filters,
		accumulated_values=filters.accumulated_values,
		ignore_closing_entries=True,
		ignore_accumulated_values_for_fy=True,
	)
	expense = financial_statements.get_data(
		filters.company,
		"Expense",
		"Debit",
		period_list,
		filters=filters,
		accumulated_values=filters.accumulated_values,
		ignore_closing_entries=True,
		ignore_accumulated_values_for_fy=True,
	)
	profit = upstream_profit_and_loss.get_net_profit_loss(
		income,
		expense,
		period_list,
		filters.company,
		accumulated_values=bool(filters.accumulated_values),
	)
	data = []
	summary_data = {}
	currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	for section in sections:
		section_data = []
		data.append(
			{
				"section_name": "'" + section["section_header"] + "'",
				"parent_section": None,
				"indent": 0.0,
				"section": section["section_header"],
				"currency": currency,
			}
		)
		if len(data) == 1 and profit:
			profit.update(
				{
					"indent": 1,
					"parent_section": sections[0]["section_header"],
					"section": profit["account"],
				}
			)
			data.append(profit)
			section_data.append(profit)
		for row in section["account_types"]:
			row_data = upstream_cash_flow.get_account_type_based_data(
				filters.company,
				row["account_type"],
				period_list,
				filters.accumulated_values,
				filters,
			)
			accounts = frappe.get_all(
				"Account",
				filters={"account_type": row["account_type"], "is_group": 0, "company": filters.company},
				pluck="name",
			)
			row_data.update(
				{
					"section_name": row["label"],
					"section": row["label"],
					"indent": 1,
					"accounts": accounts,
					"parent_section": section["section_header"],
					"currency": currency,
				}
			)
			data.append(row_data)
			section_data.append(row_data)
		upstream_cash_flow.add_total_row_account(
			data,
			section_data,
			section["section_footer"],
			period_list,
			currency,
			summary_data,
			filters,
		)

	change = upstream_cash_flow.add_total_row_account(
		data,
		data,
		_("Net Change in Cash"),
		period_list,
		currency,
		summary_data,
		filters,
		add_blank_row=False,
	)
	if filters.show_opening_and_closing_balance:
		upstream_cash_flow.show_opening_and_closing_balance(data, period_list, currency, change, filters)
	columns = financial_statements.get_columns(
		filters.periodicity, period_list, filters.accumulated_values, filters.company, True
	)
	chart = upstream_cash_flow.get_chart_data(period_list, data, currency)
	summary = upstream_cash_flow.get_report_summary(summary_data, currency)
	return columns, data, None, chart, summary


def execute_gross_and_net_profit(filters=None):
	"""Retain the stock gross/net account classification with Jalali periods.

	Year-end closing documents are left out, as in the Profit and Loss Statement.
	"""
	filters = frappe._dict(filters or {})
	with excluding(flow_excluded_kinds(filters)), _fast_account_queries():
		return _execute_gross_and_net_profit(filters)


def _execute_gross_and_net_profit(filters):
	period_list = _periods(filters)
	income = financial_statements.get_data(
		filters.company,
		"Income",
		"Credit",
		period_list,
		filters=filters,
		accumulated_values=filters.accumulated_values,
		ignore_closing_entries=True,
		ignore_accumulated_values_for_fy=True,
		total=False,
	)
	expense = financial_statements.get_data(
		filters.company,
		"Expense",
		"Debit",
		period_list,
		filters=filters,
		accumulated_values=filters.accumulated_values,
		ignore_closing_entries=True,
		ignore_accumulated_values_for_fy=True,
		total=False,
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
	data.append(
		upstream_gross_profit.get_profit(
			gross_income,
			gross_expense,
			period_list,
			filters.company,
			"Gross Profit",
			filters.presentation_currency,
		)
	)
	non_gross_income = upstream_gross_profit.get_revenue(income, period_list, 0)
	data.extend([{}, *non_gross_income])
	non_gross_expense = upstream_gross_profit.get_revenue(expense, period_list, 0)
	data.extend([{}, *non_gross_expense])
	data.append({})
	data.append(
		upstream_gross_profit.get_net_profit(
			non_gross_income,
			gross_income,
			gross_expense,
			non_gross_expense,
			period_list,
			filters.company,
			filters.presentation_currency,
		)
	)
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
	upstream_ratios.add_liquidity_ratios(data, keys, current_asset, current_liability, quick_asset)
	upstream_ratios.add_solvency_ratios(
		data,
		keys,
		total_asset,
		total_liability,
		net_sales,
		cogs,
		total_income,
		total_expense,
	)
	_add_safe_turnover_ratios(data, keys, period_list, filters, fixed_asset, net_sales, cogs, direct_expense)
	return data


def _add_safe_turnover_ratios(data, keys, period_list, filters, fixed_asset, net_sales, cogs, direct_expense):
	precision = frappe.db.get_single_value("System Settings", "float_precision")
	data.append({"ratio": _("Turnover Ratios")})
	averages = {}
	for account_type in ("Receivable", "Payable", "Stock"):
		if frappe.db.exists(
			"Account",
			{
				"company": filters.company,
				"account_type": account_type,
				"is_group": 0,
			},
		):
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
