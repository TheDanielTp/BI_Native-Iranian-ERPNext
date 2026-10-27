"""The Iranian Trial Balance's year-end option and its Tafsili level (M-24), on synthetic books.

Run with ``bench --site <site> run-tests --module`` and this module's dotted path; everything
is created inside the test and rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt

from rahparvaz.accounting.document_kinds import CLOSING_ENTRY, ensure_voucher_types
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.rah_parvaz.report.iranian_trial_balance.iranian_trial_balance import execute
from rahparvaz.tafsili.convert import set_account_layers
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year, make_journal

COMPANY = "_Test Rahparvaz Trial Balance"
YEAR = "_Test RP TB 1469"


class TestTrialBalanceClosingAndLeaves(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		make_company(COMPANY, "_TRTB")
		make_jalali_year(YEAR, 1469, [COMPANY])
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		cls.equity = ledger_account(COMPANY, root_type="Equity")
		cls.year_end = add_days(from_jalali(1470, 1, 1), -1)
		make_journal(COMPANY, from_jalali(1469, 1, 15), cls.cash, cls.equity, 1000)
		make_journal(COMPANY, cls.year_end, cls.equity, cls.cash, 1000, CLOSING_ENTRY)

	def filters(self, **extra):
		return frappe._dict(
			company=COMPANY,
			fiscal_year=YEAR,
			from_date=from_jalali(1469, 1, 1),
			to_date=self.year_end,
			column_format="8",
			report_level="Moein",
			show_zero_values=1,
			**extra,
		)

	def closing_debit(self, filters, account):
		rows = execute(filters)[1]
		return flt(next(row for row in rows if row.get("account") == account)["closing_debit"])

	def test_the_closing_document_zeroes_the_year_end_by_default(self):
		self.assertEqual(self.closing_debit(self.filters(), self.cash), 0)

	def test_leaving_out_the_closing_document_shows_the_balance_before_it(self):
		self.assertEqual(self.closing_debit(self.filters(exclude_closing_documents=1), self.cash), 1000)

	def test_a_posting_with_two_leaves_of_the_group_is_refused_at_tafsili_level(self):
		group = frappe.get_doc(
			{
				"doctype": "Tafsili Group",
				"company": COMPANY,
				"group_code": "91",
				"group_title": "_Test People",
			}
		).insert()
		leaves = [
			frappe.get_doc(
				{
					"doctype": "Tafsili Leaf",
					"company": COMPANY,
					"tafsili_group": group.name,
					"leaf_title": title,
				}
			)
			.insert()
			.name
			for title in ("_Test A", "_Test B")
		]
		account = frappe.get_doc("Account", self.equity)
		set_account_layers(
			account,
			[
				{
					"layer_number": number,
					"mandatory": 0,
					"restriction_type": "Entire Group",
					"tafsili_group": group.name,
				}
				for number in (1, 2)
			],
		)
		account.save()
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": from_jalali(1469, 2, 1),
				"accounts": [
					{"account": self.cash, "debit_in_account_currency": 300},
					{
						"account": self.equity,
						"credit_in_account_currency": 300,
						"tafsili_1": leaves[0],
						"tafsili_2": leaves[1],
					},
				],
			}
		).insert()
		entry.submit()
		filters = self.filters(report_level="Tafsili Account", tafsili_group=group.name)
		with self.assertRaises(frappe.ValidationError):
			execute(filters)
