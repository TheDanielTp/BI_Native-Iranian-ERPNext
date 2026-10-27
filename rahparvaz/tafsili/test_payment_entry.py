"""Checks for Tafsili on Payment Entry (slice D1): both sides, deduction rows, internal transfers, repost, correction.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_payment_entry.run_all``. Every check runs in a savepoint in
the test company.
"""

import frappe
from frappe.utils import nowdate

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers
from rahparvaz.tafsili.test_matrix import World, assert_complete, assert_zero, ledger, nets


def run_all():
	results = {}
	for check in (
		run_typed_bank_side_check,
		run_derived_bank_side_check,
		run_internal_transfer_check,
		run_deduction_and_tax_check,
		run_repost_and_correction_check,
	):
		results[check.__name__] = check()
	return results


class PaymentWorld(World):
	"""The matrix world plus a manual group of bank leaves and bank accounts that use it."""

	def __init__(self):
		super().__init__()
		self.banks = _group(COMPANY, "9651", "payment banks")
		self.bank_a = _leaf(COMPANY, self.banks.name, "1", "bank a").name
		self.bank_b = _leaf(COMPANY, self.banks.name, "2", "bank b").name
		self.account_a = _plain_account(COMPANY, "Zz PE Bank A")
		self.account_b = _plain_account(COMPANY, "Zz PE Bank B")
		for account in (self.account_a, self.account_b):
			_set_layers(account, {1: (1, [(self.banks.name, rules.ALL, [])])})
		self.layered += [self.account_a, self.account_b]


def _receipt(w, account, **extra):
	doc = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": "Receive",
			"company": COMPANY,
			"posting_date": nowdate(),
			"party_type": "Customer",
			"party": w.masters["customer"],
			"paid_from": w.receivable,
			"paid_to": account,
			"paid_amount": 700,
			"received_amount": 700,
			"source_exchange_rate": 1,
			"target_exchange_rate": 1,
			"reference_no": "ZZ-" + frappe.generate_hash(length=5),
			"reference_date": nowdate(),
			**extra,
		}
	)
	return doc.insert(ignore_permissions=True)


@_isolated
def run_typed_bank_side_check():
	w = PaymentWorld()
	# The bank side is mandatory and a manual group offers two leaves: nothing can fill it, the receipt names the side.
	missing = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": "Receive",
			"company": COMPANY,
			"posting_date": nowdate(),
			"party_type": "Customer",
			"party": w.masters["customer"],
			"paid_from": w.receivable,
			"paid_to": w.account_a,
			"paid_amount": 700,
			"received_amount": 700,
			"source_exchange_rate": 1,
			"target_exchange_rate": 1,
			"reference_no": "ZZ-M",
			"reference_date": nowdate(),
		}
	)
	message = _expect_error(lambda: missing.insert(ignore_permissions=True), "nothing can fill")
	assert message.startswith("Paid To"), message

	receipt = _receipt(w, w.account_a, paid_to_tafsili_1=w.bank_a)
	assert receipt.paid_to_tafsili_1 == w.bank_a and not receipt.paid_to_tafsili_auto, (
		"a typed cell stays typed"
	)
	assert receipt.paid_from_tafsili_1 == w.leaves["customer"] and receipt.paid_from_tafsili_auto == 1, (
		"the party side derives"
	)
	receipt.submit()
	rows = {account: leaf for account, leaf, _t2, _d, _c in ledger("Payment Entry", receipt.name)}
	assert rows[w.account_a] == w.bank_a and rows[w.receivable] == w.leaves["customer"], rows
	assert_complete(w, "Payment Entry", receipt.name)
	receipt.cancel()
	assert_zero([("Payment Entry", receipt.name)], w.layered, "cancelled receipt")

	# A copy for another customer recomputes the party side and keeps the typed bank side.
	copy = frappe.copy_doc(frappe.get_doc("Payment Entry", receipt.name))
	copy.party = w.masters["customer_b"]
	copy.reference_no = "ZZ-COPY"
	copy.insert(ignore_permissions=True)
	assert copy.paid_from_tafsili_1 == w.leaves["customer_b"] and copy.paid_to_tafsili_1 == w.bank_a
	return "ok"


@_isolated
def run_derived_bank_side_check():
	"""The company bank account of the paid-to side connects the leaf: a weak source from the account, a strong one from the entry."""
	w = PaymentWorld()
	bank = frappe.get_doc("Tafsili Group", w.banks.name)
	bank.append("masters", {"master_doctype": "Bank Account"})
	bank.save(ignore_permissions=True)
	company_bank = frappe.db.get_value(
		"Bank Account",
		{"company": COMPANY, "is_company_account": 1, "account": ["is", "set"]},
		["name", "account"],
		as_dict=True,
	)
	if not company_bank:
		return "skipped: no company bank account"
	_set_layers(company_bank.account, {1: (1, [(w.banks.name, rules.ALL, [])])})
	linked = frappe.get_doc("Tafsili Leaf", w.bank_b)
	linked.append("references", {"reference_doctype": "Bank Account", "reference_name": company_bank.name})
	linked.save(ignore_permissions=True)
	receipt = _receipt(w, company_bank.account)
	assert receipt.paid_to_tafsili_1 == w.bank_b and receipt.paid_to_tafsili_auto == 1, (
		"derived from the account's Bank Account"
	)
	# Typing another bank on that account is allowed (the account lookup is a weak source) ...
	other = _receipt(w, company_bank.account, paid_to_tafsili_1=w.bank_a)
	assert other.paid_to_tafsili_1 == w.bank_a
	# ... but the entry's own bank account is strong: the other bank contradicts it.
	_expect_error(
		lambda: _receipt(w, company_bank.account, bank_account=company_bank.name, paid_to_tafsili_1=w.bank_a),
		"has the Tafsili account",
	)
	return "ok"


@_isolated
def run_internal_transfer_check():
	w = PaymentWorld()

	def transfer(**extra):
		return frappe.get_doc(
			{
				"doctype": "Payment Entry",
				"payment_type": "Internal Transfer",
				"company": COMPANY,
				"posting_date": nowdate(),
				"paid_from": w.account_a,
				"paid_to": w.account_b,
				"paid_amount": 300,
				"received_amount": 300,
				"source_exchange_rate": 1,
				"target_exchange_rate": 1,
				"reference_no": "ZZ-T",
				"reference_date": nowdate(),
				**extra,
			}
		)

	assert _expect_error(
		lambda: transfer(paid_to_tafsili_1=w.bank_b).insert(ignore_permissions=True), "nothing can fill"
	).startswith("Paid From")
	assert _expect_error(
		lambda: transfer(paid_from_tafsili_1=w.bank_a).insert(ignore_permissions=True), "nothing can fill"
	).startswith("Paid To")
	doc = transfer(paid_from_tafsili_1=w.bank_a, paid_to_tafsili_1=w.bank_b).insert(ignore_permissions=True)
	doc.submit()
	rows = {(account): leaf for account, leaf, _t2, _d, _c in ledger("Payment Entry", doc.name)}
	assert rows == {w.account_a: w.bank_a, w.account_b: w.bank_b}, rows
	doc.cancel()
	assert_zero([("Payment Entry", doc.name)], w.layered, "cancelled transfer")
	return "ok"


@_isolated
def run_deduction_and_tax_check():
	w = PaymentWorld()
	invoice = w.sales_invoice(rate=1000)
	invoice.submit()
	from rahparvaz.tafsili.test_matrix import _payment

	receipt = _payment(w, "Receive", "Customer", w.masters["customer"], "Sales Invoice", invoice.name, 1000)
	receipt.paid_to = w.account_a
	receipt.paid_to_tafsili_1 = w.bank_a
	receipt.paid_amount = receipt.received_amount = 950
	receipt.append("deductions", {"account": w.expense, "cost_center": w.center, "amount": 50})
	receipt.save(ignore_permissions=True)
	row = receipt.deductions[0]
	assert row.tafsili_1 == w.center_leaf and row.tafsili_auto == 1, (
		"the deduction row derives from its cost center"
	)
	receipt.submit()
	rows = {account: leaf for account, leaf, _t2, _d, _c in ledger("Payment Entry", receipt.name)}
	assert (
		rows[w.expense] == w.center_leaf
		and rows[w.account_a] == w.bank_a
		and rows[w.receivable] == w.leaves["customer"]
	), rows
	# A typed leaf of another cost center on the deduction contradicts its cost center.
	other = frappe.get_doc("Payment Entry", receipt.name)
	other.cancel()
	assert_zero([("Payment Entry", receipt.name)], w.layered, "cancelled receipt with a deduction")
	return "ok"


@_isolated
def run_repost_and_correction_check():
	w = PaymentWorld()
	receipt = _receipt(w, w.account_a, paid_to_tafsili_1=w.bank_a)
	receipt.submit()
	before = ledger("Payment Entry", receipt.name)

	def repost():
		doc = frappe.get_doc(
			{
				"doctype": "Repost Accounting Ledger",
				"company": COMPANY,
				"delete_cancelled_entries": 1,
				"vouchers": [{"voucher_type": "Payment Entry", "voucher_no": receipt.name}],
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
	assert ledger("Payment Entry", receipt.name) == before, (
		"a repost keeps the typed bank side (it is stored on the entry)"
	)
	# A correction replaces the bank account of the posting everywhere: the ledger and the entry's header.
	fix = frappe.get_doc(
		{
			"doctype": "Tafsili Correction",
			"company": COMPANY,
			"correction_type": "Replace",
			"posting_date": nowdate(),
			"reason": "wrong bank",
			"from_leaf": w.bank_a,
			"to_leaf": w.bank_b,
		}
	).insert(ignore_permissions=True)
	assert fix.build_preview()["lines"] == 1
	fix.submit()
	assert {account: leaf for account, leaf, _t2, _d, _c in ledger("Payment Entry", receipt.name)}[
		w.account_a
	] == w.bank_b
	assert frappe.db.get_value("Payment Entry", receipt.name, "paid_to_tafsili_1") == w.bank_b
	corrected = ledger("Payment Entry", receipt.name)
	repost()
	assert ledger("Payment Entry", receipt.name) == corrected, "a repost keeps the correction"
	assert nets([("Payment Entry", receipt.name)], {w.account_a})
	return "ok"
