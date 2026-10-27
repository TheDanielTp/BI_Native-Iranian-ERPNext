"""Checks for Tafsili on Purchase Invoice rows (slice E1): item and tax rows store their layers, typed values are kept, repost,
correction, return and cancellation.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_purchase_invoice.run_all``. Every check runs in a savepoint in the
test company.
"""

import frappe
from frappe.utils import nowdate

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers
from rahparvaz.tafsili.test_matrix import World, assert_zero, ledger


def run_all():
	results = {}
	for check in (
		run_item_row_check,
		run_typed_row_check,
		run_tax_row_check,
		run_repost_correction_return_check,
	):
		results[check.__name__] = check()
	return results


class InvoiceWorld(World):
	"""The matrix world plus a manual group of two leaves on a second expense account (nothing can derive them)."""

	def __init__(self):
		super().__init__()
		self.projects = _group(COMPANY, "9681", "invoice projects")
		self.leaf_a = _leaf(COMPANY, self.projects.name, "1", "project a").name
		self.leaf_b = _leaf(COMPANY, self.projects.name, "2", "project b").name
		parent = frappe.db.get_value("Account", _account_by_number("510101"), "parent_account")
		self.manual_expense = self._account(
			"Zz Manual Expense", parent, {1: (1, [(self.projects.name, rules.ALL, [])])}
		)
		self.tax_account = self._account(
			"Zz Purchase Tax",
			frappe.db.get_value("Account", _account_by_number("210101"), "parent_account"),
			{1: (1, [(self.projects.name, rules.ALL, [])])},
			account_type="Tax",
		)
		self.layered += [self.manual_expense, self.tax_account]

	def invoice(self, items, taxes=(), **extra):
		masters = self.masters
		doc = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": COMPANY,
				"supplier": masters["supplier"],
				"credit_to": self.payable,
				"cost_center": self.center,
				"currency": "IRR",
				"conversion_rate": 1,
				"posting_date": nowdate(),
				"due_date": nowdate(),
				"bill_no": f"ZZ-{frappe.generate_hash(length=6)}",
				"bill_date": nowdate(),
				"items": [
					{
						"item_code": masters["service_item"],
						"qty": 1,
						"rate": rate,
						"warehouse": masters["warehouse"],
						"expense_account": account,
						"cost_center": self.center,
						**cells,
					}
					for account, rate, cells in items
				],
				"taxes": [
					{
						"charge_type": "Actual",
						"account_head": account,
						"description": "zz tax",
						"tax_amount": amount,
						"cost_center": self.center,
						**cells,
					}
					for account, amount, cells in taxes
				],
				**extra,
			}
		)
		return doc.insert(ignore_permissions=True)


def rows_by_account(world, voucher):
	return {account: (t1, t2) for account, t1, t2, _debit, _credit in ledger("Purchase Invoice", voucher)}


@_isolated
def run_item_row_check():
	w = InvoiceWorld()
	invoice = w.invoice([(w.expense, 500, {})])
	row = invoice.items[0]
	assert row.tafsili_1 == w.center_leaf and row.tafsili_auto == 1, (
		"the item row derives its cost center's Tafsili account and says so"
	)
	assert invoice.payable_tafsili_1 == w.leaves["supplier"]
	invoice.submit()
	posted = rows_by_account(w, invoice.name)
	assert posted[w.expense][0] == w.center_leaf and posted[w.payable][0] == w.leaves["supplier"], posted
	invoice.cancel()
	assert_zero([("Purchase Invoice", invoice.name)], w.layered, "cancelled purchase invoice")
	return "ok"


@_isolated
def run_typed_row_check():
	w = InvoiceWorld()
	# Nothing can derive the project of this account: without a typed value the invoice is refused, naming the row.
	message = _expect_error(lambda: w.invoice([(w.manual_expense, 100, {})]), "nothing can fill")
	assert message.startswith("Item row 1"), message
	invoice = w.invoice([(w.manual_expense, 100, {"tafsili_1": w.leaf_a}), (w.expense, 50, {})])
	assert invoice.items[0].tafsili_1 == w.leaf_a and not invoice.items[0].tafsili_auto, (
		"a typed cell stays typed"
	)
	assert invoice.items[1].tafsili_1 == w.center_leaf and invoice.items[1].tafsili_auto == 1
	invoice.submit()
	posted = {(account, t1) for account, t1, _t2, _d, _c in ledger("Purchase Invoice", invoice.name)}
	assert (w.manual_expense, w.leaf_a) in posted and (w.expense, w.center_leaf) in posted, posted
	# A typed leaf that contradicts the row's cost center is refused.
	_expect_error(lambda: w.invoice([(w.expense, 10, {"tafsili_1": w.leaf_a})]), "")
	# A copy keeps the typed cell and recomputes the derived one.
	copy = frappe.copy_doc(frappe.get_doc("Purchase Invoice", invoice.name))
	copy.bill_no = "ZZ-COPY"
	copy.insert(ignore_permissions=True)
	assert copy.items[0].tafsili_1 == w.leaf_a and copy.items[1].tafsili_1 == w.center_leaf
	return "ok"


@_isolated
def run_tax_row_check():
	w = InvoiceWorld()
	invoice = w.invoice([(w.expense, 400, {})], taxes=[(w.tax_account, 36, {"tafsili_1": w.leaf_b})])
	assert invoice.taxes[0].tafsili_1 == w.leaf_b and not invoice.taxes[0].tafsili_auto
	invoice.submit()
	posted = {account: t1 for account, t1, _t2, _d, _c in ledger("Purchase Invoice", invoice.name)}
	assert posted[w.tax_account] == w.leaf_b, posted
	message = _expect_error(
		lambda: w.invoice([(w.expense, 400, {})], taxes=[(w.tax_account, 36, {})]), "nothing can fill"
	)
	assert message.startswith("Tax row 1"), message
	return "ok"


@_isolated
def run_repost_correction_return_check():
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	w = InvoiceWorld()
	invoice = w.invoice([(w.manual_expense, 100, {"tafsili_1": w.leaf_a})])
	invoice.submit()
	before = ledger("Purchase Invoice", invoice.name)

	def repost():
		doc = frappe.get_doc(
			{
				"doctype": "Repost Accounting Ledger",
				"company": COMPANY,
				"delete_cancelled_entries": 1,
				"vouchers": [{"voucher_type": "Purchase Invoice", "voucher_no": invoice.name}],
			}
		).insert(ignore_permissions=True)
		in_test = frappe.in_test
		frappe.in_test = True
		try:
			doc.submit()
		finally:
			frappe.in_test = in_test
			frappe.flags.through_repost_accounting_ledger = False

	repost()
	assert ledger("Purchase Invoice", invoice.name) == before, (
		"a repost keeps the typed row value (it is stored on the row)"
	)
	fix = frappe.get_doc(
		{
			"doctype": "Tafsili Correction",
			"company": COMPANY,
			"correction_type": "Replace",
			"posting_date": nowdate(),
			"reason": "wrong project",
			"from_leaf": w.leaf_a,
			"to_leaf": w.leaf_b,
		}
	).insert(ignore_permissions=True)
	assert fix.build_preview()["lines"] >= 1
	fix.submit()
	assert frappe.db.get_value("Purchase Invoice Item", invoice.items[0].name, "tafsili_1") == w.leaf_b, (
		"the correction updates the row"
	)
	assert {account: t1 for account, t1, _t2, _d, _c in ledger("Purchase Invoice", invoice.name)}[
		w.manual_expense
	] == w.leaf_b
	corrected = ledger("Purchase Invoice", invoice.name)
	repost()
	assert ledger("Purchase Invoice", invoice.name) == corrected, "a repost keeps the correction"
	note = make_return_doc("Purchase Invoice", invoice.name)
	note.insert(ignore_permissions=True)
	note.submit()
	assert_zero(
		[("Purchase Invoice", invoice.name), ("Purchase Invoice", note.name)],
		[w.manual_expense],
		"invoice and debit note",
	)
	return "ok"
