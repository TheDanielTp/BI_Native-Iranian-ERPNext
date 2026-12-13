"""The legal books (HK-A7): locked vouchers only, in register order, summed per Kol, pages that carry their totals, numbers that
continue, memorandum rows left out. Synthetic books; run with ``bench --site <site> run-tests --module
rahparvaz.legal_books.test_legal_books``; everything is rolled back.
"""

from io import BytesIO
from itertools import pairwise

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from rahparvaz.legal_books.export import audit_workbook
from rahparvaz.legal_books.printing import legal_book_pages
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.register.status import make_permanent
from rahparvaz.setup.property_setters import ensure_voucher_types
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year

COMPANY = "_Test Rahparvaz Legal Books"
ABBR = "_TRLB"
YEAR = "_Test RP LB 1469"


def _post(day, rows, memorandum=None):
	cost_center = frappe.get_cached_value("Company", COMPANY, "cost_center")
	entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": COMPANY,
			"voucher_type": "Journal Entry",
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
			"memorandum_accounts": [
				{"account": account, ("debit" if amount > 0 else "credit"): abs(amount)}
				for account, amount in (memorandum or [])
			],
		}
	).insert()
	entry.submit()
	return entry


def _memorandum_account(account_name, parent, is_group=0):
	existing = frappe.db.get_value("Account", {"company": COMPANY, "account_name": account_name})
	if existing:
		return existing
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": account_name,
				"parent_account": parent,
				"is_group": is_group,
				"is_memorandum": 1,
			}
		)
		.insert()
		.name
	)


class TestLegalBooks(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		frappe.db.set_single_value("Voucher Register Settings", "enabled", 1)
		# A run that stops early is committed by the test runner: what an earlier run left is used as it is.
		make_company(COMPANY, ABBR)
		if not frappe.db.exists("Fiscal Year", YEAR):
			make_jalali_year(YEAR, 1469, [COMPANY])
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		cls.income = ledger_account(COMPANY, root_type="Income")
		cls.equity = ledger_account(COMPANY, root_type="Equity")
		root = frappe.db.get_value(
			"Account",
			{"company": COMPANY, "is_group": 1, "root_type": "Asset", "parent_account": ("in", ("", None))},
		)
		group = _memorandum_account("_Test LB Memo", root, is_group=1)
		cls.memo_a = _memorandum_account("_Test LB Memo A", group)
		cls.memo_b = _memorandum_account("_Test LB Memo B", group)
		if frappe.db.exists("Journal Entry", {"company": COMPANY, "docstatus": 1}):
			return
		# Day 1: capital 1000; day 2: two sales of 100 and 50; day 3: a memorandum-only voucher.
		_post(from_jalali(1469, 1, 1), [(cls.cash, 1000), (cls.equity, -1000)])
		_post(from_jalali(1469, 1, 2), [(cls.cash, 100), (cls.income, -100)])
		_post(from_jalali(1469, 1, 2), [(cls.cash, 50), (cls.income, -50)])
		_post(from_jalali(1469, 1, 3), [], memorandum=[(cls.memo_a, 30), (cls.memo_b, -30)])
		make_permanent(COMPANY, YEAR, from_jalali(1469, 1, 31))

	def setUp(self):
		frappe.db.savepoint("legal_books")

	def tearDown(self):
		frappe.db.rollback(save_point="legal_books")

	def make_run(self, **values):
		return frappe.get_doc(
			{
				"doctype": "Legal Books Run",
				"company": COMPANY,
				"fiscal_year": YEAR,
				"from_date": from_jalali(1469, 1, 1),
				"to_date": from_jalali(1469, 1, 31),
				"lines_per_page": 5,
				**values,
			}
		).insert()

	def test_entries_per_day_sum_each_kol_and_balance(self):
		doc = self.make_run()
		self.assertEqual(doc.entries, 2)
		self.assertEqual(doc.documents, 3)
		self.assertEqual(flt(doc.total_debit), 1150)
		self.assertEqual(flt(doc.total_debit), flt(doc.total_credit))
		day_two = [row for row in doc.journal_lines if row.entry_no == 2]
		self.assertEqual(sorted(flt(row.debit) for row in day_two if row.debit), [150])
		self.assertEqual(day_two[0].register_from, 2)
		self.assertEqual(day_two[0].register_to, 3)

	def test_one_entry_per_voucher_in_register_order(self):
		doc = self.make_run(basis="Voucher")
		self.assertEqual(doc.entries, 3)
		self.assertEqual([row.register_from for row in doc.journal_lines if row.debit], [1, 2, 3])

	def test_memorandum_rows_stay_out(self):
		doc = self.make_run()
		accounts = {row.account for row in doc.journal_lines} | {row.account for row in doc.ledger_lines}
		parents = {frappe.db.get_value("Account", self.memo_a, "parent_account")}
		self.assertFalse(accounts & parents)

	def test_a_temporary_voucher_stops_the_run(self):
		_post(from_jalali(1469, 2, 5), [(self.cash, 10), (self.income, -10)])
		with self.assertRaises(frappe.ValidationError):
			self.make_run(to_date=from_jalali(1469, 2, 10))

	def test_pages_carry_their_totals_and_a_reprint_is_the_same(self):
		doc = self.make_run(basis="Voucher", lines_per_page=5)
		pages = legal_book_pages(doc, "journal")
		self.assertGreater(len(pages), 1)
		for before, after in pairwise(pages):
			self.assertEqual(before["carried"], after["brought"])
		self.assertEqual(pages[-1]["carried"], (flt(doc.total_debit), flt(doc.total_credit)))
		self.assertEqual(pages, legal_book_pages(doc, "journal"))
		ledger = legal_book_pages(doc, "ledger")
		self.assertEqual(
			len({page["account"] for page in ledger}), len({row.account for row in doc.ledger_lines})
		)

	def test_the_next_run_continues_the_numbers(self):
		first = self.make_run(to_date=from_jalali(1469, 1, 2))
		first.submit()
		_post(from_jalali(1469, 2, 1), [(self.cash, 20), (self.income, -20)])
		make_permanent(COMPANY, YEAR, from_jalali(1469, 2, 28))
		second = self.make_run(from_date=from_jalali(1469, 1, 3), to_date=from_jalali(1469, 2, 28))
		self.assertEqual(second.first_entry, first.first_entry + first.entries)
		self.assertEqual(second.first_journal_page, first.last_journal_page + 1)
		self.assertEqual(second.journal_lines[0].entry_no, second.first_entry)

	def test_an_overlapping_run_is_refused(self):
		self.make_run(to_date=from_jalali(1469, 1, 2)).submit()
		with self.assertRaises(frappe.ValidationError):
			self.make_run(from_date=from_jalali(1469, 1, 2), to_date=from_jalali(1469, 1, 31))

	def test_the_audit_workbook_has_the_journal_and_the_trial_balance(self):
		from openpyxl import load_workbook

		doc = self.make_run()
		book = load_workbook(BytesIO(audit_workbook(doc)))
		self.assertEqual(len(book.sheetnames), 2)
		self.assertEqual(book.worksheets[0].max_row, len(doc.journal_lines) + 1)
