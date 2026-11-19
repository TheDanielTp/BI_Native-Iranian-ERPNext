"""H-7 as the owner decided it (Q4: real vouchers, made safe), the review's R-33 and R-64, and L-17.

- The closing and opening pair stays out of ERPNext's receivable and payable ledger: the invoices keep their outstanding.
- A closing's voucher is cancelled by reversing the closing, not on its own form.
- A closing row keeps a Tafsili account its account's rule no longer accepts, so that account is still closed (R-33).
- Each finance book is closed in its own entries; a foreign-currency balance at a rate of exactly 1 closes at that rate.
- Before any step: drafts, an earlier open year, a Period Closing Voucher, stock balances, registered assets and
  foreign-currency residues are reported, and stop the step.

Run with ``bench --site <site> run-tests --module rahparvaz.year_end.test_year_end_safety``; everything is rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, getdate, now

from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number
from rahparvaz.tafsili.test_layers import _set_layers
from rahparvaz.year_end import STEP_OPENING, STEP_PERMANENT, closing
from rahparvaz.year_end.test_year_end import YearEndWorld, balance


def raw_gl(account, amount, posting_date, foreign=None, **extra):
	"""A ledger row written directly: the checks read only the ledger, and every test is rolled back."""
	foreign = amount if foreign is None else foreign
	frappe.get_doc(
		{
			"doctype": "GL Entry",
			"name": frappe.generate_hash(length=12),
			"creation": now(),
			"modified": now(),
			"company": COMPANY,
			"account": account,
			"posting_date": posting_date,
			"debit": max(amount, 0),
			"credit": max(-amount, 0),
			"debit_in_account_currency": max(foreign, 0),
			"credit_in_account_currency": max(-foreign, 0),
			"account_currency": frappe.db.get_value("Account", account, "account_currency"),
			"voucher_type": "Journal Entry",
			"voucher_no": "ZZ-YE-RAW",
			"is_cancelled": 0,
			"docstatus": 1,
			**extra,
		}
	).db_insert()


class TestYearEndSafety(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.w = YearEndWorld()
		cls.end = getdate(cls.w.year.year_end_date)
		cls.opening = getdate(cls.w.next_year.year_start_date)

	def setUp(self):
		frappe.db.savepoint("year_end_safety")

	def tearDown(self):
		frappe.db.rollback(save_point="year_end_safety")

	def closed(self):
		doc = self.w.closing()
		for step in ("temporary", "permanent", "opening"):
			doc.run_step(step)
		return doc

	def account(self, name, number="110202", **extra):
		parent = frappe.db.get_value("Account", _account_by_number(number), "parent_account")
		return (
			frappe.get_doc(
				{
					"doctype": "Account",
					"company": COMPANY,
					"account_name": name,
					"parent_account": parent,
					"is_group": 0,
					**extra,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def problems(self):
		return " | ".join(closing.before_problems(self.w.closing()))

	def test_the_closing_pair_stays_out_of_the_receivable_ledger(self):
		invoice, _purchase, _receipt = self.w.activity()
		doc = self.closed()
		vouchers = closing.vouchers_of(doc, STEP_PERMANENT, STEP_OPENING)
		self.assertTrue(frappe.db.count("Payment Ledger Entry", {"voucher_no": ["in", vouchers]}))
		self.assertFalse(
			frappe.db.count("Payment Ledger Entry", {"voucher_no": ["in", vouchers], "delinked": 0})
		)
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount")), 400)
		self.assertEqual(self.receivable_vouchers(invoice.customer), {invoice.name})
		doc.reverse()
		self.assertFalse(
			frappe.db.count("Payment Ledger Entry", {"voucher_no": ["in", vouchers], "delinked": 0})
		)
		self.assertEqual(self.receivable_vouchers(invoice.customer), {invoice.name})

	def receivable_vouchers(self, customer):
		from erpnext.accounts.report.accounts_receivable.accounts_receivable import execute

		_columns, rows, *_rest = execute(
			frappe._dict(
				company=COMPANY,
				report_date=str(self.opening),
				party_type="Customer",
				party=[customer],
				ageing_based_on="Due Date",
				range="30, 60, 90, 120",
			)
		)
		return {
			row.get("voucher_no") for row in rows if row.get("voucher_no") and flt(row.get("outstanding"))
		}

	def test_a_closing_voucher_is_cancelled_by_reversing_the_closing(self):
		self.w.activity()
		doc = self.closed()
		voucher = closing.vouchers_of(doc, STEP_PERMANENT)[0]
		with self.assertRaisesRegex(frappe.ValidationError, "reverse the closing there"):
			frappe.get_doc("Journal Entry", voucher).cancel()
		doc.reverse()
		self.assertEqual(frappe.db.get_value("Journal Entry", voucher, "docstatus"), 2)

	def test_a_tightened_rule_does_not_leave_a_tafsili_account_unclosed(self):
		self.w.activity()
		customer = self.w.leaves["customer"]
		self.assertEqual(balance(self.w.receivable, self.end, "tafsili_1", customer), 400)
		# The customer's Tafsili account is no longer accepted on the receivable: history keeps it, the closing must too.
		_set_layers(
			self.w.receivable,
			{
				1: (1, [(self.w.group.name, rules.EXCEPT, [customer])]),
				2: (0, [(self.w.costs.name, rules.ALL, [])]),
			},
		)
		doc = self.closed()
		self.assertEqual(balance(self.w.receivable, self.end, "tafsili_1", customer), 0)
		self.assertEqual(balance(self.w.receivable, self.opening, "tafsili_1", customer), 400)
		self.assertFalse(frappe.flags.get("tafsili_mirror"), "no request-wide flag is left behind")
		self.assertEqual(doc.status, "Opened")

	def test_each_finance_book_is_closed_in_its_own_entries(self):
		self.w.activity()
		book = frappe.get_doc({"doctype": "Finance Book", "finance_book_name": "Zz YE Book"}).insert(
			ignore_permissions=True
		)
		raw_gl(self.w.income, -300, self.end, finance_book=book.name, cost_center=self.w.center)
		raw_gl(self.w.cash, 300, self.end, finance_book=book.name)
		doc = self.closed()
		books = {
			frappe.db.get_value("Journal Entry", row.voucher_no, "finance_book")
			for row in doc.steps
			if row.voucher_no
		}
		self.assertEqual(books, {None, book.name})
		in_book = frappe.db.sql(
			"""select ifnull(sum(debit - credit), 0) from `tabGL Entry`
			where account = %s and is_cancelled = 0 and posting_date <= %s and finance_book = %s""",
			(self.w.cash, self.end, book.name),
		)[0][0]
		self.assertEqual(flt(in_book), 0)

	def test_a_foreign_balance_at_a_rate_of_one_closes_at_that_rate(self):
		self.w.activity()
		dollars = self.account("Zz YE Dollars", account_currency="USD")
		raw_gl(dollars, 500, self.end, foreign=500)
		raw_gl(self.w.cash, -500, self.end)
		self.closed()
		for date, expected in ((self.end, 0), (self.opening, 500)):
			base, foreign = frappe.db.sql(
				"""select ifnull(sum(debit - credit), 0), ifnull(sum(debit_in_account_currency - credit_in_account_currency), 0)
				from `tabGL Entry` where account = %s and is_cancelled = 0 and posting_date <= %s""",
				(dollars, date),
			)[0]
			self.assertEqual((flt(base), flt(foreign)), (expected, expected))

	def test_what_stops_a_closing(self):
		self.assertEqual(self.problems(), "")
		start = getdate(self.w.year.year_start_date)
		cases = [
			(lambda: self.draft(start), "draft vouchers"),
			(lambda: self.earlier_profit(start), "not closed"),
			(self.period_closing_voucher, "Period Closing Voucher"),
			(self.stock_balance, "stock accounts hold a balance"),
			(self.registered_asset, "registered as ERPNext Asset"),
			(self.foreign_residue, "Revalue the foreign-currency accounts"),
		]
		for make, fragment in cases:
			with self.subTest(fragment):
				frappe.db.savepoint("year_end_problem")
				try:
					make()
					self.assertIn(fragment, self.problems())
					with self.assertRaises(frappe.ValidationError):
						self.w.closing().run_step("temporary")
				finally:
					frappe.db.rollback(save_point="year_end_problem")

	def draft(self, start):
		journal = frappe.new_doc("Journal Entry")
		journal.update(
			{"company": COMPANY, "posting_date": add_days(start, 10), "voucher_type": "Journal Entry"}
		)
		journal.append("accounts", {"account": self.w.cash, "debit_in_account_currency": 10})
		journal.append("accounts", {"account": self.w.cash, "credit_in_account_currency": 10})
		journal.flags.ignore_validate = True
		journal.insert(ignore_permissions=True)

	def earlier_profit(self, start):
		day = add_days(start, -30)
		raw_gl(self.w.income, -250, day, cost_center=self.w.center)
		raw_gl(self.w.cash, 250, day)

	def period_closing_voucher(self):
		frappe.get_doc(
			{
				"doctype": "Period Closing Voucher",
				"name": "ZZ-YE-PCV",
				"company": COMPANY,
				"docstatus": 1,
				"period_end_date": self.w.year.year_start_date,
			}
		).db_insert()

	def stock_balance(self):
		stock = self.account("Zz YE Stock", account_type="Stock")
		raw_gl(stock, 700, self.end)
		raw_gl(self.w.cash, -700, self.end)

	def registered_asset(self):
		frappe.get_doc(
			{
				"doctype": "Asset",
				"name": "ZZ-YE-ASSET",
				"company": COMPANY,
				"docstatus": 1,
				"status": "Submitted",
				"asset_name": "Zz YE Asset",
			}
		).db_insert()

	def foreign_residue(self):
		dollars = self.account("Zz YE Residue", account_currency="USD")
		raw_gl(dollars, 90, self.end, foreign=0)
		raw_gl(self.w.cash, -90, self.end)
