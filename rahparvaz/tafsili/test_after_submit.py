"""H-8 (the review's R-30 and R-31): a row of a submitted voucher moved to another cost center takes that cost center's
Tafsili, on Sales and Purchase Invoices as on Journal Entries, before ERPNext reposts the ledger from it; a save that
changes no row's context leaves every row alone.

Run with ``bench --site <site> run-tests --module rahparvaz.tafsili.test_after_submit``; everything is rolled back.
ERPNext reposts in the foreground in tests.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from rahparvaz.tafsili import stages
from rahparvaz.tafsili.test_matrix import World
from rahparvaz.tafsili.test_stages import _cost_centers


class TestAfterSubmitRecompute(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.world = World()
		cls.other = _cost_centers(1)[0]
		cls.other_leaf = cls.world._connect_center(cls.other, "other")

	def tearDown(self):
		frappe.flags.through_repost_accounting_ledger = False  # ERPNext never clears it
		super().tearDown()

	def ledger(self, voucher_type, name, account):
		return [
			(row.cost_center, row.tafsili_1)
			for row in frappe.get_all(
				"GL Entry",
				filters={
					"voucher_type": voucher_type,
					"voucher_no": name,
					"account": account,
					"is_cancelled": 0,
				},
				fields=["cost_center", "tafsili_1"],
			)
		]

	def move_item(self, voucher):
		voucher.submit()
		edited = frappe.get_doc(voucher.doctype, voucher.name)
		edited.items[0].cost_center = self.other
		edited.save()
		return edited

	def test_a_sales_invoice_item(self):
		invoice = self.move_item(self.world.sales_invoice())
		self.assertEqual(
			frappe.db.get_value("Sales Invoice Item", invoice.items[0].name, "tafsili_1"), self.other_leaf
		)
		self.assertEqual(
			self.ledger("Sales Invoice", invoice.name, self.world.income), [(self.other, self.other_leaf)]
		)

	def test_a_purchase_invoice_item(self):
		invoice = self.move_item(self.world.purchase_invoice())
		self.assertEqual(
			frappe.db.get_value("Purchase Invoice Item", invoice.items[0].name, "tafsili_1"), self.other_leaf
		)
		self.assertEqual(
			self.ledger("Purchase Invoice", invoice.name, self.world.expense), [(self.other, self.other_leaf)]
		)

	def test_a_save_that_moves_no_row_recomputes_nothing(self):
		invoice = self.world.sales_invoice()
		invoice.submit()
		edited = frappe.get_doc("Sales Invoice", invoice.name)
		edited.po_no = "PO-1"
		with patch.object(stages.completion, "complete_row", side_effect=AssertionError("recomputed")):
			edited.save()
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice.name, "po_no"), "PO-1")
