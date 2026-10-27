"""Read-only Stock Analytics period and balance tests."""

import unittest
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import frappe

from rahparvaz.localization.calendar import from_jalali
from rahparvaz.localization.production_analytics import execute as execute_production
from rahparvaz.localization.stock_analytics import _period_label, _period_ranges, _periodic_data
from rahparvaz.localization.stock_analytics import execute as execute_stock


class TestStockAnalytics(unittest.TestCase):
	def filters(self, frequency="Monthly"):
		return frappe._dict(
			from_date=from_jalali(1405, 1, 1),
			to_date=from_jalali(1405, 2, 31),
			range=frequency,
			company="Test Company",
			value_quantity="Quantity",
		)

	def test_month_boundary_changes_balance_bucket(self):
		filters = self.filters()
		ranges = _period_ranges(filters)
		self.assertEqual(ranges[0][1], from_jalali(1405, 2, 1) - timedelta(days=1))
		entries = [
			frappe._dict(
				item_code="Test Item",
				warehouse="Test Warehouse",
				posting_date=day,
				voucher_type="Delivery Note",
				batch_no=None,
				actual_qty=quantity,
				stock_value_difference=quantity,
			)
			for day, quantity in (
				(from_jalali(1405, 1, 31), 1),
				(from_jalali(1405, 2, 1), 2),
			)
		]
		balances = _periodic_data(entries, filters, ranges)["Test Item"]
		self.assertEqual(balances["فروردین ۱۴۰۵"]["Test Warehouse"], 1)
		self.assertEqual(balances["اردیبهشت ۱۴۰۵"]["Test Warehouse"], 3)

	def test_opening_stock_carries_into_leading_periods(self):
		"""Stock moved before the first period is its opening balance, not zero (ERPNext 16.52)."""
		filters = self.filters()
		entries = [
			frappe._dict(
				item_code="Test Item",
				warehouse="Test Warehouse",
				posting_date=day,
				voucher_type="Purchase Receipt",
				batch_no=None,
				actual_qty=quantity,
				stock_value_difference=quantity,
			)
			for day, quantity in ((from_jalali(1404, 12, 10), 5), (from_jalali(1405, 2, 10), 2))
		]
		item = frappe._dict(
			name="Test Item", item_name="Test Item", item_group="", stock_uom="Nos", brand=None
		)
		stock = "rahparvaz.localization.stock_analytics.upstream"
		with (
			patch(f"{stock}.is_reposting_item_valuation_in_progress"),
			patch(f"{stock}.get_items", return_value=["Test Item"]),
			patch(f"{stock}.get_stock_ledger_entries", return_value=entries),
			patch(f"{stock}.get_item_details", return_value={"Test Item": item}),
		):
			columns, rows, *_ = execute_stock(filters)
		periods = [column["fieldname"] for column in columns if column.get("fieldtype") == "Float"]
		self.assertEqual([rows[0][period] for period in periods[:2]], [5, 7])

	def test_quarter_and_week_labels(self):
		quarter = self.filters("Quarterly")
		self.assertEqual(_period_label(from_jalali(1405, 3, 31), quarter), "سه‌ماهه تقویمی ۱ سال ۱۴۰۵")
		week = self.filters("Weekly")
		self.assertEqual(_period_ranges(week)[0][1].weekday(), 4)
		self.assertTrue(_period_label(from_jalali(1405, 1, 1), week).startswith("هفته ۱۴۰۵/"))

	def test_production_statuses_cross_jalali_month_boundary(self):
		filters = self.filters()
		entries = [
			frappe._dict(
				status="Not Started",
				creation=from_jalali(1405, 1, 31),
				actual_end_date=None,
				planned_end_date=None,
			),
			frappe._dict(
				status="Completed",
				creation=from_jalali(1405, 1, 31),
				actual_end_date=from_jalali(1405, 2, 1),
				planned_end_date=None,
			),
		]
		with patch(
			"rahparvaz.localization.production_analytics.upstream.get_work_orders",
			return_value=entries,
		):
			columns, rows, _message, chart = execute_production(filters)
		self.assertEqual(chart["data"]["labels"][:2], ["فروردین ۱۴۰۵", "اردیبهشت ۱۴۰۵"])
		by_status = {row["status"]: row for row in rows}
		self.assertEqual(by_status[frappe._("Not Started")][columns[1]["fieldname"]], 1)
		self.assertEqual(by_status[frappe._("Completed")][columns[2]["fieldname"]], 1)


def run_tests():
	stream = StringIO()
	result = unittest.TextTestRunner(stream=stream).run(
		unittest.defaultTestLoader.loadTestsFromTestCase(TestStockAnalytics)
	)
	if not result.wasSuccessful():
		raise AssertionError(stream.getvalue())
	return {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)}


def check_live_report():
	company = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0}, "company"
	)
	filters = frappe._dict(
		company=company,
		from_date=from_jalali(1405, 1, 1),
		to_date=from_jalali(1405, 7, 7),
		value_quantity="Value",
		range="Monthly",
	)
	report = frappe.get_doc("Report", "Stock Analytics")
	assert report.get_module_method("execute").__module__ == "rahparvaz.localization.stock_analytics"
	columns, _rows, _message, chart = report.execute_script_report(filters)
	labels = [column["label"] for column in columns if column.get("fieldtype") == "Float"]
	assert labels[0] == "فروردین ۱۴۰۵" and labels[-1] == "مهر ۱۴۰۵", labels
	assert chart["data"]["labels"] == labels
	return {"company": company, "periods": labels}


def check_production_report():
	company = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0}, "company"
	)
	filters = frappe._dict(
		company=company,
		from_date=from_jalali(1405, 1, 1),
		to_date=from_jalali(1405, 7, 7),
		range="Monthly",
	)
	report = frappe.get_doc("Report", "Production Analytics")
	assert report.get_module_method("execute").__module__ == "rahparvaz.localization.production_analytics"
	columns, _rows, _message, chart = report.execute_script_report(filters)
	labels = [column["label"] for column in columns if column.get("fieldtype") == "Float"]
	assert labels[0] == "فروردین ۱۴۰۵" and labels[-1] == "مهر ۱۴۰۵", labels
	assert chart["data"]["labels"] == labels
	return {"company": company, "periods": labels}
