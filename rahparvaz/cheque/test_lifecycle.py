"""HK-T2a: legal action, write-off, taking a cheque back from the bank, the return of an endorsed cheque that bounced; the
agreement date, the term and the nature; the steps that post nothing; the year end's move to current.

Run with ``bench --site <site> run-tests --module rahparvaz.cheque.test_lifecycle``; everything is rolled back.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_months, flt, getdate, nowdate

from rahparvaz import cheque as rules
from rahparvaz.cheque import opening, reports, terms, vouchers
from rahparvaz.cheque.test_cheque import ChequeWorld
from rahparvaz.patches.v1_1 import fill_cheque_details
from rahparvaz.person_card import card
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number

FAR = add_months(nowdate(), 15)


class LifecycleWorld(ChequeWorld):
	"""The cheque world with an account for every optional role. The new accounts have no Tafsili layer."""

	def __init__(self):
		super().__init__()
		asset = frappe.db.get_value("Account", self.notes_receivable, "parent_account")
		liability = frappe.db.get_value("Account", self.notes_payable, "parent_account")
		expense = frappe.db.get_value(
			"Account", {"company": COMPANY, "root_type": "Expense", "is_group": 0}, "parent_account"
		)
		self.legal = self._account("Zz Cheques in Legal Action", asset, {})
		self.lost = self._account("Zz Written-Off Cheques", expense, {})
		self.long_receivable = self._account("Zz Long Notes Receivable", asset, {})
		self.long_collection = self._account("Zz Long Notes In Collection", asset, {})
		self.long_payable = self._account("Zz Long Notes Payable", liability, {})
		self.optional = {
			"Cheques in Legal Action": self.legal,
			"Written-Off Cheques": self.lost,
			"Long-Term Notes Receivable": self.long_receivable,
			"Long-Term Notes In Collection": self.long_collection,
			"Long-Term Notes Payable": self.long_payable,
		}
		self.configure_optional()

	def configure_optional(self, skip=()):
		self.configure()
		settings = frappe.get_doc("Cheque Settings")
		for role, account in self.optional.items():
			if role not in skip:
				settings.append("accounts", {"company": COMPANY, "role": role, "account": account})
		settings.save(ignore_permissions=True)

	def balances(self):
		"""{account: debit - credit} of every cheque account that has a balance, and of the write-off account."""
		accounts = [
			self.notes_receivable,
			self.in_collection,
			self.returned,
			self.notes_payable,
			*self.optional.values(),
		]
		rows = frappe.db.sql(
			"select account, sum(debit - credit) from `tabGL Entry` where is_cancelled = 0 and account in %s group by account",
			(accounts,),
		)
		return {account: flt(amount, 2) for account, amount in rows if abs(flt(amount)) > 0.005}


class LifecycleCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.w = LifecycleWorld()

	def setUp(self):
		frappe.db.savepoint("cheque_lifecycle")
		self.start = self.w.balances()

	def tearDown(self):
		frappe.db.rollback(save_point="cheque_lifecycle")
		frappe.clear_messages()

	def made(self, *steps, kind="Received", **extra):
		cheque = self.w.cheque(kind, **extra)
		cheque.submit()
		for step in steps:
			cheque.run_step(step, **({"party": self.w.masters["supplier"]} if step == "endorse" else {}))
		return cheque

	def assertHolds(self, **expected):
		"""The cheque accounts moved by exactly this since the test began ({attribute of the world: amount})."""
		now = self.w.balances()
		moved = {
			account: flt(now.get(account, 0) - self.start.get(account, 0), 2)
			for account in {*now, *self.start}
		}
		self.assertEqual(
			{account: amount for account, amount in moved.items() if amount},
			{getattr(self.w, name): amount for name, amount in expected.items()},
		)

	def assertStored(self, cheque, **expected):
		values = frappe.db.get_value("Cheque", cheque.name, list(expected), as_dict=True)
		self.assertEqual({key: values[key] or None for key in expected}, expected)

	def refused(self, text, call):
		with self.assertRaisesRegex(frappe.ValidationError, text):
			call()


class TestNewSteps(LifecycleCase):
	def test_taking_a_cheque_back_from_the_bank_returns_it_to_hand(self):
		cheque = self.made("deposit")
		self.assertHolds(in_collection=1000)
		self.assertEqual(cheque.run_step("withdraw")["status"], "In Hand")
		self.assertHolds(notes_receivable=1000)
		self.assertStored(cheque, held_in=self.w.notes_receivable)
		cheque.undo_last_step()
		self.assertHolds(in_collection=1000)
		self.assertStored(cheque, status="In Collection", held_in=self.w.in_collection)
		# In hand again, it can take every step a cheque in hand can.
		cheque.run_step("withdraw")
		cheque.run_step("endorse", party=self.w.masters["supplier"])
		self.assertHolds()

	def test_legal_action_moves_a_returned_cheque_and_undoes(self):
		cheque = self.made()
		self.refused("cannot be given this step", lambda: cheque.run_step("legal_action"))
		cheque.run_step("deposit")
		cheque.run_step("bounce")
		self.refused("not a legal route", lambda: cheque.run_step("legal_action", legal_route="Prayer"))
		cheque.run_step("legal_action", legal_route="Civil Claim")
		self.assertHolds(legal=1000)
		self.assertStored(cheque, status="In Legal Action", legal_route="Civil Claim")
		cheque.undo_last_step()
		self.assertHolds(returned=1000)
		self.assertStored(cheque, status="Returned", legal_route=None)

	def test_money_won_in_legal_action_reaches_the_bank(self):
		cheque = self.made("deposit", "bounce", "legal_action")
		voucher = cheque.run_step("collect")["voucher"]
		self.assertHolds()
		self.assertStored(cheque, status="Collected", held_in=None)
		self.assertEqual(
			frappe.db.get_value("GL Entry", {"voucher_no": voucher, "account": self.w.bank_ledger}, "debit"),
			1000,
		)

	def test_a_cheque_in_legal_action_can_be_settled_and_given_back(self):
		invoice = self.w.sales_invoice(rate=1000)
		invoice.submit()
		cheque = self.made(
			"deposit", "bounce", "legal_action", invoices=[("Sales Invoice", invoice.name, 1000)]
		)
		cheque.run_step("give_back")
		self.assertHolds()
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount")), 1000)

	def test_without_its_own_account_legal_action_posts_nothing(self):
		self.w.configure_optional(skip=("Cheques in Legal Action",))
		cheque = self.made("deposit", "bounce")
		result = cheque.run_step("legal_action")
		self.assertEqual(result, {"status": "In Legal Action", "voucher": None})
		self.assertFalse(
			frappe.db.get_value(
				"Cheque History", {"parent": cheque.name, "step": "Take Legal Action"}, "note"
			),
			"no route was chosen, so the history says nothing about one",
		)
		self.assertHolds(returned=1000)
		cheque.undo_last_step()
		self.assertStored(cheque, status="Returned", held_in=self.w.returned)

	def test_a_lost_cheque_is_written_off(self):
		for steps in (("deposit", "bounce"), ("deposit", "bounce", "legal_action")):
			with self.subTest(steps=steps):
				cheque = self.made(*steps)
				voucher = cheque.run_step("write_off")["voucher"]
				self.assertHolds(lost=1000)
				self.assertStored(cheque, status="Written Off", held_in=None)
				self.assertTrue(
					frappe.db.get_value(
						"GL Entry", {"voucher_no": voucher, "account": self.w.lost}, "cost_center"
					)
				)
				self.refused("cannot be given this step", lambda: cheque.run_step("deposit"))
				cheque.undo_last_step()
				frappe.db.rollback(save_point="cheque_lifecycle")
				frappe.db.savepoint("cheque_lifecycle")

	def test_the_write_off_account_is_an_expense_or_the_allowance(self):
		settings = frappe.get_doc("Cheque Settings")
		row = next(r for r in settings.accounts if r.company == COMPANY and r.role == "Written-Off Cheques")
		row.account = _account_by_number("110202")
		settings.save(ignore_permissions=True)
		row.account = self.w.notes_payable
		self.refused("must be an", lambda: settings.save(ignore_permissions=True))

	def test_the_write_off_asks_for_its_account(self):
		self.w.configure_optional(skip=("Written-Off Cheques",))
		cheque = self.made("deposit", "bounce")
		self.refused("Cheque Settings", lambda: cheque.run_step("write_off"))

	def test_an_endorsed_cheque_that_bounced_comes_back(self):
		supplier = self.w.masters["supplier"]
		cheque = self.made("endorse")
		self.assertHolds()
		self.assertStored(cheque, endorsed_to=supplier)
		voucher = cheque.run_step("return_endorsed")["voucher"]
		self.assertHolds(returned=1000)
		self.assertStored(cheque, status="Returned", endorsed_to=None)
		rows = frappe.get_all(
			"Journal Entry Account",
			filters={"parent": voucher, "party_type": "Supplier"},
			fields=["party", "account", "credit", "reference_name"],
		)
		self.assertEqual(
			[(r.party, r.account, r.credit, r.reference_name) for r in rows],
			[(supplier, self.w.payable, 1000, None)],
			"we owe the supplier again",
		)
		cheque.undo_last_step()
		self.assertHolds()
		self.assertStored(cheque, status="Endorsed", endorsed_to=supplier)

	def test_its_return_reopens_the_invoice_the_endorsement_paid(self):
		invoice = self.w.purchase_invoice(rate=700)
		invoice.submit()
		cheque = self.made("endorse")
		self.reconcile(cheque.live_steps()[-1].voucher_no, invoice)
		self.assertEqual(self.owed(invoice), 0)
		voucher = cheque.run_step("return_endorsed")["voucher"]
		self.assertEqual(self.owed(invoice), 700)
		rows = frappe.get_all(
			"Journal Entry Account",
			filters={"parent": voucher, "party_type": "Supplier"},
			fields=["credit", "reference_name"],
			order_by="idx",
		)
		self.assertEqual([(r.credit, r.reference_name) for r in rows], [(700, invoice.name), (300, None)])

	def owed(self, invoice):
		return flt(frappe.db.get_value("Purchase Invoice", invoice.name, "outstanding_amount"))

	def reconcile(self, journal, invoice):
		"""Allocate the supplier's debit in the endorsement to the invoice, as the Payment Reconciliation tool does."""
		tool = frappe.get_doc(
			{
				"doctype": "Payment Reconciliation",
				"company": COMPANY,
				"party_type": "Supplier",
				"party": invoice.supplier,
				"receivable_payable_account": invoice.credit_to,
			}
		)
		tool.get_unreconciled_entries()
		tool.allocate_entries(
			frappe._dict(
				invoices=[row.as_dict() for row in tool.invoices if row.invoice_number == invoice.name],
				payments=[row.as_dict() for row in tool.payments if row.reference_name == journal],
			)
		)
		tool.reconcile()

	def test_every_new_step_undoes_back_to_the_receipt(self):
		cheque = self.made(
			"deposit",
			"withdraw",
			"endorse",
			"return_endorsed",
			"deposit",
			"bounce",
			"legal_action",
			"write_off",
		)
		seen = []
		while cheque.live_steps():
			seen.append(cheque.undo_last_step()["status"])
		self.assertEqual(
			seen,
			[
				"In Legal Action",
				"Returned",
				"In Collection",
				"Returned",
				"Endorsed",
				"In Hand",
				"In Collection",
				"In Hand",
			],
		)
		self.assertHolds(notes_receivable=1000)
		frappe.get_doc("Cheque", cheque.name).cancel()
		self.assertHolds()


class TestDetails(LifecycleCase):
	def test_changing_dates_posts_nothing_and_is_kept_in_the_history(self):
		cheque = self.made()
		vouchers_before = frappe.db.count("GL Entry")
		new_due, agreed = add_days(nowdate(), 60), add_days(nowdate(), 75)
		result = cheque.run_step("change_dates", due_date=new_due, agreement_date=agreed, note="تماس تلفنی")
		self.assertEqual(result, {"status": "In Hand", "voucher": None})
		self.assertEqual(frappe.db.count("GL Entry"), vouchers_before)
		self.assertStored(cheque, due_date=getdate(new_due), agreement_date=getdate(agreed))
		row = frappe.get_all(
			"Cheque History",
			filters={"parent": cheque.name},
			fields=["step", "from_status", "to_status", "voucher_no", "note"],
			order_by="idx desc",
			limit=1,
		)[0]
		self.assertEqual(
			(row.step, row.from_status, row.to_status, row.voucher_no),
			("Change Dates", "In Hand", "In Hand", None),
		)
		self.assertIn("تماس تلفنی", row.note)
		self.assertIn("۱۴", row.note, "the dates are written in Jalali")
		cheque.undo_last_step()
		self.assertStored(cheque, due_date=getdate(add_days(nowdate(), 30)), agreement_date=None)

	def test_one_date_changes_without_the_other_and_the_agreement_can_be_removed(self):
		cheque = self.made(agreement_date=add_days(nowdate(), 40))
		cheque.run_step("change_dates", due_date=add_days(nowdate(), 35))
		self.assertStored(cheque, agreement_date=getdate(add_days(nowdate(), 40)))
		cheque.run_step("change_dates", agreement_date="")
		self.assertStored(cheque, due_date=getdate(add_days(nowdate(), 35)), agreement_date=None)
		self.refused(
			"same as before", lambda: cheque.run_step("change_dates", due_date=add_days(nowdate(), 35))
		)
		self.refused(
			"before the issue date", lambda: cheque.run_step("change_dates", due_date=add_days(nowdate(), -9))
		)
		self.refused(
			"agreement date cannot be before",
			lambda: cheque.run_step("change_dates", agreement_date=add_days(nowdate(), -9)),
		)

	def test_the_reports_expect_the_money_on_the_agreement_date(self):
		past = {"issue_date": add_days(nowdate(), -40), "due_date": add_days(nowdate(), -5)}
		agreed = self.made(agreement_date=add_days(nowdate(), 20), **past)
		late = self.made(agreement_date=add_days(nowdate(), -2), **past)
		rows = {row.name: row for row in reports.statement(frappe._dict(company=COMPANY))[1]}
		self.assertEqual((rows[agreed.name].overdue, rows[agreed.name].days_to_due), (0, 20))
		self.assertEqual((rows[late.name].overdue, rows[late.name].days_to_due), (1, -2))
		window = frappe._dict(
			company=COMPANY, from_date=add_days(nowdate(), 19), to_date=add_days(nowdate(), 21)
		)
		self.assertIn(agreed.name, {row.name for row in reports.statement(window)[1]})
		events = {
			e["name"]: e for e in reports.calendar_events(add_days(nowdate(), 19), add_days(nowdate(), 21))
		}
		self.assertEqual(events[agreed.name]["start"], getdate(add_days(nowdate(), 20)))
		self.assertNotIn(
			agreed.name, {e["name"] for e in reports.calendar_events(past["due_date"], past["due_date"])}
		)

	def test_a_guarantee_cheque_is_not_expected_money(self):
		def expected():
			data = reports.forecast(frappe._dict(company=COMPANY, from_date=nowdate()))[1]
			return sum(row["inflow"] for row in data)

		before = expected()
		cheque = self.made(issue_date=add_days(nowdate(), -40), due_date=add_days(nowdate(), -5))
		self.assertEqual(expected() - before, 1000)
		self.assertIsNone(cheque.run_step("change_nature")["voucher"])
		self.assertStored(cheque, nature="Guarantee", status="In Hand")
		self.assertHolds(notes_receivable=1000)
		self.assertEqual(expected() - before, 0)
		rows = {row.name: row for row in reports.statement(frappe._dict(company=COMPANY))[1]}
		self.assertEqual(rows[cheque.name].overdue, 0)
		self.refused("held as a guarantee", lambda: cheque.run_step("deposit"))
		self.assertNotIn("deposit", {row["step"] for row in cheque.available_steps()})
		cheque.run_step("change_nature")
		cheque.run_step("deposit")
		self.assertHolds(in_collection=1000)

	def test_a_step_is_not_dated_before_the_last_voucher(self):
		cheque = self.made("deposit")
		self.refused(
			"cannot be dated before", lambda: cheque.run_step("collect", posting_date=add_days(nowdate(), -1))
		)
		cheque.run_step("collect", posting_date=nowdate())

	def test_a_step_posts_the_stored_cheque_not_the_copy_it_was_sent(self):
		cheque = self.made()
		copy = frappe.get_doc(cheque.as_dict())
		copy.amount, copy.held_in = 9000, self.w.returned
		copy.run_step("deposit")
		self.assertHolds(in_collection=1000)

	def test_two_requests_do_not_toggle_a_detail_there_and_back(self):
		cheque = self.made(due_date=FAR)
		for step in ("change_term", "change_nature"):
			with self.subTest(step=step):
				stale = frappe.get_doc("Cheque", cheque.name)
				cheque.run_step(step)
				self.refused("moved it meanwhile", lambda stale=stale, step=step: stale.run_step(step))

	def test_a_cheque_leaves_the_account_it_was_put_in(self):
		"""Changing Cheque Settings later does not strand the cheques already posted."""
		cheque = self.made("deposit", "bounce")
		self.w.configure_optional()
		settings = frappe.get_doc("Cheque Settings")
		row = next(r for r in settings.accounts if r.company == COMPANY and r.role == "Returned Cheques")
		row.account = self.w.legal
		settings.save(ignore_permissions=True)
		cheque.run_step("give_back")
		self.assertHolds()

	def test_the_other_bank_is_debited_and_the_collecting_one_released(self):
		from rahparvaz.cheque.test_cheque_safety import TestChequeSafety

		second = TestChequeSafety.second_bank(self)
		cheque = self.made("deposit")
		first = cheque.own_bank_account
		voucher = cheque.run_step("collect", bank_account=second)["voucher"]
		banks = dict(
			frappe.get_all(
				"Journal Entry Account",
				filters={"parent": voucher},
				fields=["account", "bank_account"],
				as_list=True,
			)
		)
		self.assertEqual(banks[self.w.in_collection], first)
		self.assertHolds()
		cheque.undo_last_step()
		self.assertStored(cheque, own_bank_account=first)

	def test_an_amended_cheque_starts_its_life_again(self):
		cheque = self.made("deposit", "bounce", "legal_action")
		while cheque.live_steps():
			cheque.undo_last_step()
		cheque = frappe.get_doc("Cheque", cheque.name)
		cheque.cancel()
		# The form copies every field when it amends, the history included.
		amended = frappe.copy_doc(cheque, ignore_no_copy=True)
		amended.amended_from = cheque.name
		amended.docstatus = 0
		amended.insert(ignore_permissions=True)
		self.w.connect(amended)
		amended.submit()
		self.assertEqual(frappe.db.count("Cheque History", {"parent": amended.name}), 1)
		self.assertFalse(amended.live_steps())
		self.refused("no later step", amended.undo_last_step)
		amended.cancel()

	def test_the_form_is_offered_the_steps_of_the_table(self):
		cheque = self.made()
		self.assertEqual(
			{row["step"] for row in cheque.available_steps()},
			{"deposit", "endorse", "give_back", "change_term", "change_dates", "change_nature"},
		)
		self.w.configure()
		self.assertNotIn("change_term", {row["step"] for row in cheque.available_steps()})

	def test_the_fields_offer_what_the_code_uses(self):
		def options(doctype, fieldname):
			return [o for o in frappe.get_meta(doctype).get_field(fieldname).options.split("\n") if o]

		statuses = {
			status for step in rules.STEPS.values() for status in (*step.starts, step.goes_to) if status
		}
		self.assertEqual(set(options("Cheque", "status")), {*statuses, "Cancelled"})
		for fieldname in ("from_status", "to_status"):
			self.assertEqual(options("Cheque History", fieldname), options("Cheque", "status"))
		self.assertEqual(options("Cheque History", "step"), [step.label for step in rules.STEPS.values()])
		self.assertEqual(options("Cheque Settings Account", "role"), list(rules.ROLE_ACCOUNT_TYPES))
		for fieldname in ("term", "nature", "held_in", "endorsed_to", "legal_route", "agreement_date"):
			self.assertFalse(frappe.get_meta("Cheque").get_field(fieldname).allow_on_submit, fieldname)


class TestTerm(LifecycleCase):
	def test_the_term_comes_from_the_dates_when_it_is_left_empty(self):
		limit = add_months(nowdate(), 12)
		for due, term, account in (
			(limit, "Short-Term", self.w.notes_receivable),
			(add_days(limit, 1), "Long-Term", self.w.long_receivable),
		):
			with self.subTest(due=due):
				self.assertStored(self.made(due_date=due), term=term, held_in=account)
		self.assertStored(
			self.made(due_date=FAR, term="Short-Term"), term="Short-Term", held_in=self.w.notes_receivable
		)
		self.assertStored(self.made(agreement_date=FAR), term="Long-Term", held_in=self.w.long_receivable)

	def test_a_company_without_the_account_keeps_every_cheque_current(self):
		self.w.configure()
		self.assertStored(self.made(due_date=FAR), term="Short-Term", held_in=self.w.notes_receivable)
		asked = self.w.cheque(due_date=FAR, term="Long-Term")
		self.refused("Long-Term Notes Receivable", asked.submit)

	def test_a_long_term_cheque_stays_in_the_long_term_accounts(self):
		cheque = self.made(due_date=FAR)
		self.assertHolds(long_receivable=1000)
		cheque.run_step("deposit")
		self.assertHolds(long_collection=1000)
		cheque.run_step("withdraw")
		self.assertHolds(long_receivable=1000)
		cheque.run_step("change_term")
		self.assertHolds(notes_receivable=1000)
		self.assertStored(cheque, term="Short-Term")
		cheque.undo_last_step()
		self.assertHolds(long_receivable=1000)
		self.assertStored(cheque, term="Long-Term")
		cheque.run_step("deposit")
		cheque.run_step("bounce")
		self.assertHolds(returned=1000)
		self.assertStored(cheque, term="Short-Term")

	def test_an_issued_long_term_cheque(self):
		cheque = self.made(kind="Issued", due_date=FAR)
		self.assertHolds(long_payable=-1000)
		cheque.run_step("change_term")
		self.assertHolds(notes_payable=-1000)
		cheque.undo_last_step()
		cheque.run_step("clear")
		self.assertHolds()

	def test_without_a_long_collection_account_the_term_changes_without_a_voucher(self):
		self.w.configure_optional(skip=("Long-Term Notes In Collection",))
		cheque = self.made("deposit", due_date=FAR)
		self.assertHolds(in_collection=1000)
		self.assertIsNone(cheque.run_step("change_term")["voucher"])
		self.assertHolds(in_collection=1000)

	def test_the_reporting_date_moves_the_ones_that_became_current(self):
		from erpnext.accounts.utils import get_fiscal_year

		# Received eight months ago for a day fifteen months after that: long-term then, seven months away now.
		then = add_months(nowdate(), -8)
		old = {"issue_date": then, "transaction_date": then, "due_date": add_months(then, 15)}
		if not get_fiscal_year(then, company=COMPANY, raise_on_missing=False):
			self.skipTest("the test company has no fiscal year eight months ago")
		turned, moved, far = (
			self.made(**old),
			self.made(**old),
			self.made(**{**old, "due_date": add_months(nowdate(), 14)}),
		)
		moved.run_step("deposit", posting_date=nowdate())
		as_on = add_days(nowdate(), -1)
		found = {row.name: row.moved_on for row in terms.due_for_current(COMPANY, as_on)}
		self.assertEqual(found, {turned.name: None, moved.name: getdate(nowdate())})
		self.assertNotIn(far.name, found)
		self.assertEqual(
			terms.due_for_current(COMPANY, then),
			[],
			"on the day it was received it was more than a year away",
		)
		with patch("rahparvaz.year_end.closing.year_dates", return_value=(then, getdate(as_on), nowdate())):
			self.assertEqual(len(terms.year_end_problems(frappe._dict(company=COMPANY))), 1)
			frappe.set_user("Guest")
			try:
				# The year end asks about the company, not about what its user may see.
				self.assertEqual(len(terms.year_end_problems(frappe._dict(company=COMPANY))), 1)
			finally:
				frappe.set_user("Administrator")
			self.assertEqual(terms.move_to_current(COMPANY, as_on), {"moved": 1, "left": [moved.name]})
			self.assertEqual(terms.year_end_problems(frappe._dict(company=COMPANY)), [])
		self.assertStored(turned, term="Short-Term", held_in=self.w.notes_receivable)
		self.assertEqual(turned.reload().last_voucher_date(), getdate(as_on))
		self.assertHolds(notes_receivable=1000, long_collection=1000, long_receivable=1000)


class TestAround(LifecycleCase):
	def test_the_opening_sheet_takes_the_new_details(self):
		header = ["نوع", "شماره چک", "مبلغ", "تاریخ سررسید", "طرف حساب", "وضعیت", "مدت", "تاریخ توافق"]
		customer = self.w.masters["customer"]
		rows = [
			["دریافتنی", "1", 10, "1405/12/01", customer, "برگشت‌خورده", "", ""],
			["دریافتنی", "2", 20, "1407/12/01", customer, "نزد صندوق", "بلندمدت", "1407/12/15"],
			["دریافتنی", "3", 30, "1405/01/20", customer, "در اقدام حقوقی", "کوتاه‌مدت", ""],
			["دریافتنی", "4", 40, "1405/12/01", customer, "نزد صندوق", "گاهی", ""],
		]
		result = opening.import_open_cheques(COMPANY, [header, *rows[:3]], dry_run=False)
		self.assertEqual(result["errors"], [])
		stored = [
			frappe.db.get_value("Cheque", row["cheque"], ["status", "term", "held_in", "agreement_date"])
			for row in result["cheques"]
		]
		self.assertEqual(
			[row[:3] for row in stored],
			[
				("Returned", "Short-Term", self.w.returned),
				("In Hand", "Long-Term", self.w.long_receivable),
				("In Legal Action", "Short-Term", self.w.legal),
			],
		)
		self.assertTrue(stored[1][3] and not stored[0][3])
		self.assertEqual([e["row"] for e in opening.prepare(COMPANY, [header, rows[3]])["errors"]], [2])

	def test_an_opening_cheque_leaves_the_account_it_opened_in(self):
		cheque = self.w.cheque(opening_balance=1, status="In Legal Action", connect=True)
		cheque.submit()
		self.assertHolds()
		cheque.run_step("write_off")
		self.assertHolds(legal=-1000, lost=1000)
		cheque.undo_last_step()
		frappe.get_doc("Cheque", cheque.name).cancel()

	def test_the_person_card_lists_open_cheques_only(self):
		customer, supplier = self.w.masters["customer"], self.w.masters["supplier"]
		legal = self.made("deposit", "bounce", "legal_action")
		lost = self.made("deposit", "bounce", "write_off")
		back = self.made("return_issued", kind="Issued")
		shown = {
			row["reference"]
			for row in card.cheque_rows(COMPANY, {("Customer", customer), ("Supplier", supplier)}, nowdate())
		}
		self.assertIn(legal.name, shown)
		self.assertFalse(
			{lost.name, back.name} & shown, "a lost cheque and an issued one that came back are closed"
		)

	def test_the_readiness_check_does_not_ask_for_the_optional_accounts(self):
		from rahparvaz.accounting.charts import readiness

		def rows():
			return {row["requirement"]: row for row in readiness._cheque_rows(COMPANY)}

		self.assertEqual({row["status"] for row in rows().values()}, {readiness.OK})
		self.w.configure()
		self.made(due_date=FAR)
		found = rows()
		for role in rules.OPTIONAL_ROLES:
			self.assertEqual(found[role]["status"], readiness.NOT_NEEDED, role)
		self.assertIn("1", found["Long-Term Notes Receivable"]["note"])

	def test_the_patch_fills_cheques_from_before(self):
		held, sent, back = (
			self.made("deposit"),
			self.made("endorse"),
			self.made("return_issued", kind="Issued"),
		)
		blank = dict.fromkeys(("term", "nature", "held_in", "endorsed_to"))
		for cheque in (held, sent, back):
			frappe.db.set_value("Cheque", cheque.name, blank)
			frappe.db.set_value(
				"Cheque History", {"parent": cheque.name}, {"step": None, "previous_values": None}
			)
		fill_cheque_details.execute()
		self.assertStored(
			held, term="Short-Term", nature="Normal", held_in=self.w.in_collection, endorsed_to=None
		)
		self.assertStored(sent, held_in=None, endorsed_to=self.w.masters["supplier"])
		self.assertStored(back, held_in=None, endorsed_to=None)
		# A step taken before the patch still undoes: the account follows the status.
		sent.reload().undo_last_step()
		self.assertStored(sent, status="In Hand", endorsed_to=None)
		sent.run_step("deposit")
		self.assertHolds(in_collection=2000)

	def test_the_holding_account_follows_settings_only_when_it_is_not_stored(self):
		cheque = frappe._dict(company=COMPANY, status="Returned", term="Short-Term")
		self.assertEqual(vouchers.holding_account(cheque), self.w.returned)
		self.assertEqual(vouchers.holding_account(frappe._dict(cheque, held_in="X")), "X")
