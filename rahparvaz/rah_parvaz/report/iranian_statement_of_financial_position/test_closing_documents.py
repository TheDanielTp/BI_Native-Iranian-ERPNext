"""The financial position with closing (اختتامیه) documents left out, on synthetic books.

A closing document takes effect only once the next year is opened. So with closing documents
left out, the statement shows the year-end balances before closing, keeps them through a gap
before a late opening document, and follows the ledger once the next year is opened, without
counting the earlier year twice.

Run with ``bench --site <site> run-tests --module`` and this module's dotted path.
Everything is created inside the test and rolled back.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt

from rahparvaz.accounting.document_kinds import CLOSING_ENTRY, OPENING_ENTRY, ensure_voucher_types
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.localization.standard_reports import (
	JalaliFinancialQueryBuilder,
	_periods,
	execute_balance_sheet,
)

COMPANY = "_Test Rahparvaz Closing Documents"
ABBR = "_TRCD"
# Two whole Jalali years far from any real data: 1469 and 1470.
FIRST_YEAR, SECOND_YEAR = "_Test RP 1469", "_Test RP 1470"

# Cash at the end of each Jalali quarter of 1469 and 1470 (the postings are in setUpClass).
WITH_CLOSING_LEFT_OUT = [1000, 1000, 1000, 1000, 1500, 1500, 1500, 1500]
WHOLE_LEDGER = [1000, 1000, 1000, 0, 500, 1500, 1500, 1500]


class TestClosingDocumentsLeftOut(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		cls.company = _company()
		_fiscal_year(FIRST_YEAR, from_jalali(1469, 1, 1), add_days(from_jalali(1470, 1, 1), -1))
		_fiscal_year(SECOND_YEAR, from_jalali(1470, 1, 1), add_days(from_jalali(1471, 1, 1), -1))
		cls.cash = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Cash", "is_group": 0})
		cls.equity = frappe.db.get_value(
			"Account", {"company": COMPANY, "root_type": "Equity", "is_group": 0}, order_by="lft"
		)
		# 1469: 1000 paid in, then the year is closed on its last day.
		_journal(from_jalali(1469, 1, 15), cls.cash, cls.equity, 1000)
		_journal(add_days(from_jalali(1470, 1, 1), -1), cls.equity, cls.cash, 1000, CLOSING_ENTRY)
		# 1470: 500 more in the first quarter; the opening document only comes in Tir (quarter 2).
		_journal(from_jalali(1470, 2, 10), cls.cash, cls.equity, 500)
		_journal(from_jalali(1470, 4, 10), cls.cash, cls.equity, 1000, OPENING_ENTRY)

	def filters(self, **extra):
		return frappe._dict(
			company=COMPANY,
			filter_based_on="Fiscal Year",
			from_fiscal_year=FIRST_YEAR,
			to_fiscal_year=SECOND_YEAR,
			periodicity="Quarterly",
			accumulated_values=1,
			include_default_book_entries=1,
			**extra,
		)

	def statement_values(self, filters, account):
		columns, data = execute_balance_sheet(filters)[:2]
		keys = [column["fieldname"] for column in columns if column.get("fieldtype") == "Currency"]
		row = next(row for row in data if row and row.get("account") == account)
		return [flt(row.get(key)) for key in keys]

	def test_closing_left_out_counts_from_the_next_opening(self):
		filters = self.filters(exclude_closing_documents=1)
		self.assertEqual(self.statement_values(filters, self.cash), WITH_CLOSING_LEFT_OUT)
		self.assertEqual(self.statement_values(filters, self.equity), WITH_CLOSING_LEFT_OUT)

	def test_whole_ledger_without_the_option(self):
		self.assertEqual(self.statement_values(self.filters(), self.cash), WHOLE_LEDGER)

	def test_opening_left_out_too_leaves_out_both(self):
		# Movements only: 1000 in 1469 and 500 in 1470, no closing and no opening document.
		filters = self.filters(exclude_closing_documents=1, exclude_opening_documents=1)
		self.assertEqual(
			self.statement_values(filters, self.cash), [1000, 1000, 1000, 1000, 1500, 1500, 1500, 1500]
		)

	def test_template_queries_follow_the_same_rule(self):
		filters = self.filters(exclude_closing_documents=1)
		periods = _periods(filters)
		builder = JalaliFinancialQueryBuilder(filters, periods)
		account = frappe._dict(name=self.cash, account_name="Cash", account_number="")
		balances = builder.fetch_account_balances([account])[self.cash]
		closing = [flt(balances.get_period(period["key"]).closing) for period in periods]
		self.assertEqual(closing, WITH_CLOSING_LEFT_OUT)


def _company():
	if not frappe.db.exists("Company", COMPANY):
		# Adding the company to the shared "Cash" Mode of Payment saves that record, which
		# fails on a site whose Mode of Payment still names a deleted company; the test does
		# not need it.
		with patch("erpnext.setup.doctype.company.company.Company.set_mode_of_payment_account"):
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": COMPANY,
					"abbr": ABBR,
					"default_currency": "IRR",
					"country": "Iran",
					"chart_of_accounts": "Standard",
				}
			).insert()
	return COMPANY


def _fiscal_year(name, start, end):
	frappe.get_doc(
		{
			"doctype": "Fiscal Year",
			"year": name,
			"year_start_date": start,
			"year_end_date": end,
			# ERPNext only takes a year ending one Gregorian year after it starts unless it is
			# marked short; a Jalali year (1469 has 366 days) can be a day longer or shorter.
			"is_short_year": 1,
			"companies": [{"company": COMPANY}],
		}
	).insert()


def _journal(posting_date, debit_account, credit_account, amount, voucher_type="Journal Entry"):
	cost_center = frappe.get_cached_value("Company", COMPANY, "cost_center")
	entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": COMPANY,
			"posting_date": posting_date,
			"voucher_type": voucher_type,
			"is_opening": "Yes" if voucher_type == OPENING_ENTRY else "No",
			"accounts": [
				{"account": debit_account, "debit_in_account_currency": amount, "cost_center": cost_center},
				{"account": credit_account, "credit_in_account_currency": amount, "cost_center": cost_center},
			],
		}
	)
	entry.insert()
	entry.submit()
	return entry
