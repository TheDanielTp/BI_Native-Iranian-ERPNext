"""Read-only checks for Jalali manufacturing summary charts."""

import unittest
from io import StringIO
from unittest.mock import patch

import frappe

from rahparvaz.localization.manufacturing_summaries import (
	execute_job_card,
	execute_work_order,
	job_card_chart,
	work_order_quantity_chart,
)


class TestManufacturingSummaries(unittest.TestCase):
	filters = frappe._dict(from_date="2026-04-20", to_date="2026-04-21", charts_based_on="Quantity")

	def test_work_orders_on_opposite_sides_of_jalali_month(self):
		rows = [
			frappe._dict(planned_start_date="2026-04-20", qty=10, produced_qty=3),
			frappe._dict(planned_start_date="2026-04-21", qty=8, produced_qty=8),
		]
		chart = work_order_quantity_chart(rows, self.filters)
		self.assertEqual(chart["data"]["labels"], ["فروردین ۱۴۰۵", "اردیبهشت ۱۴۰۵"])
		self.assertEqual(chart["data"]["datasets"][0]["values"], [7, 0])
		self.assertEqual(chart["data"]["datasets"][1]["values"], [3, 8])
		self.assertEqual([r.planned_start_date for r in rows], ["2026-04-20", "2026-04-21"])

	def test_job_cards_include_first_day_and_zero_buckets(self):
		rows = [
			frappe._dict(posting_date="2026-04-20", status="Open"),
			frappe._dict(posting_date="2026-04-21", status="Completed"),
		]
		chart = job_card_chart(rows, self.filters)
		self.assertEqual(chart["data"]["labels"], ["فروردین ۱۴۰۵", "اردیبهشت ۱۴۰۵"])
		self.assertEqual(chart["data"]["datasets"][0]["values"], [1, 0])
		self.assertEqual(chart["data"]["datasets"][1]["values"], [0, 1])

	@patch("rahparvaz.localization.manufacturing_summaries.work_order_summary.get_chart_data")
	@patch(
		"rahparvaz.localization.manufacturing_summaries.work_order_summary.get_columns",
		return_value=["columns"],
	)
	@patch(
		"rahparvaz.localization.manufacturing_summaries.work_order_summary.get_data", return_value=["data"]
	)
	def test_status_chart_still_uses_upstream(self, get_data, get_columns, get_chart):
		get_chart.return_value = {"type": "donut"}
		result = execute_work_order({"charts_based_on": "Status"})
		self.assertEqual(result, (["columns"], ["data"], None, {"type": "donut"}))
		get_data.assert_called_once()
		get_columns.assert_called_once()
		get_chart.assert_called_once()

	@patch(
		"rahparvaz.localization.manufacturing_summaries.job_card_summary.get_columns",
		return_value=["columns"],
	)
	@patch("rahparvaz.localization.manufacturing_summaries.job_card_summary.get_data", return_value=[])
	def test_job_card_keeps_upstream_columns(self, get_data, get_columns):
		columns, data, _, chart = execute_job_card(self.filters)
		self.assertEqual((columns, data), (["columns"], []))
		self.assertEqual(chart["data"]["datasets"][0]["values"], [0, 0])
		get_data.assert_called_once()
		get_columns.assert_called_once()


def run_tests():
	stream = StringIO()
	result = unittest.TextTestRunner(stream=stream).run(
		unittest.defaultTestLoader.loadTestsFromTestCase(TestManufacturingSummaries)
	)
	if not result.wasSuccessful():
		raise AssertionError(stream.getvalue())
	return {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)}


def check_live_reports():
	"""Execute installed Report documents without creating transactions."""
	company = frappe.db.get_value("Company", {}, "name")
	checked = {}
	for name in ("Work Order Summary", "Job Card Summary"):
		report = frappe.get_doc("Report", name)
		assert (
			report.get_module_method("execute").__module__ == "rahparvaz.localization.manufacturing_summaries"
		)
		filters = frappe._dict(
			company=company,
			from_date="2026-04-20",
			to_date="2026-04-21",
			charts_based_on="Quantity",
			based_on="Creation Date",
			age=0,
		)
		columns, _rows, _message, chart = report.execute_script_report(filters)
		assert columns and chart["data"]["labels"] == ["فروردین ۱۴۰۵", "اردیبهشت ۱۴۰۵"]
		checked[name] = chart["data"]["labels"]
	return checked


if __name__ == "__main__":
	unittest.main()
