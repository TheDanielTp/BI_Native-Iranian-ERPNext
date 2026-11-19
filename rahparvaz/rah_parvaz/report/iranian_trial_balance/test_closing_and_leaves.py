"""The Iranian Trial Balance's year-end option and its Tafsili level (M-24), on synthetic books.

Run with ``bench --site <site> run-tests --module`` and this module's dotted path; everything
is created inside the test and rolled back (after each class).
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt

from rahparvaz.accounting.document_kinds import CLOSING_ENTRY
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.rah_parvaz.report.iranian_trial_balance.iranian_trial_balance import execute
from rahparvaz.setup.property_setters import ensure_voucher_types
from rahparvaz.tafsili.convert import set_account_layers
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year, make_journal

COMPANY = "_Test Rahparvaz Trial Balance"
YEAR = "_Test RP TB 1469"
YEAR_END = add_days(from_jalali(1470, 1, 1), -1)


def _books():
	ensure_voucher_types()
	make_company(COMPANY, "_TRTB")
	make_jalali_year(YEAR, 1469, [COMPANY])
	return ledger_account(COMPANY, account_type="Cash"), ledger_account(COMPANY, root_type="Equity")


def _filters(**values):
	filters = frappe._dict(
		company=COMPANY,
		fiscal_year=YEAR,
		from_date=from_jalali(1469, 1, 1),
		to_date=YEAR_END,
		column_format="8",
		report_level="Moein",
		show_zero_values=1,
	)
	filters.update(values)
	return filters


class TestYearEndClosingDocument(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.cash, cls.equity = _books()
		make_journal(COMPANY, from_jalali(1469, 1, 15), cls.cash, cls.equity, 1000)
		make_journal(COMPANY, YEAR_END, cls.equity, cls.cash, 1000, CLOSING_ENTRY)

	def closing_debit(self, filters):
		rows = execute(filters)[1]
		return flt(next(row for row in rows if row.get("account") == self.cash)["closing_debit"])

	def test_the_closing_document_zeroes_the_year_end_by_default(self):
		self.assertEqual(self.closing_debit(_filters()), 0)

	def test_leaving_out_the_closing_document_shows_the_balance_before_it(self):
		self.assertEqual(self.closing_debit(_filters(exclude_closing_documents=1)), 1000)


class TestTafsiliLevelCountsOnce(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.cash, cls.equity = _books()
		cls.group = frappe.get_doc(
			{
				"doctype": "Tafsili Group",
				"company": COMPANY,
				"group_code": "91",
				"group_title": "_Test People",
			}
		).insert()
		cls.leaves = [
			frappe.get_doc(
				{
					"doctype": "Tafsili Leaf",
					"company": COMPANY,
					"tafsili_group": cls.group.name,
					"leaf_title": title,
				}
			)
			.insert()
			.name
			for title in ("_Test A", "_Test B")
		]
		account = frappe.get_doc("Account", cls.equity)
		rule = {"layer_number": 1, "mandatory": 0, "restriction_type": "Entire Group"}
		set_account_layers(account, [{**rule, "tafsili_group": cls.group.name}])
		account.save()
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": from_jalali(1469, 2, 1),
				"accounts": [
					{"account": cls.cash, "debit_in_account_currency": 300},
					{"account": cls.equity, "credit_in_account_currency": 300, "tafsili_1": cls.leaves[0]},
				],
			}
		).insert()
		entry.submit()
		cls.entry = entry.name

	def test_a_posting_with_two_leaves_of_the_group_is_refused(self):
		filters = _filters(report_level="Tafsili Account", tafsili_group=self.group.name)
		execute(filters)
		# An account takes a group in one layer only, so a posting with two leaves of a group
		# only comes from older or imported data: write the second leaf onto the GL row.
		frappe.db.set_value(
			"GL Entry",
			{"voucher_no": self.entry, "account": self.equity, "is_cancelled": 0},
			"tafsili_2",
			self.leaves[1],
		)
		with self.assertRaises(frappe.ValidationError):
			execute(filters)
