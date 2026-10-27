"""Read-only tests for localized downloads; stored report data stays ISO."""

import csv
import json
import unittest
from datetime import date, datetime
from io import BytesIO, StringIO
from unittest.mock import patch

import frappe
from frappe.desk import query_report
from openpyxl import load_workbook

from rahparvaz.localization.export_dates import (
	date_for_display,
	datetime_for_display,
	localize_filter_value,
	localize_typed_rows,
)
from rahparvaz.localization.list_export import (
	_export_query as export_list,
)
from rahparvaz.localization.list_export import (
	export_query as export_report_view,
)
from rahparvaz.localization.print_dates import _jalali_formatting
from rahparvaz.localization.report_export import _export_query


class TestExportDates(unittest.TestCase):
	def test_typed_rows_only(self):
		rows = [{"date": date(2026, 3, 21), "time": datetime(2026, 3, 21, 9), "code": "2026-03-21"}]
		localize_typed_rows(
			[
				{"fieldname": "date", "fieldtype": "Date"},
				{"fieldname": "time", "fieldtype": "Datetime"},
				{"fieldname": "code", "fieldtype": "Data"},
			],
			rows,
		)
		self.assertEqual(
			rows[0],
			{
				"date": "۱۴۰۵/۰۱/۰۱",
				"time": "۱۴۰۵/۰۱/۰۱ ۰۹:۰۰:۰۰",
				"code": "2026-03-21",
			},
		)

	def test_filter_values_and_empty_values(self):
		self.assertEqual(localize_filter_value(["2026-03-21", "2026-04-20"]), ["۱۴۰۵/۰۱/۰۱", "۱۴۰۵/۰۱/۳۱"])
		self.assertEqual(localize_filter_value("ACC-JV-2026-03-21"), "ACC-JV-2026-03-21")
		self.assertEqual(date_for_display(None), None)
		self.assertEqual(datetime_for_display(None), None)

	def test_print_child_date_is_temporary(self):
		doc = frappe.new_doc("Journal Entry")
		child = doc.append("accounts", {"reference_due_date": date(2026, 3, 21)})
		original = child.get_formatted("reference_due_date")
		with _jalali_formatting(doc):
			self.assertEqual(child.get_formatted("reference_due_date"), "۱۴۰۵/۰۱/۰۱")
		self.assertEqual(child.get_formatted("reference_due_date"), original)
		self.assertEqual(child.reference_due_date, date(2026, 3, 21))

	def test_report_view_export_takes_the_new_client_params(self):
		"""Frappe 16.53's report view sends with_link_titles and visible_names with every export."""
		names = frappe.get_all("Account", pluck="name", order_by="name asc", limit=3)
		self.assertEqual(len(names), 3, "three accounts are needed")
		shown = [names[1], names[2], names[0]]  # the user's on-screen order, not the database's
		form_dict, response = frappe.local.form_dict, frappe.local.response
		frappe.local.form_dict = frappe._dict(
			doctype="Account",
			title="Account",
			file_format_type="CSV",
			fields=json.dumps(["`tabAccount`.`name`", "`tabAccount`.`account_name`"]),
			filters=json.dumps([]),
			order_by="`tabAccount`.`name` desc",
			start=0,
			page_length=1,
			with_link_titles=1,
			visible_names=json.dumps(shown),
		)
		frappe.local.response = frappe._dict()
		try:
			export_report_view()
			content = frappe.local.response.filecontent
		finally:
			frappe.local.form_dict, frappe.local.response = form_dict, response
		rows = list(csv.reader(StringIO(content.decode("utf-8-sig"))))[1:]
		self.assertEqual([row[1] for row in rows], shown)

	def test_query_report_export_follows_display_order(self):
		"""visible_idx is the on-screen order (a sorted column); the file keeps it, total row last."""
		columns = [
			{"fieldname": "account", "label": "Account", "fieldtype": "Data"},
			{"fieldname": "amount", "label": "Amount", "fieldtype": "Float"},
		]
		result = [{"account": name, "amount": amount} for name, amount in (("a", 1), ("b", 2), ("c", 3))]
		result.append({"account": "Total", "amount": 6})
		params = frappe._dict(
			report_name="Zz Ordered Report",
			file_format_type="CSV",
			filters={},
			custom_columns=[],
			visible_idx=json.dumps([2, 0, 1]),
			include_indentation=0,
			include_filters=0,
			include_hidden_columns=0,
		)
		ran = {"columns": columns, "result": result, "add_total_row": 1}
		with patch.object(query_report, "run", return_value=ran):
			_name, _extension, content = _export_query(params, {}, populate_response=False)
		rows = list(csv.reader(StringIO(content.decode("utf-8-sig"))))[1:]
		self.assertEqual([row[0] for row in rows][:3], ["c", "a", "b"])
		self.assertEqual(len(rows), 4)


def run_tests():
	stream = StringIO()
	result = unittest.TextTestRunner(stream=stream).run(
		unittest.defaultTestLoader.loadTestsFromTestCase(TestExportDates)
	)
	if not result.wasSuccessful():
		raise AssertionError(stream.getvalue())
	return {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)}


def check_query_report_exports():
	entry = frappe.db.get_value(
		"GL Entry",
		{"posting_date": [">=", "2026-03-21"], "is_cancelled": 0},
		["company", "posting_date"],
		as_dict=True,
	)
	if not entry:
		raise AssertionError("A company with accounting data is required")
	filters = {"company": entry.company, "from_date": "2026-03-21", "to_date": "2026-09-29"}
	base_params = dict(
		report_name="Iranian Accounting Ledger",
		filters=filters,
		applied_filters={"From Date": "2026-03-21"},
		custom_columns=[],
		include_indentation=0,
		include_filters=1,
		visible_idx=[],
		ignore_visible_idx=1,
		include_hidden_columns=0,
	)
	for file_format in ("CSV", "Excel"):
		params = frappe._dict(base_params | {"file_format_type": file_format})
		_name, _extension, content = _export_query(params, {}, populate_response=False)
		if file_format == "CSV":
			output = content.decode("utf-8-sig")
			assert "۱۴۰۵/۰۱/۰۱" in output
			assert "2026-03-21" not in output
			csv_rows = list(csv.reader(StringIO(output)))
			assert any(
				cell.lstrip("-").replace(".", "", 1).isdigit() and cell.isascii()
				for row in csv_rows[1:]
				for cell in row
			), "CSV should retain machine-readable ASCII numeric values"
		else:
			workbook = load_workbook(BytesIO(content), read_only=True)
			cells = [cell for row in workbook.active.values for cell in row]
			assert "۱۴۰۵/۰۱/۰۱" in cells
			assert "2026-03-21" not in cells
			assert any(type(cell) in (int, float) for cell in cells), (
				"XLSX amount cells must remain numeric, not Persian-digit text"
			)
	return {"formats": ["CSV", "Excel"], "report": "Iranian Accounting Ledger"}


def check_list_exports():
	entry = frappe.db.get_value(
		"Journal Entry",
		{"posting_date": [">=", "2026-03-21"], "docstatus": 1},
		["company", "posting_date"],
		as_dict=True,
	)
	if not entry:
		raise AssertionError("A posted Journal Entry is required")
	for file_format in ("CSV", "Excel"):
		params = frappe._dict(
			doctype="Journal Entry",
			fields=["`tabJournal Entry`.`name`", "`tabJournal Entry`.`posting_date`"],
			filters={"company": entry.company, "docstatus": 1},
			limit_page_length=1,
			as_list=True,
			file_format_type=file_format,
			report_name="Journal Entry",
		)
		_name, _extension, content = export_list(params, {}, populate_response=False)
		if file_format == "CSV":
			output = content.decode("utf-8-sig")
			date_cells = [row[2] for row in list(csv.reader(StringIO(output)))[1:]]
			assert date_cells and all(cell.startswith("۱۴۰۵/") for cell in date_cells), date_cells
		else:
			workbook = load_workbook(BytesIO(content), read_only=True)
			cells = [cell for row in workbook.active.values for cell in row]
			assert any(isinstance(cell, str) and cell.startswith("۱۴۰۵/") for cell in cells)
	return {"formats": ["CSV", "Excel"], "doctype": "Journal Entry"}


def check_document_print():
	name = frappe.db.get_value(
		"Journal Entry", {"posting_date": [">=", "2026-03-21"], "docstatus": 1}, "name"
	)
	if not name:
		raise AssertionError("A posted Journal Entry is required")
	doc = frappe.get_doc("Journal Entry", name)
	original = doc.posting_date
	html = frappe.get_print("Journal Entry", name, print_format="Standard")
	assert date_for_display(original) in html
	assert doc.posting_date == original
	assert frappe.db.get_value("Journal Entry", name, "posting_date") == original
	return {"doctype": "Journal Entry", "date": date_for_display(original)}


def check_jalali_hooks():
	overrides = frappe.get_hooks("override_whitelisted_methods")
	for original, replacement in (
		("frappe.desk.query_report.export_query", "rahparvaz.localization.report_export.export_query"),
		("frappe.desk.reportview.export_query", "rahparvaz.localization.list_export.export_query"),
		(
			"erpnext.accounts.dashboard_chart_source.account_balance_timeline.account_balance_timeline.get",
			"rahparvaz.localization.account_balance_timeline.get",
		),
	):
		assert replacement in overrides.get(original, []), (original, overrides.get(original))
	assert "rahparvaz.localization.print_dates.pdf_body_html" in frappe.get_hooks("pdf_body_html")
	assert frappe.render_template('{{ date_for_display("2026-03-21") }}') == "۱۴۰۵/۰۱/۰۱"
	return {"query_export": True, "list_export": True, "document_print": True, "template_helper": True}
