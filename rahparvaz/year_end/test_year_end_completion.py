"""Year-end completion (HK-A13): memorandum balances closed and carried, the year made final, clearing accounts that stop the
close, other apps' checks through the year-end hook (HK-P2), the steps undone one at a time in reverse order, and the closed
year refusing new postings. Synthetic books; run with
``bench --site <site> run-tests --module rahparvaz.year_end.test_year_end_completion``; everything is rolled back.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt

from rahparvaz.localization.calendar import from_jalali
from rahparvaz.memorandum import posting as memorandum_posting
from rahparvaz.register.review import review
from rahparvaz.register.test_review import company_rules
from rahparvaz.setup.property_setters import ensure_voucher_types
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year
from rahparvaz.year_end import STEP_OPENING, STEP_PERMANENT, closing

COMPANY = "_Test Rahparvaz Year Completion"
ABBR = "_TRYC"
YEAR, NEXT_YEAR = "_Test RP YC 1469", "_Test RP YC 1470"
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


def _post(day, rows, memorandum=None, submit=True):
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
	if submit:
		entry.submit()
	return entry


def _memorandum_balance(account, day):
	return flt(memorandum_posting.balance(COMPANY, account, day))


def _payroll_check(doc):
	"""Stands in for another app's year-end check, such as the payroll app's."""
	return [f"The payroll of Esfand {doc.fiscal_year} is not posted."]


def _broken_check(doc):
	raise RuntimeError("this check is broken")


def _checks(*names):
	return patch.object(
		closing, "year_end_check_paths", return_value=[f"{__name__}.{name}" for name in names]
	)


class TestYearEndCompletion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		frappe.db.set_single_value("Voucher Register Settings", "enabled", 1)
		make_company(COMPANY, ABBR)
		make_jalali_year(YEAR, 1469, [COMPANY])
		make_jalali_year(NEXT_YEAR, 1470, [COMPANY])
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		cls.income = ledger_account(COMPANY, root_type="Income")
		roots = {
			root: frappe.db.get_value(
				"Account",
				{"company": COMPANY, "is_group": 1, "root_type": root, "parent_account": ("in", ("", None))},
			)
			for root in ("Asset", "Equity")
		}
		cls.summary = _account("_Test YC Summary", roots["Equity"])
		cls.retained = _account("_Test YC Retained", roots["Equity"])
		cls.closing_account = _account("_Test YC Closing", roots["Equity"])
		cls.suspense = _account("_Test YC Suspense", roots["Asset"])
		memo_group = _account("_Test YC Memorandum", roots["Asset"], is_group=1, is_memorandum=1)
		cls.guarantees = _account("_Test YC Guarantees", memo_group, is_memorandum=1)
		cls.guarantors = _account("_Test YC Guarantors", memo_group, is_memorandum=1)
		_post(from_jalali(1469, 2, 1), [(cls.cash, 500), (cls.income, -500)])
		_post(from_jalali(1469, 3, 1), [], memorandum=[(cls.guarantees, 70), (cls.guarantors, -70)])

	def setUp(self):
		frappe.db.savepoint("year_completion")

	def tearDown(self):
		frappe.db.rollback(save_point="year_completion")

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

	def run_all(self, doc):
		for step in ("temporary", "permanent", "opening"):
			doc.run_step(step)
		return doc

	def year_statuses(self):
		return set(
			frappe.get_all(
				"Voucher Register Entry", filters={"company": COMPANY, "fiscal_year": YEAR}, pluck="status"
			)
		)

	def test_memorandum_balances_are_closed_and_carried(self):
		doc = self.closing_doc(make_year_final=0)
		doc.run_step("temporary")
		doc.run_step("permanent")
		self.assertEqual(_memorandum_balance(self.guarantees, YEAR_END), 0)
		self.assertEqual(len(closing.vouchers_of(doc, STEP_PERMANENT)), 2)
		doc.run_step("opening")
		self.assertEqual(_memorandum_balance(self.guarantees, OPENING), 70)
		self.assertEqual(_memorandum_balance(self.guarantors, OPENING), -70)
		self.assertEqual(len(closing.vouchers_of(doc, STEP_OPENING)), 2)

	def test_the_year_is_final_after_the_run_and_refuses_postings(self):
		doc = self.run_all(self.closing_doc())
		self.assertTrue(doc.year_made_final)
		self.assertEqual(self.year_statuses(), {"Final"})
		draft = _post(from_jalali(1469, 6, 1), [(self.cash, 10), (self.income, -10)], submit=False)
		frappe.db.savepoint("refused")
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc("Journal Entry", draft.name).submit()
		frappe.db.rollback(save_point="refused")

	def test_the_review_a_company_requires_comes_before_the_final_year(self):
		company_rules(COMPANY, review_required=1)
		doc = self.closing_doc()
		doc.run_step("temporary")
		doc.run_step("permanent")
		opened = frappe.db.count("Journal Entry", {"company": COMPANY, "posting_date": OPENING})
		with self.assertRaisesRegex(frappe.ValidationError, "not reviewed"):
			doc.run_step("opening")
		self.assertEqual(
			frappe.db.count("Journal Entry", {"company": COMPANY, "posting_date": OPENING}), opened
		)
		# The closing's own vouchers are documents of the year too.
		waiting = frappe.get_all(
			"Voucher Register Entry", {"company": COMPANY, "fiscal_year": YEAR}, pluck="name"
		)
		self.assertEqual(review(waiting)["problems"], [])
		doc.reload()
		doc.run_step("opening")
		self.assertEqual(self.year_statuses(), {"Final"})

	def test_the_reversal_reopens_the_year_and_restores_the_balances(self):
		doc = self.run_all(self.closing_doc())
		doc.reverse()
		self.assertEqual(doc.status, closing.REVERSED)
		self.assertFalse(doc.year_made_final)
		self.assertNotIn("Final", self.year_statuses())
		self.assertEqual(_memorandum_balance(self.guarantees, OPENING), 70)
		self.assertEqual(frappe.db.count("GL Entry", {"account": self.closing_account, "is_cancelled": 0}), 0)

	def test_the_steps_are_undone_one_at_a_time_in_reverse_order(self):
		doc = self.run_all(self.closing_doc())
		doc.undo_last_step()
		self.assertEqual(doc.status, closing.PERMANENT_CLOSED)
		self.assertNotIn("Final", self.year_statuses())
		self.assertFalse(closing.vouchers_of(doc, STEP_OPENING))
		doc.undo_last_step()
		self.assertEqual(doc.status, closing.TEMPORARY_CLOSED)
		self.assertEqual(_memorandum_balance(self.guarantees, YEAR_END), 70)
		doc.undo_last_step()
		self.assertEqual(doc.status, closing.DRAFT)
		self.assertFalse(doc.steps)
		with self.assertRaises(frappe.ValidationError):
			doc.undo_last_step()

	def test_a_clearing_account_with_a_balance_stops_the_close(self):
		_post(from_jalali(1469, 4, 1), [(self.suspense, 25), (self.cash, -25)])
		doc = self.closing_doc(clearing_accounts=[{"account": self.suspense}])
		self.assertIn("_Test YC Suspense", " ".join(closing.before_problems(doc)))
		with self.assertRaises(frappe.ValidationError):
			doc.run_step("temporary")

	def test_another_apps_check_stops_every_step_under_its_title(self):
		doc = self.closing_doc()
		with _checks("_payroll_check"):
			self.assertIn(
				f"Rah Parvaz: The payroll of Esfand {YEAR} is not posted.", closing.before_problems(doc)
			)
			with self.assertRaises(frappe.ValidationError):
				doc.run_step("temporary")
		self.assertEqual(doc.status, closing.DRAFT)

	def test_another_apps_check_does_not_stop_an_undo(self):
		# A provision posted late means undoing the temporary closing; the payroll check must not trap that.
		doc = self.closing_doc()
		doc.run_step("temporary")
		with _checks("_payroll_check"):
			doc.undo_last_step()
		self.assertEqual(doc.status, closing.DRAFT)

	def test_a_check_that_cannot_run_is_itself_a_problem(self):
		doc = self.closing_doc()
		with _checks("_broken_check"):
			problems = " ".join(closing.before_problems(doc))
		self.assertIn(f"{__name__}._broken_check", problems)
