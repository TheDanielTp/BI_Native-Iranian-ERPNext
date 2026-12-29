"""H-8 (the review's R-30 and R-31): a row of a submitted voucher moved to another cost center takes that cost center's
Tafsili, on Sales and Purchase Invoices as on Journal Entries, before ERPNext reposts the ledger from it; a save that
changes no row's context leaves every row alone. A row moved to an allocated cost center posts to its parts (T-12), and
one moved to an account that does not take its Tafsili keeps none (T-13).

Run with ``bench --site <site> run-tests --module rahparvaz.tafsili.test_after_submit``; everything is rolled back.
ERPNext reposts in the foreground in tests.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, nowdate

from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili import stages
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _group, _leaf
from rahparvaz.tafsili.test_matrix import World
from rahparvaz.tafsili.test_stages import _cost_centers


def allow_reposts():
	"""ERPNext reposts a voucher edited after submit only for the doctypes that Accounts Settings lists."""
	settings = frappe.get_doc("Accounts Settings")
	field = next(
		df.fieldname for df in settings.meta.get_table_fields() if df.options == "Repost Allowed Types"
	)
	listed = {row.document_type for row in settings.get(field)}
	for doctype in ("Sales Invoice", "Purchase Invoice", "Journal Entry"):
		if doctype not in listed:
			settings.append(field, {"document_type": doctype})
	settings.save()


class TestAfterSubmitRecompute(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.world = World()
		cls.other, cls.pool, *parts = _cost_centers(4)
		cls.other_leaf = cls.world._connect_center(cls.other, "other")
		allow_reposts()
		# The pool has no Tafsili account of its own: ERPNext splits it 60/40 between two cost centers that have one.
		cls.parts = [(center, cls.world._connect_center(center, f"part {center}")) for center in parts]
		frappe.get_doc(
			{
				"doctype": "Cost Center Allocation",
				"company": COMPANY,
				"main_cost_center": cls.pool,
				"valid_from": nowdate(),
				"allocation_percentages": [
					{"cost_center": center, "percentage": share}
					for center, share in zip(parts, (60, 40), strict=True)
				],
			}
		).insert().submit()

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

	def split(self, voucher_type, name, account):
		rows = frappe.get_all(
			"GL Entry",
			filters={
				"voucher_type": voucher_type,
				"voucher_no": name,
				"account": account,
				"is_cancelled": 0,
			},
			fields=["cost_center", "tafsili_1", "debit", "credit"],
		)
		return {(row.cost_center, row.tafsili_1): abs(flt(row.debit - row.credit)) for row in rows}

	def test_a_row_moved_to_an_allocated_cost_center(self):
		w = self.world
		vouchers = (
			(w.sales_invoice(rate=1000), "items", w.income),
			(w.purchase_invoice(rate=1000), "items", w.expense),
			(
				w.journal_entry(
					[
						{"account": w.expense, "debit_in_account_currency": 1000, "cost_center": w.center},
						{"account": w.cash, "credit_in_account_currency": 1000},
					]
				),
				"accounts",
				w.expense,
			),
		)
		for voucher, table, account in vouchers:
			with self.subTest(voucher.doctype):
				voucher.submit()
				edited = frappe.get_doc(voucher.doctype, voucher.name)
				edited.get(table)[0].cost_center = self.pool
				edited.save()
				self.assertEqual(
					self.split(voucher.doctype, voucher.name, account),
					dict(zip(self.parts, (600, 400), strict=True)),
				)

	def test_a_tax_row_moved_to_an_account_without_layers(self):
		w = self.world
		parent = frappe.db.get_value("Account", w.expense, "parent_account")
		layered = w._account(
			"Zz After Tax", parent, {1: (1, [(w.costs.name, rules.ALL, [])])}, account_type="Tax"
		)
		plain = w._account("Zz After Tax Plain", parent, {}, account_type="Tax")
		tax = {"charge_type": "On Net Total", "account_head": layered, "rate": 10, "description": "tax"}
		invoice = w.sales_invoice(rate=1000, taxes=[{**tax, "cost_center": w.center}])
		invoice.submit()
		row = invoice.taxes[0].name
		self.assertEqual(frappe.db.get_value("Sales Taxes and Charges", row, "tafsili_1"), w.center_leaf)
		edited = frappe.get_doc("Sales Invoice", invoice.name)
		edited.taxes[0].account_head = plain
		edited.save()
		self.assertEqual(self.ledger("Sales Invoice", invoice.name, plain), [(w.center, None)])
		self.assertEqual(
			frappe.db.get_value("Sales Taxes and Charges", row, ["tafsili_1", "tafsili_auto"]), (None, 0)
		)

	def test_a_typed_leaf_the_new_account_does_not_take(self):
		w = self.world
		parent = frappe.db.get_value("Account", w.expense, "parent_account")
		groups = [_group(COMPANY, code, f"typed {code}") for code in ("9861", "9862")]
		typed = _leaf(COMPANY, groups[0].name, "1", "typed leaf").name
		left, optional, mandatory = (
			w._account(
				f"Zz Typed {name}", parent, {1: (must, [(group.name, rules.ALL, [])])}, account_type="Tax"
			)
			for name, must, group in (
				("Left", 0, groups[0]),
				("Optional", 0, groups[1]),
				("Mandatory", 1, groups[1]),
			)
		)
		tax = {"charge_type": "On Net Total", "rate": 10, "description": "tax", "cost_center": w.center}
		invoice = w.sales_invoice(rate=1000, taxes=[{**tax, "account_head": left, "tafsili_1": typed}])
		invoice.submit()
		self.assertEqual(self.ledger("Sales Invoice", invoice.name, left), [(w.center, typed)])
		edited = frappe.get_doc("Sales Invoice", invoice.name)
		edited.taxes[0].account_head = mandatory
		with self.assertRaises(frappe.ValidationError):
			edited.save()
		edited = frappe.get_doc("Sales Invoice", invoice.name)
		edited.taxes[0].account_head = optional
		edited.save()
		self.assertEqual(
			[(center, leaf or None) for center, leaf in self.ledger("Sales Invoice", invoice.name, optional)],
			[(w.center, None)],
		)
		self.assertFalse(frappe.db.get_value("Sales Taxes and Charges", edited.taxes[0].name, "tafsili_1"))

	def test_a_save_that_moves_no_row_recomputes_nothing(self):
		invoice = self.world.sales_invoice()
		invoice.submit()
		edited = frappe.get_doc("Sales Invoice", invoice.name)
		edited.po_no = "PO-1"
		with patch.object(stages.completion, "complete_row", side_effect=AssertionError("recomputed")):
			edited.save()
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice.name, "po_no"), "PO-1")
