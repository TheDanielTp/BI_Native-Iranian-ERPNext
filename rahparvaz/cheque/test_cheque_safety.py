"""M-15 and the review's R-58 to R-60: a cheque's step holds a lock, accounts in another currency are refused, its vouchers
are undone through the cheque only, giving it back reopens the invoices it settled, undoing a step puts the bank back, an
invoice cannot be allocated more than it owes, and one overdue rule serves the report and the list.

Run with ``bench --site <site> run-tests --module rahparvaz.cheque.test_cheque_safety``; everything is rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, nowdate

from rahparvaz.cheque import reports
from rahparvaz.cheque.test_cheque import ChequeWorld
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _leaf


class TestChequeSafety(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.w = ChequeWorld()

	def setUp(self):
		frappe.db.savepoint("cheque_safety")

	def tearDown(self):
		frappe.db.rollback(save_point="cheque_safety")

	def received(self, amount=1000, invoices=(), **extra):
		cheque = self.w.cheque(amount=amount, invoices=invoices, **extra)
		cheque.submit()
		return cheque

	def party_rows(self, voucher, party):
		return [
			(row.reference_name or None, flt(row.debit), flt(row.credit))
			for row in frappe.get_all(
				"Journal Entry Account",
				filters={"parent": voucher, "party": party},
				fields=["reference_name", "debit", "credit"],
				order_by="idx",
			)
		]

	def test_a_step_from_a_stale_copy_is_refused(self):
		cheque = self.received()
		stale = frappe.get_doc("Cheque", cheque.name)
		cheque.run_step("deposit")
		with self.assertRaisesRegex(frappe.ValidationError, "moved it meanwhile"):
			stale.run_step("deposit")
		self.assertEqual(len(cheque.live_steps()), 1, "one deposit, not two")

	def test_a_steps_voucher_is_undone_through_the_cheque_only(self):
		cheque = self.received()
		voucher = cheque.run_step("deposit")["voucher"]
		with self.assertRaisesRegex(frappe.ValidationError, "undo the step on the cheque"):
			frappe.get_doc("Journal Entry", voucher).cancel()
		with self.assertRaisesRegex(frappe.ValidationError, "undo the step on the cheque"):
			frappe.get_doc("Payment Entry", cheque.opening_voucher).cancel()
		cheque.reload()
		self.assertEqual(cheque.undo_last_step()["status"], "In Hand")
		self.assertEqual(frappe.db.get_value("Journal Entry", voucher, "docstatus"), 2)
		# Undone, the cheque can be cancelled, and its own receipt with it.
		frappe.get_doc("Cheque", cheque.name).cancel()
		self.assertEqual(frappe.db.get_value("Payment Entry", cheque.opening_voucher, "docstatus"), 2)

	def test_giving_a_cheque_back_reopens_the_invoices_it_settled(self):
		invoice = self.w.sales_invoice(rate=600)
		invoice.submit()
		cheque = self.received(1000, [("Sales Invoice", invoice.name, 600)])
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount")), 0)
		voucher = cheque.run_step("give_back")["voucher"]
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount")), 600)
		self.assertEqual(self.party_rows(voucher, cheque.party), [(invoice.name, 600, 0), (None, 400, 0)])

	def test_an_issued_cheque_that_comes_back_reopens_the_purchase_invoice(self):
		invoice = self.w.purchase_invoice(rate=800)
		invoice.submit()
		cheque = self.w.cheque("Issued", amount=800, invoices=[("Purchase Invoice", invoice.name, 800)])
		cheque.submit()
		self.assertEqual(flt(frappe.db.get_value("Purchase Invoice", invoice.name, "outstanding_amount")), 0)
		voucher = cheque.run_step("return_issued")["voucher"]
		self.assertEqual(
			flt(frappe.db.get_value("Purchase Invoice", invoice.name, "outstanding_amount")), 800
		)
		self.assertEqual(self.party_rows(voucher, cheque.party), [(invoice.name, 0, 800)])

	def test_undoing_a_step_puts_the_bank_back(self):
		second = self.second_bank()
		cheque = self.received()
		first = cheque.own_bank_account
		cheque.run_step("deposit", bank_account=second)
		self.assertEqual(frappe.db.get_value("Cheque", cheque.name, "own_bank_account"), second)
		cheque.undo_last_step()
		self.assertEqual(frappe.db.get_value("Cheque", cheque.name, "own_bank_account"), first)

	def test_accounts_in_another_currency_are_refused(self):
		parent = frappe.db.get_value("Account", self.w.notes_receivable, "parent_account")
		dollars = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"company": COMPANY,
					"account_name": "Zz Dollar Notes",
					"parent_account": parent,
					"account_currency": "USD",
					"is_group": 0,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		frappe.db.set_value(
			"Cheque Settings Account",
			{"parent": "Cheque Settings", "company": COMPANY, "role": "Notes Receivable"},
			"account",
			dollars,
		)
		cheque = self.w.cheque()
		with self.assertRaisesRegex(frappe.ValidationError, "Cheques are kept in"):
			cheque.submit()

	def test_an_invoice_is_not_allocated_more_than_it_owes(self):
		invoice = self.w.sales_invoice(rate=500)
		invoice.submit()
		self.received(500, [("Sales Invoice", invoice.name, 500)])
		with self.assertRaisesRegex(frappe.ValidationError, "outstanding"):
			self.w.cheque(amount=100, invoices=[("Sales Invoice", invoice.name, 100)])

	def test_overdue_follows_the_cheque_type(self):
		past = {"issue_date": add_days(nowdate(), -40), "due_date": add_days(nowdate(), -5)}
		bounced = self.received(**past)
		bounced.run_step("deposit")
		bounced.run_step("bounce")
		issued = self.w.cheque("Issued", amount=300, **past)
		issued.submit()
		issued.run_step("return_issued")
		rows = {row["name"]: row for row in reports.statement(frappe._dict(company=COMPANY))[1]}
		self.assertEqual(rows[bounced.name]["overdue"], 1, "a returned received cheque is still to be cashed")
		self.assertEqual(rows[issued.name]["overdue"], 0, "an issued cheque that came back is closed")

	def second_bank(self):
		parent = frappe.db.get_value("Account", self.w.bank_ledger, "parent_account")
		ledger = self.w._account(
			"Zz Cheque Bank 2", parent, {1: (1, [(self.w.bank_group.name, "All Leaves", [])])}, "Bank"
		)
		bank = (
			frappe.get_doc(
				{
					"doctype": "Bank Account",
					"account_name": "Zz Cheque Bank Account 2",
					"bank": "Zz Cheque Bank",
					"account": ledger,
					"is_company_account": 1,
					"company": COMPANY,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		leaf = _leaf(COMPANY, self.w.bank_group.name, "2", "zz cheque bank 2")
		leaf.append("references", {"reference_doctype": "Bank Account", "reference_name": bank})
		leaf.save(ignore_permissions=True)
		return bank
