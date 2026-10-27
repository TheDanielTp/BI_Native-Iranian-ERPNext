"""Read-only boundary checks for sales and purchase analytics."""

import unittest
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import frappe

from rahparvaz.localization.calendar import from_jalali
from rahparvaz.localization.transaction_analytics import JalaliAnalytics


class TestTransactionAnalytics(unittest.TestCase):
	def report(self, frequency):
		return JalaliAnalytics(
			{
				"range": frequency,
				"from_date": from_jalali(1405, 1, 10),
				"to_date": from_jalali(1405, 7, 7),
				"doc_type": "Sales Invoice",
				"company": "Test Company",
			}
		)

	def test_months_use_jalali_month_ends(self):
		report = self.report("Monthly")
		self.assertEqual(report.periodic_daterange[0], from_jalali(1405, 2, 1) - timedelta(days=1))
		self.assertEqual(report.get_period(from_jalali(1405, 1, 10)), "فروردین ۱۴۰۵")
		self.assertEqual(report.get_period(from_jalali(1405, 7, 7)), "مهر ۱۴۰۵")

	def test_quarters_use_jalali_seasons(self):
		report = self.report("Quarterly")
		self.assertEqual(report.periodic_daterange[0], from_jalali(1405, 4, 1) - timedelta(days=1))
		self.assertEqual(report.get_period(from_jalali(1405, 3, 31)), "سه‌ماهه تقویمی ۱ سال ۱۴۰۵")
		self.assertEqual(report.get_period(from_jalali(1405, 4, 1)), "سه‌ماهه تقویمی ۲ سال ۱۴۰۵")

	def test_weeks_start_saturday(self):
		report = self.report("Weekly")
		self.assertEqual(report.periodic_daterange[0].weekday(), 4)  # Friday
		self.assertTrue(report.get_period(from_jalali(1405, 1, 10)).startswith("هفته ۱۴۰۵/"))

	def test_years_follow_company_fiscal_boundaries(self):
		def financial_year(day, company=None):
			for year in (1404, 1405):
				start = from_jalali(year, 8, 1)
				end = from_jalali(year + 1, 8, 1) - timedelta(days=1)
				if start <= day <= end:
					return f"{year}-{year + 1}", start, end
			raise AssertionError(day)

		with patch(
			"rahparvaz.localization.transaction_analytics.get_fiscal_year", side_effect=financial_year
		):
			report = JalaliAnalytics(
				{
					"range": "Yearly",
					"from_date": from_jalali(1404, 8, 15),
					"to_date": from_jalali(1405, 10, 1),
					"doc_type": "Sales Invoice",
					"company": "Test Company",
				}
			)
		self.assertEqual(
			report.periodic_daterange,
			[
				from_jalali(1405, 8, 1) - timedelta(days=1),
				from_jalali(1405, 10, 1),
			],
		)


def run_tests():
	stream = StringIO()
	result = unittest.TextTestRunner(stream=stream).run(
		unittest.defaultTestLoader.loadTestsFromTestCase(TestTransactionAnalytics)
	)
	if not result.wasSuccessful():
		raise AssertionError(stream.getvalue())
	return {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)}


def check_live_reports():
	company = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0}, "company"
	)
	if not company:
		raise AssertionError("A company with accounting data is required")
	checked = {}
	for name, doctype, tree_type in (
		("Sales Analytics", "Sales Invoice", "Customer"),
		("Purchase Analytics", "Purchase Invoice", "Supplier"),
	):
		report = frappe.get_doc("Report", name)
		assert (
			report.get_module_method("execute").__module__ == "rahparvaz.localization.transaction_analytics"
		)
		checked[name] = {}
		for frequency, expected in (
			("Monthly", "فروردین ۱۴۰۵"),
			("Quarterly", "سه‌ماهه تقویمی ۱ سال ۱۴۰۵"),
			("Weekly", "هفته ۱۴۰۵/"),
		):
			filters = frappe._dict(
				company=company,
				doc_type=doctype,
				tree_type=tree_type,
				value_quantity="Value",
				from_date=from_jalali(1405, 1, 1),
				to_date=from_jalali(1405, 7, 7),
				range=frequency,
				curves="total",
			)
			columns, _rows, _message, chart, *_rest = report.execute_script_report(filters)
			labels = [column["label"] for column in columns if column.get("label", "").startswith(expected)]
			assert labels, (name, frequency, columns)
			checked[name][frequency] = chart["data"]["labels"] if chart else []
	return checked
