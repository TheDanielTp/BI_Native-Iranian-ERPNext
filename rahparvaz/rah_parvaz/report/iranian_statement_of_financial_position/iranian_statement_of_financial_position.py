"""Iranian presentation of ERPNext's Balance Sheet using the company's account tree."""

import frappe
from frappe import _

from erpnext.accounts.doctype.financial_report_template.financial_report_engine import (
	get_xlsx_styles,  # noqa: F401 - Frappe report export hook
)

from rahparvaz.localization.standard_reports import execute_balance_sheet


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)
	_assert_memorandum_separate(filters.company)

	# This is the stock Balance Sheet result, including its filters, Jalali periods,
	# chart, report summary, growth view and period-closing logic.
	result = list(execute_balance_sheet(filters))
	if len(result) < 6:
		frappe.throw(_("Unexpected Balance Sheet report result."))
	columns, data, message, chart, summary, primitive_summary = result[:6]
	_translate_summary(summary)
	_translate_chart(chart)
	_use_bar_chart_for_single_period(chart)

	if not filters.get("report_template"):
		data = _chart_rows(filters.company, data)
		columns = _chart_columns(columns)
	else:
		for row in data or []:
			if row:
				_translate_total(row)

	result[:6] = [columns, data, message, chart, summary, primitive_summary]
	return tuple(result)


def _chart_columns(columns):
	"""Show real account codes and titles separately, without exposing tree IDs."""
	return [
		{"fieldname": "account_title", "label": "عنوان حساب", "fieldtype": "Data", "width": 300},
		{"fieldname": "account_code", "label": "کد حساب", "fieldtype": "Data", "width": 130},
		*(column for column in columns if column.get("fieldname") not in
			("account", "acc_name", "acc_number")),
	]


def _chart_rows(company, source_rows):
	"""Keep ERPNext's amounts and tree, displaying Account master codes and titles."""
	former_memorandum = set(frappe.get_all(
		"Memorandum Account", filters={"company": company, "source_account": ["is", "set"]},
		pluck="source_account", limit_page_length=0,
	)) if frappe.db.exists("DocType", "Memorandum Account") else set()
	output = []
	for source in source_rows or []:
		if not source:
			# Preserve a full-height divider without making it an account or total.
			# Its serial number and background are handled by this report's UI.
			if output and not output[-1].get("statement_separator"):
				output.append({"statement_separator": 1, "account_title": "", "account_code": ""})
			continue
		if source.get("account") in former_memorandum:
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


def _assert_memorandum_separate(company):
	if not frappe.db.exists("DocType", "Memorandum Account"):
		return
	if frappe.db.sql("""select 1 from `tabGL Entry` gl
		inner join `tabMemorandum Account` memo on memo.source_account = gl.account
		where memo.company = %s and gl.company = %s and gl.is_cancelled = 0 limit 1""",
		(company, company)):
		frappe.throw(_("Active memorandum entries remain in the financial general ledger; reconcile them before generating this statement."))
