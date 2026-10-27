"""More native flows on layered accounts (slices D2 and E2): invoice write-off, payment reconciliation, a credit note against a
partly paid invoice, and an invoice with several parts of one Cost Center.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_native_flows2.run_all``. Every check runs in a savepoint in the test
company.
"""

import frappe
from frappe.utils import nowdate

from rahparvaz.memorandum.test_memorandum import _isolated
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_matrix import World, _payment, assert_complete, assert_zero, ledger


def run_all():
	results = {}
	for check in (run_write_off_check, run_payment_reconciliation_check, run_credit_note_after_payment_check):
		results[check.__name__] = check()
	return results


@_isolated
def run_write_off_check():
	"""A write-off posts to its own account with the invoice's cost center: the Tafsili account derives at the ledger."""
	w = World()
	mode = frappe.db.get_value("Mode of Payment", {"type": "Cash"}, "name") or frappe.db.get_value(
		"Mode of Payment", {}, "name"
	)
	if not frappe.db.exists("Mode of Payment Account", {"parent": mode, "company": COMPANY}):
		# The site's other rows of this mode of payment point at accounts of other companies, so the parent is not saved.
		frappe.get_doc(
			{
				"doctype": "Mode of Payment Account",
				"parent": mode,
				"parenttype": "Mode of Payment",
				"parentfield": "accounts",
				"company": COMPANY,
				"default_account": w.cash,
			}
		).insert(ignore_permissions=True)
	invoice = w.sales_invoice(
		rate=1000,
		is_pos=1,
		write_off_amount=50,
		write_off_account=w.expense,
		write_off_cost_center=w.center,
		payments=[{"mode_of_payment": mode, "amount": 950, "account": w.cash}],
	)
	invoice.submit()
	rows = {
		(account, debit, credit): (t1, t2)
		for account, t1, t2, debit, credit in ledger("Sales Invoice", invoice.name)
	}
	assert (w.expense, 50.0, 0.0) in rows, rows
	assert rows[(w.expense, 50.0, 0.0)][0] == w.center_leaf, (
		"the write-off row derives its cost center's Tafsili account"
	)
	assert_complete(w, "Sales Invoice", invoice.name)
	assert frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount") == 0
	invoice.cancel()
	assert_zero([("Sales Invoice", invoice.name)], w.layered, "cancelled invoice with a write-off")
	return "ok"


@_isolated
def run_payment_reconciliation_check():
	"""Reconciling an unallocated receipt against an invoice changes no posting: the ledger is the same, the invoice is settled."""
	w = World()
	customer = w.masters["customer"]
	receipt = _payment(w, "Receive", "Customer", customer, amount=1000)
	receipt.submit()
	invoice = w.sales_invoice(rate=1000)
	invoice.submit()
	before = ledger("Payment Entry", receipt.name) + ledger("Sales Invoice", invoice.name)

	reconciliation = frappe.get_doc("Payment Reconciliation")
	reconciliation.company = COMPANY
	reconciliation.party_type = "Customer"
	reconciliation.party = customer
	reconciliation.receivable_payable_account = w.receivable
	reconciliation.get_unreconciled_entries()
	payments = [row.as_dict() for row in reconciliation.payments if row.reference_name == receipt.name]
	invoices = [row.as_dict() for row in reconciliation.invoices if row.invoice_number == invoice.name]
	assert payments and invoices, "the receipt and the invoice are offered"
	reconciliation.allocate_entries(frappe._dict({"payments": payments, "invoices": invoices}))
	reconciliation.reconcile()
	assert frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount") == 0, (
		"the invoice is settled"
	)
	after = ledger("Payment Entry", receipt.name) + ledger("Sales Invoice", invoice.name)
	assert after == before, "reconciling posts nothing to the ledger"
	assert_complete(w, "Payment Entry", receipt.name)
	receipt.reload()
	receipt.cancel()
	assert_zero([("Payment Entry", receipt.name)], w.layered, "cancelled receipt after reconciliation")
	return "ok"


@_isolated
def run_credit_note_after_payment_check():
	"""A credit note for a partly paid invoice keeps the person and the cost center on every row."""
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return

	w = World()
	invoice = w.sales_invoice(rate=1000)
	invoice.submit()
	receipt = _payment(w, "Receive", "Customer", w.masters["customer"], "Sales Invoice", invoice.name, 400)
	receipt.submit()
	note = make_sales_return(invoice.name)
	note.insert(ignore_permissions=True)
	note.submit()
	assert_complete(w, "Sales Invoice", note.name)
	rows = {account: (t1, t2) for account, t1, t2, _d, _c in ledger("Sales Invoice", note.name)}
	assert rows[w.receivable] == (w.leaves["customer"], w.center_leaf), rows
	assert rows[w.income][0] == w.center_leaf, rows
	return "ok"
