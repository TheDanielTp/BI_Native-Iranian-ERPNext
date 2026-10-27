"""Checks for cheques (slices I1 and I2): the instrument, its first voucher, every step, refusals, undo, and the Tafsili it posts.

Run with ``bench --site <site> execute rahparvaz.cheque.test_cheque.run_all``. Every check runs in a savepoint in the test company.
"""

import frappe
from frappe.utils import add_days, nowdate

from rahparvaz.cheque import vouchers
from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number
from rahparvaz.tafsili.test_layers import _group, _leaf, _set_layers
from rahparvaz.tafsili.test_matrix import World


def run_all():
	results = {}
	for check in (
		run_instrument_check,
		run_settings_and_leaf_refusals_check,
		run_received_cycle_check,
		run_bounce_and_endorse_check,
		run_refusals_and_undo_check,
		run_issued_cycle_check,
		run_plain_accounts_check,
		run_repost_check,
	):
		results[check.__name__] = check()
	return results


class ChequeWorld(World):
	"""The matrix world plus notes accounts with person x cheque layers, a bank with its Tafsili account, and the settings."""

	def __init__(self):
		super().__init__()
		self.cheque_group = _group(COMPANY, "9671", "cheques", masters=[{"master_doctype": "Cheque"}])
		self.bank_group = _group(COMPANY, "9672", "banks", masters=[{"master_doctype": "Bank Account"}])
		persons = [(self.group.name, rules.ALL, [])]
		cheques = [(self.cheque_group.name, rules.ALL, [])]
		banks = [(self.bank_group.name, rules.ALL, [])]
		asset_parent = frappe.db.get_value("Account", _account_by_number("110202"), "parent_account")
		liability_parent = frappe.db.get_value("Account", _account_by_number("210101"), "parent_account")
		self.notes_receivable = self._account(
			"Zz Notes Receivable", asset_parent, {1: (1, persons), 2: (1, cheques)}
		)
		self.in_collection = self._account(
			"Zz Notes In Collection", asset_parent, {1: (1, banks), 2: (1, cheques)}
		)
		self.returned = self._account("Zz Returned Cheques", asset_parent, {1: (1, persons), 2: (1, cheques)})
		self.notes_payable = self._account(
			"Zz Notes Payable", liability_parent, {1: (1, persons), 2: (1, cheques)}
		)
		# A company Bank Account's ledger must be a Bank-type leaf (ERPNext 16.52).
		self.bank_ledger = self._account("Zz Cheque Bank", asset_parent, {1: (1, banks)}, account_type="Bank")
		self.layered += [
			self.notes_receivable,
			self.in_collection,
			self.returned,
			self.notes_payable,
			self.bank_ledger,
		]
		# The party's account in a payment is the company's default (as for any customer without an account of its own).
		frappe.db.set_value(
			"Company",
			COMPANY,
			{"default_receivable_account": self.receivable, "default_payable_account": self.payable},
		)
		frappe.clear_document_cache("Company", COMPANY)
		self.bank_account = self._company_bank()
		self.bank_leaf = _leaf(COMPANY, self.bank_group.name, "1", "zz cheque bank")
		self.bank_leaf.append(
			"references", {"reference_doctype": "Bank Account", "reference_name": self.bank_account}
		)
		self.bank_leaf.save(ignore_permissions=True)
		self.bank_leaf = self.bank_leaf.name
		self.configure()

	def _company_bank(self):
		if not frappe.db.exists("Bank", "Zz Cheque Bank"):
			frappe.get_doc({"doctype": "Bank", "bank_name": "Zz Cheque Bank"}).insert(ignore_permissions=True)
		return (
			frappe.get_doc(
				{
					"doctype": "Bank Account",
					"account_name": "Zz Cheque Bank Account",
					"bank": "Zz Cheque Bank",
					"account": self.bank_ledger,
					"is_company_account": 1,
					"company": COMPANY,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def configure(self, skip=()):
		settings = frappe.get_doc("Cheque Settings")
		settings.set("accounts", [row for row in settings.accounts if row.company != COMPANY])
		for role, account in (
			("Notes Receivable", self.notes_receivable),
			("Notes In Collection", self.in_collection),
			("Returned Cheques", self.returned),
			("Notes Payable", self.notes_payable),
		):
			if role not in skip:
				settings.append("accounts", {"company": COMPANY, "role": role, "account": account})
		settings.save(ignore_permissions=True)

	def cheque(
		self, cheque_type="Received", amount=1000, invoices=(), party=None, number=None, connect=True, **extra
	):
		party_type = "Customer" if cheque_type == "Received" else "Supplier"
		doc = frappe.get_doc(
			{
				"doctype": "Cheque",
				"company": COMPANY,
				"cheque_type": cheque_type,
				"cheque_number": number or frappe.generate_hash(length=6),
				"amount": amount,
				"issue_date": nowdate(),
				"due_date": add_days(nowdate(), 30),
				"transaction_date": nowdate(),
				"party_type": party_type,
				"party": party or self.masters["customer" if party_type == "Customer" else "supplier"],
				"own_bank_account": self.bank_account,
				"invoices": [
					{"reference_doctype": kind, "reference_name": name, "allocated_amount": value}
					for kind, name, value in invoices
				],
				**extra,
			}
		).insert(ignore_permissions=True)
		if connect:
			self.connect(doc)
		return doc

	def connect(self, cheque):
		count = frappe.db.count("Tafsili Leaf", {"tafsili_group": self.cheque_group.name})
		leaf = _leaf(COMPANY, self.cheque_group.name, str(count + 1), f"cheque {cheque.cheque_number}")
		leaf.append("references", {"reference_doctype": "Cheque", "reference_name": cheque.name})
		leaf.save(ignore_permissions=True)
		return leaf.name

	def leaf_of(self, cheque):
		return frappe.db.get_value(
			"Tafsili Leaf Reference", {"reference_doctype": "Cheque", "reference_name": cheque.name}, "parent"
		)


def refused(callable_, fragment):
	"""A refusal inside a request rolls the request back; here the check rolls back to where it started."""
	frappe.db.savepoint("cheque_refused")
	try:
		return _expect_error(callable_, fragment)
	finally:
		frappe.db.rollback(save_point="cheque_refused")


def gl(voucher_type, name):
	"""[(account, tafsili_1, tafsili_2, debit, credit)] of the live rows of a voucher, sorted."""
	rows = frappe.db.sql(
		"select account, ifnull(tafsili_1, ''), ifnull(tafsili_2, ''), debit, credit from `tabGL Entry` "
		"where voucher_type = %s and voucher_no = %s and is_cancelled = 0",
		(voucher_type, name),
	)
	return sorted((r[0], r[1], r[2], round(float(r[3]), 2), round(float(r[4]), 2)) for r in rows)


def balance(account, leaf=None, column="tafsili_2"):
	"""debit - credit of an account over every ledger row (cancelled and their mirror rows included), optionally for one leaf."""
	condition = f"and `{column}` = %s" if leaf else ""
	values = (account, leaf) if leaf else (account,)
	row = frappe.db.sql(
		f"select ifnull(sum(debit - credit), 0) from `tabGL Entry` where account = %s {condition}", values
	)  # nosec B608
	return round(float(row[0][0]), 2)


@_isolated
def run_instrument_check():
	w = ChequeWorld()
	_expect_error(lambda: w.cheque(sayad_id="123"), "sixteen digits")
	_expect_error(lambda: w.cheque(amount=0), "positive")
	_expect_error(lambda: w.cheque(due_date=add_days(nowdate(), -5)), "due date")
	first = w.cheque(sayad_id="۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵۶", number="۱۲۳")
	assert first.sayad_id == "1234567890123456" and first.cheque_number == "123", (
		"Persian digits are read as Latin"
	)
	assert first.status == "In Hand" and first.title.startswith("123 - "), (first.status, first.title)
	_expect_error(lambda: w.cheque(sayad_id="1234567890123456"), "already on cheque")
	_expect_error(lambda: w.cheque(party_type="Supplier", party=w.masters["supplier"]), "cannot be for a")
	_expect_error(lambda: w.cheque(invoices=[("Sales Invoice", "does-not-exist", 10)]), "")
	# Received cheques are for customers and may be allocated to that customer's invoices only.
	invoice = w.sales_invoice(rate=500)
	invoice.submit()
	_expect_error(
		lambda: w.cheque(invoices=[("Sales Invoice", invoice.name, 500)], party=w.masters["customer_b"]),
		"is not an invoice of",
	)
	_expect_error(
		lambda: w.cheque(amount=100, invoices=[("Sales Invoice", invoice.name, 500)]), "more than the cheque"
	)
	return "ok"


@_isolated
def run_settings_and_leaf_refusals_check():
	w = ChequeWorld()
	w.configure(skip=("Notes Receivable",))
	cheque = w.cheque()
	assert "Notes Receivable" in refused(
		lambda: frappe.get_doc("Cheque", cheque.name).submit(), "Cheque Settings"
	)
	w.configure()
	# The company connects cheques to Tafsili accounts itself: without one the receipt is refused, naming the layer.
	loose = w.cheque(connect=False)
	refused(lambda: frappe.get_doc("Cheque", loose.name).submit(), "layer 2")
	w.connect(loose)
	loose = frappe.get_doc("Cheque", loose.name)
	loose.submit()
	assert loose.status == "In Hand" and loose.opening_voucher
	# A settings row must belong to its company and the right kind of account.
	settings = frappe.get_doc("Cheque Settings")
	settings.append("accounts", {"company": COMPANY, "role": "Notes Payable", "account": w.notes_receivable})
	_expect_error(lambda: settings.save(ignore_permissions=True), "")
	return "ok"


@_isolated
def run_received_cycle_check():
	w = ChequeWorld()
	invoice = w.sales_invoice(rate=1000)
	invoice.submit()
	cheque = w.cheque(invoices=[("Sales Invoice", invoice.name, 1000)])
	leaf = w.leaf_of(cheque)
	cheque.submit()
	assert frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount") == 0, (
		"the cheque settles its invoice"
	)
	rows = gl("Payment Entry", cheque.opening_voucher)
	assert (w.notes_receivable, w.leaves["customer"], leaf, 1000.0, 0.0) in rows, rows
	assert any(
		row[0] == w.receivable and row[4] == 1000.0 and row[1] == w.leaves["customer"] for row in rows
	), rows

	cheque.reload()
	deposit = cheque.run_step("deposit", posting_date=nowdate())
	assert deposit["status"] == "In Collection"
	rows = gl("Journal Entry", deposit["voucher"])
	assert (w.in_collection, w.bank_leaf, leaf, 1000.0, 0.0) in rows, rows
	assert (w.notes_receivable, w.leaves["customer"], leaf, 0.0, 1000.0) in rows, (
		"the person follows the cheque on the notes side"
	)
	collected = cheque.run_step("collect")
	assert collected["status"] == "Collected"
	rows = gl("Journal Entry", collected["voucher"])
	assert (w.bank_ledger, w.bank_leaf, "", 1000.0, 0.0) in rows, rows
	for account in (w.notes_receivable, w.in_collection):
		assert balance(account, leaf) == 0, f"{account} nets to zero for the cheque"
	assert balance(w.bank_ledger) == 1000
	history = frappe.get_all(
		"Cheque History", filters={"parent": cheque.name}, fields=["to_status", "voucher_no"], order_by="idx"
	)
	assert [row.to_status for row in history] == ["In Hand", "In Collection", "Collected"], history
	# A collected cheque cannot be cancelled before its steps are undone.
	_expect_error(lambda: frappe.get_doc("Cheque", cheque.name).cancel(), "Undo the later steps")
	return "ok"


@_isolated
def run_bounce_and_endorse_check():
	w = ChequeWorld()
	# Bounce, deposit again, collect: the returned account holds it in between.
	bounced = w.cheque()
	bounced.submit()
	leaf = w.leaf_of(bounced)
	bounced.run_step("deposit")
	result = bounced.run_step("bounce")
	assert result["status"] == "Returned"
	assert balance(w.returned, leaf) == 1000 and balance(w.in_collection, leaf) == 0
	bounced.run_step("deposit")
	assert balance(w.returned, leaf) == 0, "the returned account lets go when it is deposited again"
	bounced.run_step("collect")
	assert balance(w.bank_ledger) == 1000

	# Endorse to a supplier: the payable is debited, the notes account nets to zero.
	endorsed = w.cheque(amount=400)
	endorsed.submit()
	leaf = w.leaf_of(endorsed)
	step = endorsed.run_step("endorse", party=w.masters["supplier"])
	rows = gl("Journal Entry", step["voucher"])
	assert any(row[0] == w.payable and row[3] == 400.0 and row[1] == w.leaves["supplier"] for row in rows), (
		rows
	)
	assert balance(w.notes_receivable, leaf) == 0
	# Give back to the drawer reinstates the customer's receivable.
	given = w.cheque(amount=250)
	given.submit()
	step = given.run_step("give_back")
	assert any(
		row[0] == w.receivable and row[3] == 250.0 and row[1] == w.leaves["customer"]
		for row in gl("Journal Entry", step["voucher"])
	)
	assert balance(w.notes_receivable, w.leaf_of(given)) == 0
	return "ok"


@_isolated
def run_refusals_and_undo_check():
	w = ChequeWorld()
	cheque = w.cheque()
	# Steps wait for the submission.
	_expect_error(lambda: cheque.run_step("deposit"), "Submit the cheque first")
	cheque.submit()
	_expect_error(lambda: cheque.run_step("collect"), "cannot be given this step")
	_expect_error(lambda: cheque.run_step("clear"), "cannot be given that step")
	_expect_error(lambda: cheque.run_step("endorse"), "Choose the supplier")
	cheque.run_step("endorse", party=w.masters["supplier"])
	_expect_error(
		lambda: cheque.run_step("endorse", party=w.masters["supplier"]), "cannot be given this step"
	)
	# Undo the endorsement: the payable voucher is cancelled and the cheque is in hand again.
	voucher = frappe.get_all(
		"Cheque History",
		filters={"parent": cheque.name, "undone": 0},
		fields=["voucher_no"],
		order_by="idx desc",
		limit=1,
	)[0].voucher_no
	cheque.reload()
	assert cheque.undo_last_step()["status"] == "In Hand"
	assert frappe.db.get_value("Journal Entry", voucher, "docstatus") == 2
	assert balance(w.notes_receivable, w.leaf_of(cheque)) == 1000, (
		"back in hand: the notes account holds it again"
	)
	_expect_error(lambda: cheque.undo_last_step(), "no later step")
	# Back in hand and with no live step, the cheque can be cancelled: its receipt is reversed.
	frappe.get_doc("Cheque", cheque.name).cancel()
	assert frappe.db.get_value("Cheque", cheque.name, "status") == "Cancelled"
	assert balance(w.notes_receivable, w.leaf_of(cheque)) == 0
	return "ok"


@_isolated
def run_issued_cycle_check():
	w = ChequeWorld()
	invoice = w.purchase_invoice(rate=800)
	invoice.submit()
	cheque = w.cheque("Issued", amount=800, invoices=[("Purchase Invoice", invoice.name, 800)])
	leaf = w.leaf_of(cheque)
	cheque.submit()
	assert frappe.db.get_value("Purchase Invoice", invoice.name, "outstanding_amount") == 0
	rows = gl("Payment Entry", cheque.opening_voucher)
	assert (w.notes_payable, w.leaves["supplier"], leaf, 0.0, 800.0) in rows, rows
	_expect_error(lambda: cheque.run_step("deposit"), "cannot be given that step")
	cleared = cheque.run_step("clear")
	assert cleared["status"] == "Cleared"
	assert balance(w.notes_payable, leaf) == 0 and balance(w.bank_ledger) == -800
	# A second issued cheque comes back unpaid: the supplier's payable is reinstated.
	back = w.cheque("Issued", amount=300)
	back.submit()
	step = back.run_step("return_issued")
	assert any(
		row[0] == w.payable and row[4] == 300.0 and row[1] == w.leaves["supplier"]
		for row in gl("Journal Entry", step["voucher"])
	)
	assert balance(w.notes_payable, w.leaf_of(back)) == 0
	assert vouchers.role_account(COMPANY, "Notes Payable") == w.notes_payable
	return "ok"


@_isolated
def run_plain_accounts_check():
	"""A company that puts no Tafsili layer on its notes accounts is unaffected: no cheque account is needed anywhere."""
	w = ChequeWorld()
	for account in (w.notes_receivable, w.in_collection, w.returned, w.notes_payable, w.bank_ledger):
		_set_layers(account, {})
	cheque = w.cheque(connect=False)
	cheque.submit()
	for step in ("deposit", "collect"):
		cheque.run_step(step)
	assert (
		balance(w.notes_receivable, column="tafsili_1") == 0
		and balance(w.in_collection, column="tafsili_1") == 0
	)
	assert balance(w.bank_ledger, column="tafsili_1") == 1000
	return "ok"


@_isolated
def run_repost_check():
	"""A repost of a cheque's vouchers reproduces the person and the cheque on the notes accounts."""
	w = ChequeWorld()
	cheque = w.cheque()
	cheque.submit()
	leaf = w.leaf_of(cheque)
	step = cheque.run_step("deposit")
	before = {
		"Payment Entry": gl("Payment Entry", cheque.opening_voucher),
		"Journal Entry": gl("Journal Entry", step["voucher"]),
	}
	for voucher_type, name in (("Payment Entry", cheque.opening_voucher), ("Journal Entry", step["voucher"])):
		doc = frappe.get_doc(
			{
				"doctype": "Repost Accounting Ledger",
				"company": COMPANY,
				"delete_cancelled_entries": 1,
				"vouchers": [{"voucher_type": voucher_type, "voucher_no": name}],
			}
		).insert(ignore_permissions=True)
		in_test = frappe.in_test
		frappe.in_test = True
		try:
			doc.submit()
		finally:
			frappe.in_test = in_test
			frappe.flags.through_repost_accounting_ledger = False
	assert gl("Payment Entry", cheque.opening_voucher) == before["Payment Entry"], (
		"the payment keeps person and cheque"
	)
	assert gl("Journal Entry", step["voucher"]) == before["Journal Entry"], "the step keeps bank and cheque"
	assert balance(w.in_collection, leaf) == 1000
	return "ok"
