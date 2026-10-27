"""Read-only Account Balance Timeline period checks."""

import json
import unittest
from datetime import timedelta
from io import StringIO

import frappe

from rahparvaz.localization.account_balance_timeline import _dates, get
from rahparvaz.localization.calendar import from_jalali


class TestAccountBalanceTimeline(unittest.TestCase):
	def test_month_and_quarter_dates(self):
		start, end = from_jalali(1405, 1, 10), from_jalali(1405, 7, 7)
		months = _dates(start, end, "Monthly")
		self.assertEqual(months[0], from_jalali(1405, 2, 1) - timedelta(days=1))
		self.assertEqual(months[-1], end)
		quarters = _dates(start, end, "Quarterly")
		self.assertEqual(quarters[0], from_jalali(1405, 4, 1) - timedelta(days=1))

	def test_weeks_end_friday(self):
		weeks = _dates(from_jalali(1405, 1, 1), from_jalali(1405, 1, 20), "Weekly")
		self.assertEqual(weeks[0].weekday(), 4)

	def test_account_permission_is_checked(self):
		"""Like ERPNext's source, the timeline authorises the account itself (ERPNext 16.52)."""
		account = frappe.db.get_value("Account", {"is_group": 0}, "name")
		chart = json.dumps(
			{
				"timespan": "Last Month",
				"time_interval": "Daily",
				"filters_json": json.dumps({"account": account}),
			}
		)
		user = frappe.session.user
		frappe.set_user("Guest")
		try:
			with self.assertRaises(frappe.PermissionError):
				get(chart=chart, no_cache=1)
		finally:
			frappe.set_user(user)

	def test_missing_account_names_the_company(self):
		company = frappe.db.get_value("Company", {}, "name")
		chart = json.dumps(
			{
				"timespan": "Last Month",
				"time_interval": "Daily",
				"filters_json": json.dumps({"company": company}),
			}
		)
		with self.assertRaises(frappe.ValidationError) as raised:
			get(chart=chart, no_cache=1)
		self.assertIn(company, str(raised.exception))


def run_tests():
	stream = StringIO()
	result = unittest.TextTestRunner(stream=stream).run(
		unittest.defaultTestLoader.loadTestsFromTestCase(TestAccountBalanceTimeline)
	)
	if not result.wasSuccessful():
		raise AssertionError(stream.getvalue())
	return {"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)}


def check_live_chart():
	entry = frappe.db.get_value(
		"GL Entry",
		{"posting_date": [">=", "2026-03-21"], "is_cancelled": 0},
		["company", "account"],
		as_dict=True,
	)
	chart = {
		"timespan": "Select Date Range",
		"from_date": str(from_jalali(1405, 1, 1)),
		"to_date": str(from_jalali(1405, 7, 7)),
		"time_interval": "Monthly",
		"filters_json": json.dumps({"company": entry.company, "account": entry.account}),
	}
	result = get(chart=json.dumps(chart), no_cache=1)
	assert result["labels"][0] == "۱۴۰۵/۰۱/۳۱", result["labels"]
	assert result["labels"][-1] == "۱۴۰۵/۰۷/۰۷", result["labels"]
	assert len(result["labels"]) == len(result["datasets"][0]["values"])
	return {"account": entry.account, "labels": result["labels"]}
