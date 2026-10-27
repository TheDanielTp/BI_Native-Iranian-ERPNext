"""Read-only tests for Jalali demand-forecast periods."""

import unittest
from io import StringIO
from unittest.mock import patch

import frappe

from rahparvaz.localization.calendar import from_jalali
from rahparvaz.localization.forecasting import JalaliForecastingReport, _historical_start


class TestForecasting(unittest.TestCase):
	def test_historical_year_clamps_non_leap_esfand(self):
		self.assertEqual(_historical_start(from_jalali(1403, 12, 30), 1), from_jalali(1402, 12, 29))

	def test_history_uses_jalali_month_buckets(self):
		report = JalaliForecastingReport.__new__(JalaliForecastingReport)
		report.filters = frappe._dict(
			from_date=from_jalali(1405, 2, 2),
			to_date=from_jalali(1405, 2, 3),
			no_of_years=1,
			periodicity="Monthly",
		)
		report.based_on_field = "qty"
		rows = [
			frappe._dict(item_code="I", warehouse="W", posting_date=from_jalali(1405, 1, 31), qty=3),
			frappe._dict(item_code="I", warehouse="W", posting_date=from_jalali(1405, 2, 1), qty=7),
		]
		with patch.object(report, "get_data_for_forecast", return_value=rows):
			report.prepare_periodical_data()
		self.assertEqual(report.period_list[-2].label, "فروردین ۱۴۰۵")
		self.assertEqual(report.period_list[-1].label, "اردیبهشت ۱۴۰۵")
		self.assertEqual(report.period_wise_data[("I", "W")]["j1405_01"], 3)
		self.assertEqual(report.period_wise_data[("I", "W")]["j1405_02"], 7)
		self.assertEqual(report.period_wise_data[("I", "W")]["avg"], 5)
		self.assertEqual(rows[0].posting_date, from_jalali(1405, 1, 31))


def run_tests():
	stream = StringIO()
	result = unittest.TextTestRunner(stream=stream).run(
		unittest.defaultTestLoader.loadTestsFromTestCase(TestForecasting)
	)
	if not result.wasSuccessful():
		raise AssertionError(stream.getvalue())
	return {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)}


def check_installed_report():
	report = frappe.get_doc("Report", "Exponential Smoothing Forecasting")
	assert report.get_module_method("execute").__module__ == "rahparvaz.localization.forecasting"
	return report.name


if __name__ == "__main__":
	unittest.main()
