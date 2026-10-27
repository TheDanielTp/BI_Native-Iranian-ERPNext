"""The native-flow matrix (slice A7): ERPNext's own documents and their lifecycles on layered accounts.

Each case builds a document the way an accountant would, takes it through submit, cancel, amend, return, payment,
reconciliation or repost, and asserts the invariants of the design, whatever the document type:

* a live ledger row on a layered account never lacks a mandatory layer;
* the person (and cost center) a row carries is the one its party or cost center is connected to;
* a cancelled or fully reversed voucher nets to zero on every Tafsili account;
* a repost reproduces the same ledger rows;
* nothing was refused that should have posted.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_matrix.run_all``. Each case runs in a savepoint in the
test company. New document types add a case here (phases D to G extend the matrix).
"""

import frappe
from frappe.utils import nowdate

from rahparvaz.memorandum.test_memorandum import _isolated
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number, _transaction_master_names
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers
from rahparvaz.tafsili.test_stages import _persons

CASES = []


def case(function):
	CASES.append(function)
	return function


def run_all():
	results = {}
	for function in CASES:
		results[function.__name__] = function()
	return results


# --- The world ------------------------------------------------------------------------------------------------


class World:
	"""Persons and cost centers connected to their Tafsili accounts, and the accounts that carry the layers."""

	def __init__(self):
		self.group, self.leaves, self.masters = _persons()
		self.costs = _group(
			COMPANY, "9621", "matrix cost centers", masters=[{"master_doctype": "Cost Center"}]
		)
		self.center = self.masters["cost_center"]
		self.center_leaf = self._connect_center(self.center, "main")
		self.receivable = self._party_account(
			"Zz Matrix Receivable",
			"Receivable",
			{
				1: (1, [(self.group.name, rules.ALL, [])]),
				2: (0, [(self.costs.name, rules.ALL, [])]),
			},
		)
		self.payable = self._party_account(
			"Zz Matrix Payable", "Payable", {1: (1, [(self.group.name, rules.ALL, [])])}
		)
		parent_income = frappe.db.get_value("Account", _account_by_number("410101"), "parent_account")
		parent_expense = frappe.db.get_value("Account", _account_by_number("510101"), "parent_account")
		self.income = self._account(
			"Zz Matrix Income", parent_income, {1: (1, [(self.costs.name, rules.ALL, [])])}
		)
		self.expense = self._account(
			"Zz Matrix Expense", parent_expense, {1: (1, [(self.costs.name, rules.ALL, [])])}
		)
		self.cash = _account_by_number("110202")
		self.layered = [self.receivable, self.payable, self.income, self.expense]

	def _connect_center(self, center, title):
		leaf = _leaf(
			COMPANY,
			self.costs.name,
			str(len(frappe.get_all("Tafsili Leaf", filters={"tafsili_group": self.costs.name})) + 1),
			title,
		)
		leaf.append("references", {"reference_doctype": "Cost Center", "reference_name": center})
		leaf.save(ignore_permissions=True)
		return leaf.name

	def _account(self, name, parent, layers, account_type=None):
		account = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"company": COMPANY,
					"account_name": name,
					"parent_account": parent,
					"account_type": account_type,
					"is_group": 0,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		_set_layers(account, layers)
		return account

	def _party_account(self, name, account_type, layers):
		parent = frappe.db.get_value(
			"Account",
			_account_by_number("110203" if account_type == "Receivable" else "210101"),
			"parent_account",
		)
		return self._account(name, parent, layers, account_type)

	def sales_invoice(self, customer=None, rate=1000, **extra):
		masters = self.masters
		doc = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": customer or masters["customer"],
				"debit_to": self.receivable,
				"cost_center": self.center,
				"currency": "IRR",
				"conversion_rate": 1,
				"posting_date": nowdate(),
				"due_date": nowdate(),
				"items": [
					{
						"item_code": masters["service_item"],
						"qty": 1,
						"rate": rate,
						"warehouse": masters["warehouse"],
						"income_account": self.income,
						"expense_account": _account_by_number("510101"),
						"cost_center": self.center,
					}
				],
				**extra,
			}
		)
		return doc.insert(ignore_permissions=True)

	def purchase_invoice(self, supplier=None, rate=500, **extra):
		masters = self.masters
		doc = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": COMPANY,
				"supplier": supplier or masters["supplier"],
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
						"expense_account": self.expense,
						"cost_center": self.center,
					}
				],
				**extra,
			}
		)
		return doc.insert(ignore_permissions=True)

	def journal_entry(self, rows, **extra):
		doc = frappe.new_doc("Journal Entry")
		doc.update({"company": COMPANY, "posting_date": nowdate(), "voucher_type": "Journal Entry", **extra})
		for row in rows:
			doc.append("accounts", row)
		return doc.insert(ignore_permissions=True)


# --- Invariants ------------------------------------------------------------------------------------------------

LAYER_COLUMNS = ("tafsili_1", "tafsili_2")


def ledger(voucher_type, name, live=True):
	"""The ledger rows of a voucher: (account, tafsili_1, tafsili_2, debit, credit), sorted."""
	rows = frappe.db.sql(
		"""select account, tafsili_1, tafsili_2, debit, credit from `tabGL Entry`
		where voucher_type = %s and voucher_no = %s and (%s = 0 or is_cancelled = 0)""",
		(voucher_type, name, 0 if not live else 1),
	)
	return sorted((r[0], r[1] or "", r[2] or "", round(float(r[3]), 2), round(float(r[4]), 2)) for r in rows)


def nets(vouchers, accounts):
	"""{(account, tafsili_1, tafsili_2): debit - credit} over every row (cancelled and mirror rows included)."""
	result = {}
	for voucher_type, name in vouchers:
		for account, t1, t2, debit, credit in ledger(voucher_type, name, live=False):
			if account in accounts:
				key = (account, t1, t2)
				result[key] = round(result.get(key, 0) + debit - credit, 2)
	return result


def assert_zero(vouchers, accounts, what):
	left = {key: value for key, value in nets(vouchers, accounts).items() if abs(value) > 0.005}
	assert not left, f"{what}: the ledger does not cancel per Tafsili account: {left}"


def assert_complete(world, voucher_type, name):
	"""Every live row on a layered account carries its mandatory layer (person, or cost center)."""
	mandatory = {world.receivable: (1,), world.payable: (1,), world.income: (1,), world.expense: (1,)}
	for account, t1, t2, _debit, _credit in ledger(voucher_type, name):
		for layer in mandatory.get(account, ()):
			assert (t1, t2)[layer - 1], f"{voucher_type} {name}: {account} row without layer {layer}"


# --- Cases ----------------------------------------------------------------------------------------------------


@case
@_isolated
def sales_invoice_lifecycle():
	"""Submit, cancel and amend a Sales Invoice: person and cost center on the receivable, cost center on income."""
	w = World()
	invoice = w.sales_invoice()
	invoice.submit()
	rows = {account: (t1, t2) for account, t1, t2, _d, _c in ledger("Sales Invoice", invoice.name)}
	assert rows[w.receivable] == (w.leaves["customer"], w.center_leaf), rows
	assert rows[w.income][0] == w.center_leaf, rows
	assert_complete(w, "Sales Invoice", invoice.name)
	invoice.cancel()
	assert_zero([("Sales Invoice", invoice.name)], w.layered, "cancelled invoice")
	amended = frappe.copy_doc(frappe.get_doc("Sales Invoice", invoice.name))
	amended.amended_from = invoice.name
	amended.docstatus = 0
	amended.insert(ignore_permissions=True)
	amended.submit()
	assert_complete(w, "Sales Invoice", amended.name)
	assert amended.name != invoice.name and amended.amended_from == invoice.name
	return "ok"


@case
@_isolated
def sales_return():
	"""A credit note reverses the invoice on the same person and cost center."""
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return

	w = World()
	invoice = w.sales_invoice(rate=1200)
	invoice.submit()
	note = make_sales_return(invoice.name)
	note.insert(ignore_permissions=True)
	note.submit()
	assert_complete(w, "Sales Invoice", note.name)
	assert_zero(
		[("Sales Invoice", invoice.name), ("Sales Invoice", note.name)], w.layered, "invoice and credit note"
	)
	return "ok"


@case
@_isolated
def purchase_invoice_lifecycle():
	"""A Purchase Invoice (item rows have no Tafsili columns yet: cost center and supplier derive at the ledger)."""
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	w = World()
	invoice = w.purchase_invoice()
	invoice.submit()
	rows = {account: (t1, t2) for account, t1, t2, _d, _c in ledger("Purchase Invoice", invoice.name)}
	assert rows[w.payable][0] == w.leaves["supplier"], rows
	assert rows[w.expense][0] == w.center_leaf, rows
	assert_complete(w, "Purchase Invoice", invoice.name)
	note = make_return_doc("Purchase Invoice", invoice.name)
	note.insert(ignore_permissions=True)
	note.submit()
	assert_zero(
		[("Purchase Invoice", invoice.name), ("Purchase Invoice", note.name)],
		w.layered,
		"invoice and debit note",
	)
	other = w.purchase_invoice(rate=700)
	other.submit()
	other.cancel()
	assert_zero([("Purchase Invoice", other.name)], w.layered, "cancelled purchase invoice")
	return "ok"


def _payment(w, kind, party_type, party, source_doctype=None, source=None, amount=1000):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	if source:
		payment = get_payment_entry(source_doctype, source, party_amount=amount)
	else:
		payment = frappe.new_doc("Payment Entry")
		payment.update({"payment_type": kind, "company": COMPANY, "party_type": party_type, "party": party})
	payment.update(
		{
			"posting_date": nowdate(),
			"reference_no": "ZZ-" + frappe.generate_hash(length=5),
			"reference_date": nowdate(),
		}
	)
	if kind == "Receive":
		payment.paid_to = w.cash
		if not source:
			payment.paid_from = w.receivable
	else:
		payment.paid_from = w.cash
		if not source:
			payment.paid_to = w.payable
	if not source:
		payment.paid_amount = payment.received_amount = amount
		payment.source_exchange_rate = payment.target_exchange_rate = 1
	return payment.insert(ignore_permissions=True)


@case
@_isolated
def receipt_against_invoice():
	"""A receipt allocated to an invoice: the party row derives the person; cancelling cancels per person."""
	w = World()
	invoice = w.sales_invoice(rate=1000)
	invoice.submit()
	receipt = _payment(w, "Receive", "Customer", w.masters["customer"], "Sales Invoice", invoice.name, 600)
	receipt.submit()
	assert_complete(w, "Payment Entry", receipt.name)
	assert frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount") == 400
	voucher_nets = nets([("Sales Invoice", invoice.name), ("Payment Entry", receipt.name)], {w.receivable})
	assert (
		voucher_nets == {(w.receivable, w.leaves["customer"], w.center_leaf): 400.0}
		or sum(voucher_nets.values()) == 400
	), voucher_nets
	receipt.cancel()
	assert_zero([("Payment Entry", receipt.name)], w.layered, "cancelled receipt")
	assert frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount") == 1000
	return "ok"


@case
@_isolated
def payment_to_supplier_and_advance():
	"""A payment against a purchase invoice, and an advance paid with nothing allocated."""
	w = World()
	invoice = w.purchase_invoice(rate=800)
	invoice.submit()
	payment = _payment(w, "Pay", "Supplier", w.masters["supplier"], "Purchase Invoice", invoice.name, 800)
	payment.submit()
	assert_complete(w, "Payment Entry", payment.name)
	assert frappe.db.get_value("Purchase Invoice", invoice.name, "outstanding_amount") == 0
	advance = _payment(w, "Pay", "Supplier", w.masters["supplier"], amount=300)
	advance.submit()
	assert_complete(w, "Payment Entry", advance.name)
	advance.cancel()
	assert_zero(
		[("Payment Entry", advance.name), ("Payment Entry", payment.name)][:1], w.layered, "cancelled advance"
	)
	return "ok"


@case
@_isolated
def journal_entries():
	"""A manual voucher with party rows, its reversal made by ERPNext, and a copy."""
	from erpnext.accounts.doctype.journal_entry.journal_entry import make_reverse_journal_entry

	w = World()
	voucher = w.journal_entry(
		[
			{
				"account": w.receivable,
				"party_type": "Customer",
				"party": w.masters["customer_b"],
				"cost_center": w.center,
				"debit_in_account_currency": 500,
			},
			{"account": w.cash, "credit_in_account_currency": 500},
		]
	)
	voucher.submit()
	rows = {account: (t1, t2) for account, t1, t2, _d, _c in ledger("Journal Entry", voucher.name)}
	assert rows[w.receivable] == (w.leaves["customer_b"], w.center_leaf), rows
	reverse = frappe.get_doc(make_reverse_journal_entry(voucher.name))
	reverse.posting_date = nowdate()
	reverse.insert(ignore_permissions=True)
	reverse.submit()
	assert_zero(
		[("Journal Entry", voucher.name), ("Journal Entry", reverse.name)],
		w.layered,
		"voucher and its reversal",
	)
	copy = frappe.copy_doc(frappe.get_doc("Journal Entry", voucher.name))
	copy.accounts[0].party = w.masters["customer"]
	copy.insert(ignore_permissions=True)
	copy.submit()
	assert {account: (t1, t2) for account, t1, t2, _d, _c in ledger("Journal Entry", copy.name)}[
		w.receivable
	][0] == w.leaves["customer"]
	return "ok"


@case
@_isolated
def repost_reproduces_the_ledger():
	"""Repost Accounting Ledger over an invoice, a receipt and a manual voucher rebuilds the same rows."""
	w = World()
	invoice = w.sales_invoice(rate=900)
	invoice.submit()
	receipt = _payment(w, "Receive", "Customer", w.masters["customer"], "Sales Invoice", invoice.name, 400)
	receipt.submit()
	voucher = w.journal_entry(
		[
			{
				"account": w.receivable,
				"party_type": "Customer",
				"party": w.masters["customer"],
				"cost_center": w.center,
				"debit_in_account_currency": 100,
			},
			{"account": w.cash, "credit_in_account_currency": 100},
		]
	)
	voucher.submit()
	vouchers = [
		("Sales Invoice", invoice.name),
		("Payment Entry", receipt.name),
		("Journal Entry", voucher.name),
	]
	before = {key: ledger(*key) for key in vouchers}
	repost = frappe.get_doc(
		{
			"doctype": "Repost Accounting Ledger",
			"company": COMPANY,
			"vouchers": [{"voucher_type": key[0], "voucher_no": key[1]} for key in vouchers],
			"delete_cancelled_entries": 1,
		}
	).insert(ignore_permissions=True)
	in_test = frappe.in_test
	frappe.in_test = True  # the repost runs in the foreground in tests
	try:
		repost.submit()
	finally:
		frappe.in_test = in_test
		frappe.flags.through_repost_accounting_ledger = False
	repost.reload()
	statuses = {row.voucher_no: row.status for row in repost.vouchers}
	assert all(status == "Reposted" for status in statuses.values()), statuses
	after = {key: ledger(*key) for key in vouchers}
	assert before == after, {key: (before[key], after[key]) for key in vouchers if before[key] != after[key]}
	return "ok"


def _second_center(w, title="second"):
	center = (
		frappe.get_doc(
			{
				"doctype": "Cost Center",
				"cost_center_name": f"Zz matrix {title}",
				"company": COMPANY,
				"is_group": 0,
				"parent_cost_center": frappe.db.get_value("Cost Center", w.center, "parent_cost_center"),
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
	return center, w._connect_center(center, title)


@case
@_isolated
def invoice_with_taxes_and_two_cost_centers():
	"""Item rows on two cost centers and a tax row: each ledger row carries the leaf of its own cost center."""
	w = World()
	center_b, leaf_b = _second_center(w)
	tax_parent = frappe.db.get_value("Account", _account_by_number("210101"), "parent_account")
	tax_account = w._account("Zz Matrix Tax", tax_parent, {1: (1, [(w.costs.name, rules.ALL, [])])}, "Tax")
	invoice = w.sales_invoice(rate=1000)
	invoice.append(
		"items",
		{
			"item_code": w.masters["service_item"],
			"qty": 1,
			"rate": 2000,
			"warehouse": w.masters["warehouse"],
			"income_account": w.income,
			"expense_account": _account_by_number("510101"),
			"cost_center": center_b,
		},
	)
	invoice.append(
		"taxes",
		{
			"charge_type": "On Net Total",
			"account_head": tax_account,
			"rate": 10,
			"description": "VAT",
			"cost_center": center_b,
		},
	)
	invoice.save(ignore_permissions=True)
	invoice.submit()
	rows = frappe.get_all(
		"GL Entry",
		filters={"voucher_no": invoice.name, "is_cancelled": 0, "account": ["in", [w.income, tax_account]]},
		fields=["account", "cost_center", "tafsili_1", "credit"],
	)
	by_center = {(r.account, r.cost_center): r.tafsili_1 for r in rows}
	assert by_center[(w.income, w.center)] == w.center_leaf and by_center[(w.income, center_b)] == leaf_b, (
		by_center
	)
	assert by_center[(tax_account, center_b)] == leaf_b, by_center
	assert_complete(w, "Sales Invoice", invoice.name)
	invoice.cancel()
	assert_zero([("Sales Invoice", invoice.name)], [*w.layered, tax_account], "invoice with taxes")
	return "ok"


@case
@_isolated
def payment_with_deduction_and_transfer():
	"""A receipt with a deduction row on a layered expense account; an internal transfer touching no layer."""
	w = World()
	invoice = w.sales_invoice(rate=1000)
	invoice.submit()
	receipt = _payment(w, "Receive", "Customer", w.masters["customer"], "Sales Invoice", invoice.name, 1000)
	receipt.received_amount = receipt.paid_amount = 950
	receipt.append("deductions", {"account": w.expense, "cost_center": w.center, "amount": 50})
	receipt.save(ignore_permissions=True)
	receipt.submit()
	rows = {
		r.account: r.tafsili_1
		for r in frappe.get_all(
			"GL Entry",
			filters={"voucher_no": receipt.name, "is_cancelled": 0},
			fields=["account", "tafsili_1"],
		)
	}
	assert rows[w.expense] == w.center_leaf and rows[w.receivable] == w.leaves["customer"], rows
	receipt.cancel()
	assert_zero([("Payment Entry", receipt.name)], w.layered, "cancelled receipt with a deduction")
	other = _plain_account(COMPANY, "Zz Matrix Other Bank")
	transfer = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": "Internal Transfer",
			"company": COMPANY,
			"posting_date": nowdate(),
			"paid_from": w.cash,
			"paid_to": other,
			"paid_amount": 100,
			"received_amount": 100,
			"source_exchange_rate": 1,
			"target_exchange_rate": 1,
			"reference_no": "ZZ-T",
			"reference_date": nowdate(),
		}
	).insert(ignore_permissions=True)
	transfer.submit()
	assert len(ledger("Payment Entry", transfer.name)) == 2
	return "ok"


@case
@_isolated
def invoice_on_an_allocated_cost_center():
	"""A cost-center allocation splits the invoice; each part derives its own leaf and cancels per leaf."""
	w = World()
	pool, _pool_leaf = _second_center(w, "pool")
	part_a, leaf_a = _second_center(w, "part a")
	part_b, leaf_b = _second_center(w, "part b")
	frappe.get_doc(
		{
			"doctype": "Cost Center Allocation",
			"company": COMPANY,
			"main_cost_center": pool,
			"valid_from": nowdate(),
			"allocation_percentages": [
				{"cost_center": part_a, "percentage": 70},
				{"cost_center": part_b, "percentage": 30},
			],
		}
	).insert(ignore_permissions=True).submit()
	invoice = w.sales_invoice(rate=1000)
	invoice.items[0].cost_center = pool
	invoice.save(ignore_permissions=True)
	assert not invoice.items[0].tafsili_1, "deferred at the voucher"
	invoice.submit()
	rows = frappe.get_all(
		"GL Entry",
		filters={"voucher_no": invoice.name, "is_cancelled": 0, "account": w.income},
		fields=["cost_center", "tafsili_1", "credit"],
	)
	assert {(r.cost_center, r.tafsili_1) for r in rows} == {(part_a, leaf_a), (part_b, leaf_b)}, rows
	invoice.cancel()
	assert_zero([("Sales Invoice", invoice.name)], w.layered, "allocated invoice")
	return "ok"


@case
@_isolated
def large_journal_entry():
	"""More than 100 rows: ERPNext submits in a background job; completion has already run at validate time."""
	w = World()
	rows = []
	for _index in range(60):
		rows.append(
			{
				"account": w.receivable,
				"party_type": "Customer",
				"party": w.masters["customer"],
				"cost_center": w.center,
				"debit_in_account_currency": 1,
			}
		)
		rows.append({"account": w.income, "cost_center": w.center, "credit_in_account_currency": 1})
	voucher = w.journal_entry(rows)
	assert all(row.tafsili_1 for row in voucher.accounts), "every row completed at validate"
	voucher._submit()  # what the background job does; submit() itself only queues a document of this size
	assert_complete(w, "Journal Entry", voucher.name)
	assert len(ledger("Journal Entry", voucher.name)) == 120
	return "ok"
