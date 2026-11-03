"""صورت وضعیت مالی: the statutory statement, or ERPNext's Balance Sheet over the account tree.

The statutory basis (the default) presents the company's layout as Iranian Accounting
Standard 1 and the Audit Organization's model statement ask (``financial_reporting.statements``).
The books basis («طبق دفاتر») is ERPNext's Balance Sheet as the chart of accounts holds it,
with its own filters, periods and views.
"""

import frappe
from erpnext.accounts.doctype.financial_report_template.financial_report_engine import (
	get_xlsx_styles,  # Frappe report export hook
)
from frappe import _

from rahparvaz.accounting.document_kinds import excluded_kinds
from rahparvaz.financial_reporting.statements import BALANCE_SHEET, BOOKS, run_statement
from rahparvaz.localization.standard_reports import execute_balance_sheet
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement.iranian_profit_and_loss_statement import (
	get_chart,
	get_columns,
	get_data,
	get_message,
	get_summary,
)

# Lines summarised above the statement and drawn in its chart.
SUMMARY_LINES = ("TA", "TL", "TE")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if filters.get("basis") == BOOKS:
		return execute_books(filters)
	run = run_statement(filters, BALANCE_SHEET)
	run.summary_codes = SUMMARY_LINES
	return get_columns(run), get_data(run, filters), get_message(run), get_chart(run), get_summary(run)


def execute_books(filters):
	"""The balance sheet as the books hold it: ERPNext's, over the company's account tree."""
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)

	# This is the stock Balance Sheet result, including its filters, Jalali periods,
	# chart, report summary, growth view and period-closing logic.
	result = list(execute_balance_sheet(filters) or ())
	if not result:
		# Grouped by a dimension that has no values for the company: nothing to show, as in ERPNext.
		return [], []
	# The stock Balance Sheet returns six items; a Financial Report Template, four.
	if len(result) < 4:
		frappe.throw(_("Unexpected Balance Sheet report result."))
	columns, data, message, chart = result[:4]
	summary = result[4] if len(result) > 4 else None
	_translate_summary(summary)
	_translate_chart(chart)
	_use_bar_chart_for_single_period(chart)

	if not filters.get("report_template"):
		data = _chart_rows(filters.company, data)
		columns = _chart_columns(columns)
		if not any(row.get("statement_account") for row in data):
			message = message or _empty_statement_message(excluded_kinds(filters))
	else:
		for row in data or []:
			if row:
				_translate_total(row)

	result[:4] = [columns, data, message, chart]
	return tuple(result)


def _empty_statement_message(excluded):
	"""Say why a statement has no accounts, instead of showing a silent blank table."""
	if "closing" in excluded:
		return "هیچ حسابی با مانده در بازه انتخاب‌شده وجود ندارد."
	return (
		"هیچ حسابی با مانده نشان داده نشد. اسناد اختتامیه مانده حساب‌های دائمی را در پایان سال صفر می‌کنند؛ "
		"برای دیدن وضعیت مالی پیش از آن، گزینه «نادیده گرفتن اسناد اختتامیه» را فعال کنید."
	)


def _chart_columns(columns):
	"""Show real account codes and titles separately, code first, without exposing tree IDs."""
	return [
		{"fieldname": "account_code", "label": "کد حساب", "fieldtype": "Data", "width": 130},
		{"fieldname": "account_title", "label": "عنوان حساب", "fieldtype": "Data", "width": 300},
		*(
			column
			for column in columns
			if column.get("fieldname") not in ("account", "acc_name", "acc_number")
		),
	]


def _chart_rows(company, source_rows):
	"""Keep ERPNext's amounts and tree, displaying Account master codes and titles."""
	# Memorandum (انتظامی) accounts never carry balances here (the GL refuses them), but
	# they sit in the account tree: the statement does not list them.
	memorandum = set(
		frappe.get_all(
			"Account",
			filters={"company": company, "is_memorandum": 1},
			pluck="name",
			limit_page_length=0,
		)
	)
	output = []
	for source in source_rows or []:
		if not source:
			# Preserve a full-height divider without making it an account or total.
			# Its serial number and background are handled by this report's UI.
			if output and not output[-1].get("statement_separator"):
				output.append({"statement_separator": 1, "account_title": "", "account_code": ""})
			continue
		if source.get("account") in memorandum:
			continue
		row = dict(source)
		if row.get("acc_name") is not None:
			row["account_title"] = row["acc_name"]
			row["account_code"] = str(row.get("acc_number") or "")
			row["statement_account"] = 1
		else:
			_translate_total(row, preserve_account=True)
			row["account_title"] = str(row.get("account_name") or "").strip("'")
			row["account_code"] = ""
			row["statement_total"] = 1
		output.append(row)
	while output and output[-1].get("statement_separator"):
		output.pop()
	return output


def _translate_total(row, *, preserve_account=False):
	labels = {
		"Total (Credit)": "مجموع بدهی‌ها و حقوق مالکانه",
		"Provisional Profit / Loss (Credit)": "سود (زیان) دوره",
		"Unclosed Fiscal Years Profit / Loss (Credit)": "سود (زیان) سنوات قبل بسته‌نشده",
	}
	# ERPNext builds these labels by translating the template and each term
	# independently; translating the finished English phrase does not match it.
	for root_type, balance_type, label in (
		("Asset", "Debit", "مجموع دارایی‌ها"),
		("Liability", "Credit", "مجموع بدهی‌ها"),
		("Equity", "Credit", "مجموع حقوق مالکانه"),
	):
		english = f"Total {root_type} ({balance_type})"
		labels[english] = label
		labels[_("Total {0} ({1})").format(_(root_type), _(balance_type))] = label
	name = str(row.get("account_name") or "").strip("'")
	for source, label in labels.items():
		if name in (source, _(source)):
			row["account_name"] = label
			if not preserve_account and str(row.get("account") or "").startswith("'"):
				row["account"] = None
			break


def _translate_summary(summary):
	labels = {
		"Total Asset": "مجموع دارایی‌ها",
		"Total Liability": "مجموع بدهی‌ها",
		"Total Equity": "مجموع حقوق مالکانه",
		"Provisional Profit / Loss (Credit)": "سود (زیان) دوره",
	}
	for item in summary or []:
		for source, label in labels.items():
			if item.get("label") in (source, _(source)):
				item["label"] = label
				break


def _translate_chart(chart):
	labels = {"Assets": "دارایی‌ها", "Liabilities": "بدهی‌ها", "Equity": "حقوق مالکانه"}
	for dataset in ((chart or {}).get("data") or {}).get("datasets") or []:
		for source, label in labels.items():
			if dataset.get("name") in (source, _(source)):
				dataset["name"] = label
				break


def _use_bar_chart_for_single_period(chart):
	"""A line with one observation has no visible segment in Frappe Charts."""
	if chart and len((chart.get("data") or {}).get("labels") or []) == 1:
		chart["type"] = "bar"
