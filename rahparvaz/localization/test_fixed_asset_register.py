"""Read-only checks for the Fixed Asset Register's Jalali chart."""

import unittest
from io import StringIO
from unittest.mock import patch

import frappe

from rahparvaz.localization.fixed_asset_register import execute, prepare_chart_data


class TestFixedAssetRegister(unittest.TestCase):
	def test_assets_on_opposite_sides_of_jalali_month(self):
		filters = frappe._dict(
			filter_based_on="Date Range",
			date_based_on="Purchase Date",
			from_date="2026-04-20",
			to_date="2026-04-21",
		)
		rows = [
			frappe._dict(purchase_date="2026-04-20", asset_value=10, depreciated_amount=2),
			frappe._dict(purchase_date="2026-04-21", asset_value=20, depreciated_amount=4),
		]
		chart = prepare_chart_data(rows, filters)
		self.assertEqual(chart["data"]["labels"], ["فروردین ۱۴۰۵", "اردیبهشت ۱۴۰۵"])
		self.assertEqual(chart["data"]["datasets"][0]["values"], [10, 20])
		self.assertEqual(chart["data"]["datasets"][1]["values"], [2, 4])
		self.assertEqual(rows[0].purchase_date, "2026-04-20")

	@patch("rahparvaz.localization.fixed_asset_register.upstream.get_data", return_value=[])
	@patch("rahparvaz.localization.fixed_asset_register.upstream.get_columns", return_value=["columns"])
	def test_erpnext_columns_and_grouped_view_remain(self, get_columns, get_data):
		self.assertEqual(execute({"group_by": "Asset Category"}), (["columns"], [], None, {}))
		get_columns.assert_called_once()
		get_data.assert_called_once()


def run_tests():
	stream = StringIO()
	result = unittest.TextTestRunner(stream=stream).run(
		unittest.defaultTestLoader.loadTestsFromTestCase(TestFixedAssetRegister)
	)
	if not result.wasSuccessful():
		raise AssertionError(stream.getvalue())
	return {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)}


def check_live_report():
	report = frappe.get_doc("Report", "Fixed Asset Register")
	assert report.get_module_method("execute").__module__ == "rahparvaz.localization.fixed_asset_register"
	filters = frappe._dict(
		company=frappe.db.get_value("Company", {}, "name"),
		filter_based_on="Date Range",
		date_based_on="Purchase Date",
		from_date="2026-04-20",
		to_date="2026-04-21",
		include_default_book_assets=0,
	)
	columns, _rows, _message, chart = report.execute_script_report(filters)
	assert columns and (not chart or chart["data"]["labels"] == ["فروردین ۱۴۰۵", "اردیبهشت ۱۴۰۵"])
	return {"columns": len(columns), "has_chart": bool(chart)}


if __name__ == "__main__":
	unittest.main()
