"""Read-only integration checks for Jalali adapters on standard report pages."""

import frappe
from erpnext.accounts.report.balance_sheet.balance_sheet import execute as upstream_balance_sheet
from erpnext.accounts.utils import get_fiscal_year

from rahparvaz.accounting.document_kinds import KINDS, exclusion_sql
from rahparvaz.localization.calendar import _label, _next_bucket, from_jalali, to_jalali

ADAPTED = "rahparvaz.localization.standard_reports"
PROFIT_LABELS = ("Profit for the year",)


def _company_years():
	"""Every (company, fiscal year) whose own year has GL rows, oldest first.

	The checks run on whatever data the site holds, not on a particular company.
	"""
	years = frappe.db.sql(
		"""select distinct fy.name, fy.year_start_date, fy.year_end_date, company.name company
		from `tabFiscal Year` fy
		inner join tabCompany company
		where fy.disabled = 0 and (
			exists (select 1 from `tabFiscal Year Company` fyc where fyc.parent = fy.name and fyc.company = company.name)
			or not exists (select 1 from `tabFiscal Year Company` fyc where fyc.parent = fy.name))
		and exists (select 1 from `tabGL Entry` gle where gle.company = company.name and gle.is_cancelled = 0
			and gle.posting_date between fy.year_start_date and fy.year_end_date)
		order by company.name, fy.year_start_date""",
		as_dict=True,
	)
	# Keep a year only where ERPNext itself resolves the company's dates to it.
	return [
		year for year in years if get_fiscal_year(year.year_end_date, company=year.company)[0] == year.name
	]


def _sample_year():
	years = _company_years()
	if not years:
		raise AssertionError("A company with accounting data in one of its fiscal years is required")
	return years[-1]


def _monthly_filters(year, months=6, **extra):
	"""A Date Range over the first Jalali months of a fiscal year, and the column labels it must have."""
	start = to_jalali(year.year_start_date)
	labels, (cursor_year, cursor_month) = [], (start.year, start.month)
	for _ in range(months):
		labels.append(_label(cursor_year, cursor_month, 1))
		cursor_year, cursor_month = _next_bucket(cursor_year, cursor_month, 1)
	end = min(frappe.utils.add_days(from_jalali(cursor_year, cursor_month, 1), -1), year.year_end_date)
	filters = frappe._dict(
		company=year.company,
		filter_based_on="Date Range",
		period_start_date=str(year.year_start_date),
		period_end_date=str(end),
		from_fiscal_year=year.name,
		to_fiscal_year=year.name,
		periodicity="Monthly",
		include_default_book_entries=1,
		selected_view="Report",
	)
	filters.update(extra)
	return filters, labels


def _period_labels(columns):
	return [column["label"] for column in columns if column["fieldname"].startswith("j")]


def _report(name):
	report = frappe.get_doc("Report", name)
	method = report.get_module_method("execute")
	assert method.__module__ == ADAPTED, (name, method.__module__)
	return report


def gl_result(company, from_date, to_date, kinds=KINDS):
	"""Income less expense straight from the GL, leaving out the given document kinds."""
	return frappe.db.sql(
		f"""select coalesce(sum(gle.credit - gle.debit), 0)
		from `tabGL Entry` gle inner join tabAccount account on account.name = gle.account
		where gle.company = %s and gle.is_cancelled = 0 and gle.posting_date between %s and %s
			and account.root_type in ('Income', 'Expense'){exclusion_sql(set(kinds), "gle.")}""",
		(company, from_date, to_date),
	)[0][0]


def _is_profit_label(value):
	value = str(value or "").strip("'")
	return value in PROFIT_LABELS or value in {frappe._(label) for label in PROFIT_LABELS}


def _profit_row(data):
	"""The result row; ERPNext returns no rows at all for a period without income or expense."""
	rows = [row for row in data if row and _is_profit_label(row.get("account"))]
	assert len(rows) <= 1, rows
	return rows[0] if rows else frappe._dict(total=0)


def check_balance_sheet():
	year = _sample_year()
	filters, labels = _monthly_filters(year, accumulated_values=1)
	columns, _rows, _message, chart, *_rest = _report("Balance Sheet").execute_script_report(filters.copy())
	upstream_chart = upstream_balance_sheet(filters.copy())[3]
	assert _period_labels(columns) == labels, (_period_labels(columns), labels)
	assert chart["data"]["labels"] == labels
	for dataset, old_dataset in zip(
		chart["data"]["datasets"], upstream_chart["data"]["datasets"], strict=False
	):
		assert dataset["values"][-1] == old_dataset["values"][-1]
	return {"company": year.company, "periods": labels}


def check_profit_and_loss():
	"""Every company and fiscal year: the result equals the GL without closing documents."""
	report = _report("Profit and Loss Statement")
	checked = []
	for year in _company_years():
		filters = frappe._dict(
			company=year.company,
			filter_based_on="Fiscal Year",
			from_fiscal_year=year.name,
			to_fiscal_year=year.name,
			period_start_date=str(year.year_start_date),
			period_end_date=str(year.year_end_date),
			periodicity="Yearly",
			accumulated_values=1,
			include_default_book_entries=1,
		)
		expected = gl_result(year.company, year.year_start_date, year.year_end_date)
		profit = _profit_row(report.execute_script_report(filters.copy())[1])
		assert abs(profit["total"] - expected) < 0.01, (year.company, year.name, profit["total"], expected)

		# Asking for the account-closing documents gives the GL with them.
		with_closing = gl_result(
			year.company, year.year_start_date, year.year_end_date, kinds=set(KINDS) - {"account_closing"}
		)
		data = report.execute_script_report(dict(filters, include_account_closing_documents=1))[1]
		included_total = _profit_row(data)["total"]
		assert abs(included_total - with_closing) < 0.01, (
			year.company,
			year.name,
			included_total,
			with_closing,
		)

		# The months add up to the year.
		monthly = report.execute_script_report(dict(filters, periodicity="Monthly", accumulated_values=0))
		keys = [column["fieldname"] for column in monthly[0] if column["fieldname"].startswith("j")]
		month_sum = sum(_profit_row(monthly[1]).get(key) or 0 for key in keys)
		assert abs(month_sum - expected) < 0.01, (year.company, year.name, month_sum, expected)
		checked.append((year.company, year.name, expected, with_closing))
	assert checked
	return {"checked": checked}


def check_cash_flow():
	year = _sample_year()
	filters, labels = _monthly_filters(year, accumulated_values=0, show_opening_and_closing_balance=0)
	columns, data, _message, chart, _summary = _report("Cash Flow").execute_script_report(filters.copy())
	assert _period_labels(columns) == labels, (_period_labels(columns), labels)
	assert chart["data"]["labels"] == labels
	keys = [column["fieldname"] for column in columns if column["fieldname"].startswith("j")]
	profit = [row for row in data if row and row.get("indent") == 1 and _is_profit_label(row.get("section"))]
	expected = gl_result(year.company, filters.period_start_date, filters.period_end_date)
	actual = sum(profit[0].get(key) or 0 for key in keys) if profit else 0
	assert abs(actual - expected) < 0.01, (actual, expected)
	return {"company": year.company, "periods": labels, "profit": expected}


def check_profit_and_loss_views():
	"""Growth and Margin views run (ERPNext 16.52 changed both helpers) and have no Total column."""
	year = _sample_year()
	report = _report("Profit and Loss Statement")
	filters, labels = _monthly_filters(year, accumulated_values=0)
	report_columns = report.execute_script_report(filters.copy())[0]
	assert any(column["fieldname"] == "total" for column in report_columns), (
		"a monthly report has a Total column"
	)
	views = {}
	for view in ("Growth", "Margin"):
		columns, data, *_ = report.execute_script_report(dict(filters, selected_view=view))
		assert _period_labels(columns) == labels, (view, _period_labels(columns), labels)
		assert not any(column["fieldname"] == "total" for column in columns), (
			view,
			"no Total of percentages",
		)
		views[view] = len(data)
	# In the Margin view the income row is the base: 100% wherever there is income.
	columns, data, *_ = report.execute_script_report(dict(filters, selected_view="Margin"))
	keys = [column["fieldname"] for column in columns if column["fieldname"].startswith("j")]
	income = next((row for row in data if row and row.get("account_name") == frappe._("Income")), None)
	if income:
		assert all(income.get(key) in (100, 0, None) for key in keys), income
	return {"company": year.company, "rows": views}


def _account_type_gl(company, account_type, from_date, to_date, kinds):
	"""ERPNext's cash-flow sum for one account type, straight from the GL, without the given kinds."""
	default_book = frappe.get_cached_value("Company", company, "default_finance_book") or ""
	total = frappe.db.sql(
		f"""select coalesce(sum(gle.credit - gle.debit), 0)
		from `tabGL Entry` gle inner join tabAccount account on account.name = gle.account
		where gle.company = %s and gle.is_cancelled = 0 and gle.posting_date between %s and %s
			and gle.voucher_type != 'Period Closing Voucher'
			and account.company = %s and account.is_group = 0 and account.account_type = %s
			and coalesce(gle.finance_book, '') in ('', %s){exclusion_sql(set(kinds), "gle.")}""",
		(company, from_date, to_date, company, account_type, default_book),
	)[0][0]
	return -total if account_type == "Depreciation" else total


def check_cash_flow_account_types():
	"""The working-capital rows use ERPNext's own query plus the document-kind exclusions.

	For every company and fiscal year, each row equals the GL without opening and closing
	documents (and with them when they are asked for), lists only the company's accounts,
	and honours the filters ERPNext's query knows: a project without entries leaves it 0.
	"""
	from erpnext.accounts.report.cash_flow.cash_flow import get_cash_flow_accounts

	report = _report("Cash Flow")
	types = {
		account_type["label"]: account_type["account_type"]
		for section in get_cash_flow_accounts()
		for account_type in section["account_types"]
	}
	everything = dict(
		include_opening_documents=1, include_closing_documents=1, include_account_closing_documents=1
	)
	checked, busiest = [], None
	for year in _company_years():
		filters = frappe._dict(
			company=year.company,
			filter_based_on="Fiscal Year",
			from_fiscal_year=year.name,
			to_fiscal_year=year.name,
			period_start_date=str(year.year_start_date),
			period_end_date=str(year.year_end_date),
			periodicity="Yearly",
			accumulated_values=0,
			include_default_book_entries=1,
			show_opening_and_closing_balance=0,
			selected_view="Report",
		)
		company_accounts = set(frappe.get_all("Account", {"company": year.company}, pluck="name"))
		for extra, kinds in (({}, KINDS), (everything, ())):
			columns, data, *_ = report.execute_script_report(dict(filters, **extra))
			keys = [
				column["fieldname"]
				for column in columns
				if column.get("fieldtype") == "Currency" and column["fieldname"] != "total"
			]
			assert len(keys) == 1, keys
			rows = {row.get("section"): row for row in data if row and row.get("section") in types}
			for label, account_type in types.items():
				row = rows[label]
				assert set(row["accounts"]) <= company_accounts, (
					year.company,
					label,
					"accounts of another company",
				)
				expected = _account_type_gl(
					year.company, account_type, year.year_start_date, year.year_end_date, kinds
				)
				actual = row.get(keys[0]) or 0
				assert abs(actual - expected) < 0.01, (
					year.company,
					year.name,
					label,
					bool(kinds),
					actual,
					expected,
				)
				if kinds and expected and (not busiest or abs(expected) > busiest[2]):
					busiest = (filters, keys[0], abs(expected))
		checked.append((year.company, year.name))
	if busiest:
		filters, key, _amount = busiest
		_columns, data, *_ = report.execute_script_report(dict(filters, project=["Zz No Such Project"]))
		moved = [
			(row["section"], row.get(key))
			for row in data
			if row and row.get("section") in types and row.get(key)
		]
		assert not moved, moved
	return {
		"checked": len(checked),
		"project_filter_on": busiest and (busiest[0].company, busiest[0].from_fiscal_year),
	}


def check_cash_flow_filters_reach_account_types():
	"""On the test company (rolled back): a typed account with an ordinary and an opening entry.

	The working-capital row leaves the opening document out unless it is asked for, and a
	project filter, which ERPNext's query applies, also reaches the row while kinds are left out.
	"""
	from erpnext.accounts.report.cash_flow.cash_flow import get_cash_flow_accounts

	from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number

	year_name, start, end = get_fiscal_year(frappe.utils.nowdate(), company=COMPANY)
	parent = frappe.db.get_value(
		"Account", {"company": COMPANY, "root_type": "Equity", "is_group": 1}, "name", order_by="lft desc"
	)
	account = (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": "Zz Cash Flow Equity",
				"parent_account": parent,
				"account_type": "Equity",
				"is_group": 0,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
	cash = _account_by_number("110202")
	for amount, extra in (
		(100, {}),
		(40, {"voucher_type": "Opening Entry", "is_opening": "Yes", "posting_date": str(start)}),
	):
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": frappe.utils.nowdate(),
				"voucher_type": "Journal Entry",
				"accounts": [
					{"account": cash, "debit_in_account_currency": amount},
					{"account": account, "credit_in_account_currency": amount},
				],
				**extra,
			}
		).insert(ignore_permissions=True)
		entry.submit()
	label = next(
		row["label"]
		for section in get_cash_flow_accounts()
		for row in section["account_types"]
		if row["account_type"] == "Equity"
	)
	filters = frappe._dict(
		company=COMPANY,
		filter_based_on="Fiscal Year",
		from_fiscal_year=year_name,
		to_fiscal_year=year_name,
		period_start_date=str(start),
		period_end_date=str(end),
		periodicity="Yearly",
		accumulated_values=0,
		include_default_book_entries=1,
		show_opening_and_closing_balance=0,
		selected_view="Report",
	)
	report = _report("Cash Flow")

	def equity_row(**extra):
		columns, data, *_ = report.execute_script_report(dict(filters, **extra))
		key = next(
			column["fieldname"]
			for column in columns
			if column.get("fieldtype") == "Currency" and column["fieldname"] != "total"
		)
		return next(row for row in data if row and row.get("section") == label).get(key) or 0

	without = _account_type_gl(COMPANY, "Equity", start, end, KINDS)
	with_all = _account_type_gl(COMPANY, "Equity", start, end, ())
	assert with_all - without == 40, (without, with_all)
	assert abs(equity_row() - without) < 0.01, (equity_row(), without)
	everything = dict(
		include_opening_documents=1, include_closing_documents=1, include_account_closing_documents=1
	)
	assert abs(equity_row(**everything) - with_all) < 0.01, (equity_row(**everything), with_all)
	assert equity_row(project=["Zz No Such Project"]) == 0, "the project filter reaches the row"
	return {"company": COMPANY, "fiscal_year": year_name, "without_kinds": without, "with_kinds": with_all}


def check_gross_and_net_profit():
	year = _sample_year()
	filters, labels = _monthly_filters(year, accumulated_values=1)
	columns, data, *_ = _report("Gross and Net Profit Report").execute_script_report(filters.copy())
	assert _period_labels(columns) == labels, (_period_labels(columns), labels)
	assert data
	return {"company": year.company, "rows": len(data), "periods": labels}


def check_financial_ratios():
	year = _sample_year()
	filters = frappe._dict(
		company=year.company,
		from_fiscal_year=year.name,
		to_fiscal_year=year.name,
		periodicity="Monthly",
		include_default_book_entries=1,
	)
	columns, data, *_ = _report("Financial Ratios").execute_script_report(filters)
	labels = _period_labels(columns)
	start = to_jalali(year.year_start_date)
	assert len(labels) == 12 and labels[0] == _label(start.year, start.month, 1), labels
	assert len(data) == 14, len(data)
	assert all(
		all(row.get(column["fieldname"]) is not None for column in columns[1:])
		for row in data
		if any(column["fieldname"] in row for column in columns[1:])
	)
	return {"company": year.company, "rows": len(data), "periods": labels}


def check_fiscal_quarter_report():
	"""Check that the stock report page and its chart use fiscal quarters."""
	year = _sample_year()
	financial_year, fiscal_start, fiscal_end = year.name, year.year_start_date, year.year_end_date
	filters = frappe._dict(
		company=year.company,
		from_fiscal_year=financial_year,
		to_fiscal_year=financial_year,
		filter_based_on="Fiscal Year",
		periodicity="Quarterly",
		accumulated_values=1,
		include_default_book_entries=1,
		selected_view="Report",
	)
	result = frappe.get_doc("Report", "Balance Sheet").execute_script_report(filters)
	columns, chart = result[0], result[3]
	period_columns = [column for column in columns if column["fieldname"].startswith("fy")]
	labels = [column["label"] for column in period_columns]
	assert len(labels) == 4, labels
	assert labels[0] == f"سه‌ماهه ۱ سال مالی {financial_year}".translate(
		str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
	), labels
	assert chart["data"]["labels"] == labels, chart["data"]["labels"]
	monthly_filters = filters.copy()
	monthly_filters.update(
		filter_based_on="Date Range",
		period_start_date=fiscal_start,
		period_end_date=fiscal_end,
		periodicity="Monthly",
	)
	monthly_chart = frappe.get_doc("Report", "Balance Sheet").execute_script_report(monthly_filters)[3]
	for fiscal_dataset, monthly_dataset in zip(
		chart["data"]["datasets"], monthly_chart["data"]["datasets"], strict=False
	):
		assert fiscal_dataset["values"][-1] == monthly_dataset["values"][-1]
	return {"company": year.company, "periods": labels}


def check_fiscal_half_year_reports():
	"""Check every adapted financial report uses the shared fiscal periods."""
	year = _sample_year()
	financial_year = year.name
	filters = frappe._dict(
		company=year.company,
		from_fiscal_year=financial_year,
		to_fiscal_year=financial_year,
		filter_based_on="Fiscal Year",
		periodicity="Half-Yearly",
		accumulated_values=1,
		include_default_book_entries=1,
		selected_view="Report",
	)
	checked = {}
	for name in (
		"Balance Sheet",
		"Profit and Loss Statement",
		"Cash Flow",
		"Gross and Net Profit Report",
		"Financial Ratios",
	):
		result = frappe.get_doc("Report", name).execute_script_report(filters.copy())
		labels = [column["label"] for column in result[0] if column["fieldname"].startswith("fy")]
		assert len(labels) == 2, (name, labels)
		assert labels[0].startswith("شش‌ماهه ۱ سال مالی"), (name, labels)
		if len(result) > 3 and result[3] and isinstance(result[3], dict):
			assert result[3]["data"]["labels"] == labels, name
		checked[name] = labels
	return checked


def check_financial_statements_live():
	"""ERPNext's adapted statements run live: no background job, the result comes back at once, and a slow run cannot
	turn one into a background report."""
	import json
	import time
	from unittest import mock

	from frappe.desk.query_report import run as run_report

	from rahparvaz.localization.report_extension import LIVE_STATEMENTS

	timings = {}
	for name in LIVE_STATEMENTS:
		assert not frappe.db.get_value("Report", name, "prepared_report"), name
	year = max(_company_years(), key=lambda year: frappe.db.count("GL Entry", {"company": year.company}))
	filters = {
		"company": year.company,
		"filter_based_on": "Fiscal Year",
		"from_fiscal_year": year.name,
		"to_fiscal_year": year.name,
		"period_start_date": str(year.year_start_date),
		"period_end_date": str(year.year_end_date),
		"periodicity": "Monthly",
		"accumulated_values": 1,
		"include_default_book_entries": 1,
	}
	for name in ("Profit and Loss Statement", "Balance Sheet"):
		started = time.time()
		result = run_report(name, filters=json.dumps(filters))
		timings[name] = round(time.time() - started, 1)
		assert not result.get("prepared_report") and not result.get("doc"), (name, result.keys())
		assert result.get("result"), name
	# Whatever the stored flag says, Frappe's watcher that switches a report over after 15 seconds is never started.
	report = frappe.get_doc("Report", "Gross and Net Profit Report")
	report.disable_prepared_report_automation = 0
	with mock.patch("frappe.core.doctype.report.report.threading.Timer") as watcher:
		report.execute_script_report(frappe._dict(filters))
	assert not watcher.called, "the automation watcher started"
	return {"company": year.company, "fiscal_year": year.name, "seconds": timings}
