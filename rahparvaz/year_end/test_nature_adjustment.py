"""The year-end nature adjustment (HK-A3): contrary balances move to their account's adjustment account before the closing
and back after the next year's opening. Synthetic books; run with ``bench --site <site> run-tests --module
rahparvaz.year_end.test_nature_adjustment``; everything is rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days

from rahparvaz.accounting import nature
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year
from rahparvaz.year_end import STEP_NATURE, STEP_NATURE_OPENING, closing

COMPANY = "_Test Rahparvaz Year Nature"
ABBR = "_TRYN"
YEAR, NEXT_YEAR = "_Test RP YN 1469", "_Test RP YN 1470"
YEAR_END = add_days(from_jalali(1470, 1, 1), -1)
OPENING = from_jalali(1470, 1, 1)


def _account(name, parent, **values):
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": name,
				"parent_account": parent,
				**values,
			}
		)
		.insert()
		.name
	)


def _post(day, rows):
	cost_center = frappe.get_cached_value("Company", COMPANY, "cost_center")
	entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": COMPANY,
			"posting_date": day,
			"accounts": [
				{
					"account": account,
					"cost_center": cost_center,
					("debit_in_account_currency" if amount > 0 else "credit_in_account_currency"): abs(
						amount
					),
				}
				for account, amount in rows
			],
		}
	).insert()
	entry.submit()
	return entry


def _balance(account, day):
	return nature.balance(account, day)


class TestNatureAdjustment(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, ABBR)
		make_jalali_year(YEAR, 1469, [COMPANY])
		make_jalali_year(NEXT_YEAR, 1470, [COMPANY])
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		cls.income = ledger_account(COMPANY, root_type="Income")
		equity = frappe.db.get_value(
			"Account", {"company": COMPANY, "is_group": 1, "root_type": "Equity"}, order_by="lft"
		)
		liabilities = frappe.db.get_value(
			"Account", {"company": COMPANY, "is_group": 1, "root_type": "Liability"}, order_by="lft"
		)
		assets = frappe.db.get_value(
			"Account", {"company": COMPANY, "is_group": 1, "root_type": "Asset"}, order_by="lft"
		)
		cls.summary = _account("_Test YN Summary", equity)
		cls.retained = _account("_Test YN Retained", equity)
		cls.closing_account = _account("_Test YN Closing", equity)
		cls.advances = _account("_Test YN Advances Received", liabilities)
		cls.debtors = _account(
			"_Test YN Other Debtors",
			assets,
			**{nature.NATURE_FIELD: nature.DEBIT, nature.COUNTER_FIELD: cls.advances},
		)
		cls.no_counter = _account("_Test YN No Counter", assets, **{nature.NATURE_FIELD: nature.DEBIT})
		nature.clear_cache()
		# Income 500 into cash; the debtors account ends 200 on the credit side.
		_post(from_jalali(1469, 2, 1), [(cls.cash, 500), (cls.income, -500)])
		_post(from_jalali(1469, 3, 1), [(cls.debtors, 100), (cls.cash, -100)])
		_post(from_jalali(1469, 4, 1), [(cls.cash, 300), (cls.debtors, -300)])

	def setUp(self):
		frappe.db.savepoint("year_nature")

	def tearDown(self):
		frappe.db.rollback(save_point="year_nature")

	def closing_doc(self, **values):
		return frappe.get_doc(
			{
				"doctype": "Year End Closing",
				"company": COMPANY,
				"fiscal_year": YEAR,
				"next_fiscal_year": NEXT_YEAR,
				"profit_loss_summary_account": self.summary,
				"retained_earnings_account": self.retained,
				"closing_opening_account": self.closing_account,
				**values,
			}
		).insert()

	def test_the_preview_counts_the_contrary_balance(self):
		doc = self.closing_doc()
		self.assertEqual(closing.preview(doc)["nature"]["buckets"], 1)

	def test_the_contrary_balance_moves_and_comes_back(self):
		doc = self.closing_doc()
		doc.run_step("temporary")
		doc.run_step("nature")
		self.assertEqual(doc.status, closing.NATURE_ADJUSTED)
		self.assertTrue(closing.vouchers_of(doc, STEP_NATURE))
		self.assertEqual(_balance(self.debtors, YEAR_END), 0)
		self.assertEqual(_balance(self.advances, YEAR_END), -200)
		doc.run_step("permanent")
		doc.run_step("opening")
		self.assertTrue(closing.vouchers_of(doc, STEP_NATURE_OPENING))
		self.assertEqual(_balance(self.debtors, OPENING), -200)
		self.assertEqual(_balance(self.advances, OPENING), 0)

	def test_the_adjustment_can_stay_in_the_next_year(self):
		doc = self.closing_doc(reverse_nature_adjustment=0)
		for step in ("temporary", "nature", "permanent", "opening"):
			doc.run_step(step)
		self.assertFalse(closing.vouchers_of(doc, STEP_NATURE_OPENING))
		self.assertEqual(_balance(self.advances, OPENING), -200)

	def test_the_reversal_undoes_every_step(self):
		doc = self.closing_doc()
		for step in ("temporary", "nature", "permanent", "opening"):
			doc.run_step(step)
		doc.reverse()
		self.assertEqual(doc.status, closing.REVERSED)
		self.assertEqual(_balance(self.debtors, OPENING), -200)
		self.assertEqual(_balance(self.advances, OPENING), 0)

	def test_a_contrary_balance_without_an_adjustment_account_can_refuse_the_closing(self):
		_post(from_jalali(1469, 5, 1), [(self.cash, 50), (self.no_counter, -50)])
		doc = self.closing_doc(refuse_contrary_balances=1)
		doc.run_step("temporary")
		doc.run_step("nature")
		self.assertIn("_Test YN No Counter", " ".join(closing.nature_preview(doc)["problems"]))
		with self.assertRaises(frappe.ValidationError):
			doc.run_step("permanent")

	def test_without_the_refusal_the_closing_runs(self):
		_post(from_jalali(1469, 5, 1), [(self.cash, 50), (self.no_counter, -50)])
		doc = self.closing_doc()
		for step in ("temporary", "permanent", "opening"):
			doc.run_step(step)
		self.assertEqual(doc.status, closing.OPENED)
