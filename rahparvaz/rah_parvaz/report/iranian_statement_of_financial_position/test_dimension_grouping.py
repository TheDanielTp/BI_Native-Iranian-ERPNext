"""The statement of financial position shows the account code first, and can be grouped by an accounting dimension the way
ERPNext's Balance Sheet is, on Jalali periods.

Run with ``bench --site <site> run-tests --module
rahparvaz.rah_parvaz.report.iranian_statement_of_financial_position.test_dimension_grouping``; everything is rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase

from rahparvaz.localization.calendar import from_jalali
from rahparvaz.rah_parvaz.report.iranian_statement_of_financial_position.iranian_statement_of_financial_position import (
	execute,
)
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year

COMPANY = "_Test Rahparvaz Dimensions"
YEAR = "_Test RP Dimensions 1466"


class TestDimensionGrouping(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, "_TRDM")
		make_jalali_year(YEAR, 1466, [COMPANY])
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		cls.equity = ledger_account(COMPANY, root_type="Equity")
		cls.main = frappe.get_cached_value("Company", COMPANY, "cost_center")
		root = frappe.db.get_value("Cost Center", {"company": COMPANY, "is_group": 1}, "name")
		cls.second = (
			frappe.get_doc(
				{
					"doctype": "Cost Center",
					"cost_center_name": "_Test RP Second",
					"parent_cost_center": root,
					"company": COMPANY,
				}
			)
			.insert()
			.name
		)
		for cost_center, amount in ((cls.main, 100), (cls.second, 30)):
			entry = frappe.get_doc(
				{
					"doctype": "Journal Entry",
					"company": COMPANY,
					"posting_date": from_jalali(1466, 3, 1),
					"accounts": [
						{
							"account": cls.cash,
							"debit_in_account_currency": amount,
							"cost_center": cost_center,
						},
						{
							"account": cls.equity,
							"credit_in_account_currency": amount,
							"cost_center": cost_center,
						},
					],
				}
			)
			entry.insert()
			entry.submit()

	def run_statement(self, **extra):
		start, end = frappe.db.get_value("Fiscal Year", YEAR, ["year_start_date", "year_end_date"])
		return execute(
			frappe._dict(
				company=COMPANY,
				basis="Books",
				filter_based_on="Fiscal Year",
				from_fiscal_year=YEAR,
				to_fiscal_year=YEAR,
				period_start_date=str(start),
				period_end_date=str(end),
				periodicity="Yearly",
				accumulated_values=1,
				include_default_book_entries=1,
				**extra,
			)
		)

	def test_the_code_comes_before_the_title(self):
		columns = self.run_statement()[0]
		self.assertEqual([column["fieldname"] for column in columns[:2]], ["account_code", "account_title"])

	def test_grouped_by_cost_center(self):
		columns, rows = self.run_statement(group_by_dimension="Cost Center")[:2]
		cash = next(row for row in rows if row.get("account") == self.cash)
		amounts = {
			cost_center: sum(
				cash.get(column["fieldname"]) or 0
				for column in columns
				if str(column.get("label", "")).startswith(f"{cost_center} - ")
			)
			for cost_center in (self.main, self.second)
		}
		self.assertEqual(amounts, {self.main: 100, self.second: 30})

	def test_a_dimension_without_values_shows_nothing(self):
		self.assertEqual(self.run_statement(group_by_dimension="Project"), ([], []))
