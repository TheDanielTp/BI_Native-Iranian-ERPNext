"""Read-only calendar checks for ERPNext Issue Analytics."""

import unittest
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import frappe

from rahparvaz.localization.calendar import format_jalali, from_jalali
from rahparvaz.localization.issue_analytics import JalaliIssueAnalytics


class TestIssueAnalytics(unittest.TestCase):
	def report(self, frequency):
		return JalaliIssueAnalytics(
			{
				"company": "Test Company",
				"from_date": from_jalali(1405, 1, 31),
				"to_date": from_jalali(1405, 2, 2),
				"range": frequency,
			}
		)

	def test_month_boundary_and_labels(self):
		report = self.report("Monthly")
		self.assertEqual(
			report.periodic_daterange,
			[
				from_jalali(1405, 2, 1) - timedelta(days=1),
				from_jalali(1405, 2, 2),
			],
		)
		self.assertEqual(report.get_period(from_jalali(1405, 1, 31)), "فروردین ۱۴۰۵")
		self.assertEqual(report.get_period(from_jalali(1405, 2, 1)), "اردیبهشت ۱۴۰۵")

	def test_week_starts_saturday(self):
		report = self.report("Weekly")
		day = from_jalali(1405, 1, 31)
		start = day - timedelta(days=(day.weekday() - 5) % 7)
		self.assertIn(
			format_jalali(start), report.get_period(day).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
		)
		self.assertEqual(report.periodic_daterange[0], from_jalali(1405, 2, 2))

	def test_year_uses_company_fiscal_year(self):
		start = from_jalali(1405, 1, 31)
		end = from_jalali(1405, 2, 2)
		with patch(
			"rahparvaz.localization.issue_analytics.get_fiscal_year",
			return_value=("1404-1405", from_jalali(1404, 8, 1), from_jalali(1405, 8, 1) - timedelta(days=1)),
		) as fiscal_year:
			report = self.report("Yearly")
			self.assertEqual(report.periodic_daterange, [end])
			self.assertEqual(report.get_period(start), "۱۴۰۴-۱۴۰۵")
			self.assertEqual(fiscal_year.call_args.kwargs["company"], "Test Company")


def run_tests():
	stream = StringIO()
	result = unittest.TextTestRunner(stream=stream).run(
		unittest.defaultTestLoader.loadTestsFromTestCase(TestIssueAnalytics)
	)
	if not result.wasSuccessful():
		raise AssertionError(stream.getvalue())
	return {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)}


def check_live_report():
	report = frappe.get_doc("Report", "Issue Analytics")
	assert report.get_module_method("execute").__module__ == "rahparvaz.localization.issue_analytics"
	filters = frappe._dict(
		company=frappe.db.get_value("Company", {}, "name"),
		based_on="Customer",
		from_date="2026-04-20",
		to_date="2026-04-21",
		range="Monthly",
	)
	columns, _rows, _message, chart = report.execute_script_report(filters)
	labels = [column["label"] for column in columns if column.get("fieldtype") == "Int"]
	assert labels[:2] == ["فروردین ۱۴۰۵", "اردیبهشت ۱۴۰۵"], labels
	assert chart["data"]["labels"] == labels[:2]
	return labels[:2]


if __name__ == "__main__":
	unittest.main()
