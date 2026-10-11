"""Read-only integration checks for Jalali adapters on standard report pages."""

import frappe

from erpnext.accounts.report.balance_sheet.balance_sheet import execute as upstream_balance_sheet
from erpnext.accounts.report.cash_flow.cash_flow import execute as upstream_cash_flow
from erpnext.accounts.report.gross_and_net_profit_report.gross_and_net_profit_report import (
	execute as upstream_gross_profit,
)
from erpnext.accounts.report.profit_and_loss_statement.profit_and_loss_statement import (
	execute as upstream_profit_and_loss,
)
from erpnext.accounts.utils import get_fiscal_year


def check_balance_sheet():
	company = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0}, "company"
	)
	if not company:
		raise AssertionError("A company with accounting data is required for this integration check")
	filters = frappe._dict(
		company=company,
		filter_based_on="Date Range",
		period_start_date="2026-03-21",
		period_end_date="2026-09-29",
		periodicity="Monthly",
		accumulated_values=1,
		include_default_book_entries=1,
		selected_view="Report",
	)
	report = frappe.get_doc("Report", "Balance Sheet")
	method = report.get_module_method("execute")
	assert method.__module__ == "rahparvaz.localization.standard_reports", method.__module__
	columns, _rows, _message, chart, *_rest = report.execute_script_report(filters.copy())
	upstream_columns, _upstream_rows, _upstream_message, upstream_chart, *_ = upstream_balance_sheet(
		filters.copy()
	)
	labels = [column["label"] for column in columns if column["fieldname"].startswith("j")]
	assert labels[0] == "فروردین ۱۴۰۵", labels
	assert labels[-1] == "مهر ۱۴۰۵", labels
	assert len(labels) == 7, labels
	assert chart["data"]["labels"] == labels
	for dataset, old_dataset in zip(chart["data"]["datasets"], upstream_chart["data"]["datasets"]):
		assert dataset["values"][-1] == old_dataset["values"][-1]
	return {"company": company, "periods": labels, "upstream_columns": len(upstream_columns)}


def check_profit_and_loss():
	company = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0}, "company"
	)
	if not company:
		raise AssertionError("A company with accounting data is required for this integration check")
	filters = frappe._dict(
		company=company,
		filter_based_on="Date Range",
		period_start_date="2026-03-21",
		period_end_date="2026-09-29",
		periodicity="Monthly",
		accumulated_values=1,
		include_default_book_entries=1,
		selected_view="Report",
	)
	report = frappe.get_doc("Report", "Profit and Loss Statement")
	method = report.get_module_method("execute")
	assert method.__module__ == "rahparvaz.localization.standard_reports", method.__module__
	columns, _rows, _message, chart, summary, *_rest = report.execute_script_report(filters.copy())
	upstream_result = upstream_profit_and_loss(filters.copy())
	labels = [column["label"] for column in columns if column["fieldname"].startswith("j")]
	assert labels[0] == "فروردین ۱۴۰۵", labels
	assert labels[-1] == "مهر ۱۴۰۵", labels
	assert len(labels) == 7, labels
	assert chart["data"]["labels"] == labels
	for dataset, old_dataset in zip(chart["data"]["datasets"], upstream_result[3]["data"]["datasets"]):
		assert dataset["values"][-1] == old_dataset["values"][-1]
	for item, old_item in zip(summary, upstream_result[4]):
		assert item["value"] == old_item["value"], (item, old_item)
	return {"company": company, "periods": labels}


def check_cash_flow():
	company = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0}, "company"
	)
	if not company:
		raise AssertionError("A company with accounting data is required for this integration check")
	filters = frappe._dict(
		company=company,
		filter_based_on="Date Range",
		period_start_date="2026-03-21",
		period_end_date="2026-09-29",
		periodicity="Monthly",
		accumulated_values=0,
		include_default_book_entries=1,
		show_opening_and_closing_balance=0,
	)
	report = frappe.get_doc("Report", "Cash Flow")
	method = report.get_module_method("execute")
	assert method.__module__ == "rahparvaz.localization.standard_reports", method.__module__
	columns, _rows, _message, chart, summary = report.execute_script_report(filters.copy())
	upstream_result = upstream_cash_flow(filters.copy())
	labels = [column["label"] for column in columns if column["fieldname"].startswith("j")]
	assert labels[0] == "فروردین ۱۴۰۵", labels
	assert labels[-1] == "مهر ۱۴۰۵", labels
	assert len(labels) == 7, labels
	assert chart["data"]["labels"] == labels
	for dataset, old_dataset in zip(chart["data"]["datasets"], upstream_result[3]["data"]["datasets"]):
		assert round(sum(value or 0 for value in dataset["values"]), 2) == round(
			sum(value or 0 for value in old_dataset["values"]), 2
		)
	for item, old_item in zip(summary, upstream_result[4]):
		assert item["value"] == old_item["value"], (item, old_item)
	return {"company": company, "periods": labels}


def check_gross_and_net_profit():
	company = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0}, "company"
	)
	filters = frappe._dict(
		company=company,
		from_fiscal_year="1405-1406",
		to_fiscal_year="1405-1406",
		filter_based_on="Date Range",
		period_start_date="2026-03-21",
		period_end_date="2026-09-29",
		periodicity="Monthly",
		accumulated_values=1,
		include_default_book_entries=1,
	)
	name = "Gross and Net Profit Report"
	report = frappe.get_doc("Report", name)
	method = report.get_module_method("execute")
	assert method.__module__ == "rahparvaz.localization.standard_reports", (name, method.__module__)
	columns, data, *_ = report.execute_script_report(filters.copy())
	labels = [column["label"] for column in columns if column["fieldname"].startswith("j")]
	assert labels[0] == "فروردین ۱۴۰۵", labels
	assert labels[-1] == "مهر ۱۴۰۵" and len(labels) == 7, labels
	assert data
	original = upstream_gross_profit(filters.copy())
	assert len(data) == len(original[1]), (len(data), len(original[1]))
	return {"rows": len(data), "periods": labels}


def check_financial_ratios():
	company = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0}, "company"
	)
	filters = frappe._dict(
		company=company,
		from_fiscal_year="1405-1406",
		to_fiscal_year="1405-1406",
		periodicity="Monthly",
		include_default_book_entries=1,
	)
	report = frappe.get_doc("Report", "Financial Ratios")
	method = report.get_module_method("execute")
	assert method.__module__ == "rahparvaz.localization.standard_reports", method.__module__
	columns, data, *_ = report.execute_script_report(filters)
	labels = [column["label"] for column in columns if column["fieldname"].startswith("j")]
	assert labels[0] == "فروردین ۱۴۰۵", labels
	assert labels[-1] == "اسفند ۱۴۰۵" and len(labels) == 12, labels
	assert len(data) == 14, len(data)
	assert all(
		all(row.get(column["fieldname"]) is not None for column in columns[1:])
		for row in data if any(column["fieldname"] in row for column in columns[1:])
	)
	return {"company": company, "rows": len(data), "periods": labels}


def check_fiscal_quarter_report():
	"""Check that the stock report page and its chart use fiscal quarters."""
	entry = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0},
		["company", "posting_date"], as_dict=True,
	)
	if not entry:
		raise AssertionError("A company with accounting data is required")
	financial_year, fiscal_start, fiscal_end = get_fiscal_year(
		entry.posting_date, company=entry.company
	)
	filters = frappe._dict(
		company=entry.company,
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
		chart["data"]["datasets"], monthly_chart["data"]["datasets"]
	):
		assert fiscal_dataset["values"][-1] == monthly_dataset["values"][-1]
	return {"company": entry.company, "periods": labels}


def check_fiscal_half_year_reports():
	"""Check every adapted financial report uses the shared fiscal periods."""
	entry = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0},
		["company", "posting_date"], as_dict=True,
	)
	financial_year = get_fiscal_year(entry.posting_date, company=entry.company)[0]
	filters = frappe._dict(
		company=entry.company,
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
		"Balance Sheet", "Profit and Loss Statement",
		"Cash Flow", "Gross and Net Profit Report", "Financial Ratios",
	):
		result = frappe.get_doc("Report", name).execute_script_report(filters.copy())
		labels = [
			column["label"] for column in result[0]
			if column["fieldname"].startswith("fy")
		]
		assert len(labels) == 2, (name, labels)
		assert labels[0].startswith("شش‌ماهه ۱ سال مالی"), (name, labels)
		if len(result) > 3 and result[3] and isinstance(result[3], dict):
			assert result[3]["data"]["labels"] == labels, name
		checked[name] = labels
	return checked
