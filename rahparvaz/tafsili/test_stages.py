"""Checks for the hooks that run completion (slice A3): the GL Entry (stage C), the voucher (stage A), the GL dict
(stage B), the update-after-submit edit, the durable refusal log.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_stages.run_all``. Every check runs inside a
savepoint that is rolled back, in the test company.
"""

import time

import frappe
from frappe.utils import nowdate

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.memorandum.test_posting import _financial_accounts, _journal
from rahparvaz.tafsili import completion, stages
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number, _transaction_master_names
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers


def run_all():
	results = {}
	for check in (
		run_gl_entry_check,
		run_journal_entry_check,
		run_invoice_check,
		run_post_submit_check,
		run_allocation_check,
		run_payment_entry_check,
		run_system_row_check,
		run_refusal_log_check,
	):
		results[check.__name__] = check()
	return results


# --- Fixtures -----------------------------------------------------------------------------------------


def _party_account(name, account_type):
	"""A new Receivable/Payable account next to the sample one, so the sample accounts stay as they are."""
	sample = _account_by_number("110203" if account_type == "Receivable" else "210101")
	parent = frappe.db.get_value("Account", sample, "parent_account")
	return (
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


def _persons():
	"""A person group connecting customers and suppliers, a leaf for each of the sample parties, one loose leaf."""
	masters = _transaction_master_names()
	group = _group(
		COMPANY,
		"9601",
		"stage persons",
		masters=[{"master_doctype": "Customer"}, {"master_doctype": "Supplier"}],
	)
	leaves = {}
	for key, doctype in (("customer", "Customer"), ("customer_b", "Customer"), ("supplier", "Supplier")):
		leaf = _leaf(COMPANY, group.name, str(len(leaves) + 1), key)
		leaf.append("references", {"reference_doctype": doctype, "reference_name": masters[key]})
		leaf.save(ignore_permissions=True)
		leaves[key] = leaf.name
	leaves["loose"] = _leaf(COMPANY, group.name, "9", "loose").name
	return group, leaves, masters


def _gl(account, **extra):
	entry = frappe.get_doc(
		{
			"doctype": "GL Entry",
			"company": COMPANY,
			"account": account,
			"debit": 1,
			"credit": 0,
			"posting_date": nowdate(),
			"voucher_type": "Journal Entry",
			"voucher_no": "ZZ-STAGE",
			**extra,
		}
	)
	entry.flags.ignore_links = True  # the voucher is made up
	return entry


def _queued_logs():
	return len(frappe.db.after_rollback._functions)


# --- Stage C ------------------------------------------------------------------------------------------


@_isolated
def run_gl_entry_check():
	group, leaves, masters = _persons()
	receivable = _party_account("Zz Stage Receivable", "Receivable")
	_set_layers(receivable, {1: (1, [(group.name, rules.ALL, [])])})
	plain = _plain_account(COMPANY, "Zz Stage Plain GL")  # no party type: nothing to derive from
	_set_layers(plain, {1: (1, [(group.name, rules.ALL, [])])})
	party = {"party_type": "Customer", "party": masters["customer"]}

	# A row that arrives without Tafsili (Payment Entry, round-off ...) is filled from its own party.
	entry = _gl(receivable, **party).insert(ignore_permissions=True)
	assert entry.tafsili_1 == leaves["customer"], entry.tafsili_1
	# A typed leaf that agrees with the party is kept; one that contradicts it is refused ...
	assert (
		_gl(receivable, tafsili_1=leaves["customer"], **party).insert(ignore_permissions=True).tafsili_1
		== leaves["customer"]
	)
	queued = _queued_logs()
	message = _expect_error(
		lambda: _gl(receivable, tafsili_1=leaves["supplier"], **party).insert(ignore_permissions=True),
		"has the Tafsili account",
	)
	assert "Journal Entry ZZ-STAGE" in message
	_expect_error(
		lambda: _gl(receivable, tafsili_1=leaves["customer_b"], **party).insert(ignore_permissions=True),
		"belongs to",
	)
	assert _queued_logs() == queued + 2, "each refusal is queued for the durable log"
	# ... and a customer with no leaf of its own is refused with the way out; with nobody named, "nothing can fill it".
	other = frappe.get_all(
		"Customer",
		filters={"name": ["not in", [masters["customer"], masters["customer_b"]]]},
		pluck="name",
		limit=1,
	)
	assert other, "the test site needs a third customer"
	assert "create or connect" in _expect_error(
		lambda: _gl(receivable, party_type="Customer", party=other[0]).insert(ignore_permissions=True)
	)
	assert "nothing can fill" in _expect_error(lambda: _gl(plain).insert(ignore_permissions=True))

	# A repost fills but never refuses; a cancellation mirror row is left exactly as it is.
	frappe.flags.through_repost_accounting_ledger = True
	try:
		reposted = _gl(receivable, tafsili_1=leaves["supplier"], **party).insert(ignore_permissions=True)
		assert reposted.tafsili_1 == leaves["supplier"], "a repost keeps what the row holds"
		assert _gl(receivable, **party).insert(ignore_permissions=True).tafsili_1 == leaves["customer"], (
			"and still fills"
		)
		assert not _gl(plain).insert(ignore_permissions=True).tafsili_1, (
			"nothing to fill from: stays empty, no refusal"
		)
	finally:
		frappe.flags.through_repost_accounting_ledger = False
	mirror = _gl(receivable, tafsili_1=leaves["supplier"], is_cancelled=1, **party).insert(
		ignore_permissions=True
	)
	assert mirror.tafsili_1 == leaves["supplier"]
	immutable = _gl(
		receivable, tafsili_1=leaves["supplier"], remarks="On cancellation of ZZ-STAGE", **party
	).insert(ignore_permissions=True)
	assert immutable.tafsili_1 == leaves["supplier"], (
		"the immutable-ledger mirror row is recognised by its remark"
	)

	# The automatic marker: a value derived earlier is recomputed only when its keys changed. The master was
	# connected to a second group, tried first by this account, after the value was stored.
	second = _group(COMPANY, "9602", "stage persons 2", masters=[{"master_doctype": "Customer"}])
	relinked = _leaf(COMPANY, second.name, "1", "relinked")
	relinked.append("references", {"reference_doctype": "Customer", "reference_name": masters["customer"]})
	relinked.save(ignore_permissions=True)
	both = _party_account("Zz Stage Receivable GL 2", "Receivable")
	_set_layers(both, {1: (1, [(second.name, rules.ALL, []), (group.name, rules.ALL, [])])})
	first_keys = stages.gl_keys(_gl(both, **party))
	kept = _gl(both, tafsili_1=leaves["customer"], _tafsili_auto=1, _tafsili_keys=first_keys, **party)
	assert kept.insert(ignore_permissions=True).tafsili_1 == leaves["customer"], (
		"unchanged keys: the stored automatic leaf stays"
	)
	changed = _gl(
		both, tafsili_1=leaves["customer"], _tafsili_auto=1, _tafsili_keys="x" + first_keys, **party
	)
	assert changed.insert(ignore_permissions=True).tafsili_1 == relinked.name, (
		"changed keys: recomputed from the row"
	)

	# A value in a layer the account lacks is dropped at the GL (a copy ERPNext made), not refused.
	copied = _gl(receivable, tafsili_2=leaves["customer"], **party).insert(ignore_permissions=True)
	assert not copied.tafsili_2 and copied.tafsili_1 == leaves["customer"]
	return "ok"


# --- Stage A and B: a Journal Entry ----------------------------------------------------------------------


def _journal_with(account, party_type, party, amount=100, **row):
	cash = _account_by_number("110202")
	doc = frappe.new_doc("Journal Entry")
	doc.update(
		{
			"company": COMPANY,
			"posting_date": nowdate(),
			"voucher_type": "Journal Entry",
			"user_remark": "zz stage test",
		}
	)
	doc.append(
		"accounts",
		{
			"account": account,
			"party_type": party_type,
			"party": party,
			"debit_in_account_currency": amount if party_type == "Customer" else 0,
			"credit_in_account_currency": 0 if party_type == "Customer" else amount,
			**row,
		},
	)
	doc.append(
		"accounts",
		{
			"account": cash,
			"debit_in_account_currency": 0 if party_type == "Customer" else amount,
			"credit_in_account_currency": amount if party_type == "Customer" else 0,
		},
	)
	return doc


@_isolated
def run_journal_entry_check():
	group, leaves, masters = _persons()
	receivable = _party_account("Zz Stage Receivable 2", "Receivable")
	_set_layers(receivable, {1: (1, [(group.name, rules.ALL, [])])})

	# Stage A: derived from the party, stored on the row with its automatic bit, carried to the GL (stage B).
	doc = _journal_with(receivable, "Customer", masters["customer"])
	doc.insert(ignore_permissions=True)
	row = doc.accounts[0]
	assert row.tafsili_1 == leaves["customer"] and row.tafsili_auto == 1, (row.tafsili_1, row.tafsili_auto)
	assert not doc.accounts[1].tafsili_1 and doc.accounts[1].tafsili_auto == 0
	doc.submit()
	gl = frappe.get_all(
		"GL Entry",
		filters={"voucher_no": doc.name, "account": receivable, "is_cancelled": 0},
		fields=["tafsili_1"],
	)
	assert [r.tafsili_1 for r in gl] == [leaves["customer"]]

	# A copy with another party recomputes the automatic cell (design 4.2 step 0); a typed cell is never recomputed.
	copy = frappe.copy_doc(doc)
	copy.accounts[0].party = masters["customer_b"]
	copy.insert(ignore_permissions=True)
	assert copy.accounts[0].tafsili_1 == leaves["customer_b"], "the copy follows its own party"
	typed = _journal_with(receivable, "Customer", masters["customer"], tafsili_1=leaves["loose"])
	_expect_error(typed.insert, "has the Tafsili account")  # (b): the master has a leaf in this group
	typed2 = _journal_with(receivable, "Customer", masters["customer"], tafsili_1=leaves["customer"])
	typed2.insert(ignore_permissions=True)
	assert typed2.accounts[0].tafsili_auto == 0, "a typed cell stays typed"
	typed2.accounts[0].party = masters["customer_b"]
	_expect_error(typed2.save, "belongs to")  # (a): the typed leaf now belongs to another customer

	# The message names the row; a party without a leaf is told how to proceed.
	other = frappe.get_all(
		"Customer",
		filters={"name": ["not in", [masters["customer"], masters["customer_b"]]]},
		pluck="name",
		limit=1,
	)[0]
	message = _expect_error(_journal_with(receivable, "Customer", other).insert, "create or connect")
	assert message.startswith("Row 1")

	# A mandatory layer with no party and no leaf cannot be filled by anything.
	cash2 = _plain_account(COMPANY, "Zz Stage Plain")
	_set_layers(cash2, {1: (1, [(group.name, rules.ALL, [])])})
	nothing = frappe.new_doc("Journal Entry")
	nothing.update({"company": COMPANY, "posting_date": nowdate(), "voucher_type": "Journal Entry"})
	nothing.append("accounts", {"account": cash2, "debit_in_account_currency": 5})
	nothing.append("accounts", {"account": _account_by_number("110202"), "credit_in_account_currency": 5})
	_expect_error(nothing.insert, "nothing can fill")

	# A layer the account lacks is refused at the voucher (a user error), unlike at the GL.
	plain = _journal_with(_account_by_number("110202"), "Customer", None)  # no layers on cash
	plain.accounts[0].party_type = None
	plain.accounts[0].tafsili_1 = leaves["customer"]
	_expect_error(plain.insert, "no Tafsili layer 1")

	# The default leaf under the layer's own setting.
	doc_account = frappe.get_doc("Account", receivable)
	doc_account.tafsili_layers[0].default_leaf = leaves["loose"]
	doc_account.tafsili_layers[0].if_master_has_no_leaf = rules.USE_DEFAULT
	doc_account.save(ignore_permissions=True)
	defaulted = _journal_with(receivable, "Customer", other)
	defaulted.insert(ignore_permissions=True)
	assert defaulted.accounts[0].tafsili_1 == leaves["loose"] and defaulted.accounts[0].tafsili_auto == 1
	return "ok"


# --- Invoices (header and rows) --------------------------------------------------------------------------


def _sales_invoice(customer, receivable, rate=1000, **extra):
	masters = _transaction_master_names()
	return frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": COMPANY,
			"customer": customer,
			"debit_to": receivable,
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
					"income_account": _account_by_number("410101"),
					"expense_account": _account_by_number("510101"),
					"cost_center": masters["cost_center"],
				}
			],
			**extra,
		}
	)


@_isolated
def run_invoice_check():
	group, leaves, masters = _persons()
	receivable = _party_account("Zz Stage Receivable 3", "Receivable")
	_set_layers(receivable, {1: (1, [(group.name, rules.ALL, [])])})
	payable = _party_account("Zz Stage Payable", "Payable")
	_set_layers(payable, {1: (1, [(group.name, rules.ALL, [])])})

	# Sales Invoice: the receivable header is completed from the customer, the posted row carries it.
	invoice = _sales_invoice(masters["customer"], receivable)
	invoice.insert(ignore_permissions=True)
	assert invoice.receivable_tafsili_1 == leaves["customer"] and invoice.receivable_tafsili_auto == 1
	invoice.submit()
	rows = {
		r.account: r
		for r in frappe.get_all(
			"GL Entry",
			filters={"voucher_no": invoice.name, "is_cancelled": 0},
			fields=["account", "tafsili_1"],
		)
	}
	assert rows[receivable].tafsili_1 == leaves["customer"]
	assert not rows[_account_by_number("410101")].tafsili_1, "an account without the layer carries nothing"
	invoice.cancel()
	mirror = frappe.get_all(
		"GL Entry",
		filters={"voucher_no": invoice.name, "account": receivable},
		fields=["tafsili_1", "is_cancelled"],
	)
	assert mirror and all(r.tafsili_1 == leaves["customer"] for r in mirror), "cancellation keeps the history"

	# Another customer without a leaf: refused at the header with the way out; a typed contradiction too.
	other = frappe.get_all(
		"Customer",
		filters={"name": ["not in", [masters["customer"], masters["customer_b"]]]},
		pluck="name",
		limit=1,
	)[0]
	message = _expect_error(_sales_invoice(other, receivable).insert, "create or connect")
	assert message.startswith("Receivable")
	_expect_error(
		_sales_invoice(masters["customer"], receivable, receivable_tafsili_1=leaves["customer_b"]).insert,
		"belongs to",
	)

	# The same invoice copied to another customer recomputes the automatic header cell (the marker is not copied
	# on a header, so a copy starts typed-empty and derives again).
	copy = frappe.copy_doc(invoice)
	copy.customer = masters["customer_b"]
	copy.insert(ignore_permissions=True)
	assert copy.receivable_tafsili_1 == leaves["customer_b"]

	# Purchase Invoice: the payable header from the supplier.
	purchase = frappe.get_doc(
		{
			"doctype": "Purchase Invoice",
			"company": COMPANY,
			"supplier": masters["supplier"],
			"credit_to": payable,
			"currency": "IRR",
			"conversion_rate": 1,
			"posting_date": nowdate(),
			"bill_no": "ZZ-1",
			"bill_date": nowdate(),
			"due_date": nowdate(),
			"items": [
				{
					"item_code": masters["service_item"],
					"qty": 1,
					"rate": 500,
					"warehouse": masters["warehouse"],
					"expense_account": _account_by_number("510101"),
					"cost_center": masters["cost_center"],
				}
			],
		}
	)
	purchase.insert(ignore_permissions=True)
	assert purchase.payable_tafsili_1 == leaves["supplier"] and purchase.payable_tafsili_auto == 1
	purchase.submit()
	paid = frappe.get_all(
		"GL Entry",
		filters={"voucher_no": purchase.name, "account": payable, "is_cancelled": 0},
		pluck="tafsili_1",
	)
	assert paid == [leaves["supplier"]]
	return "ok"


# --- A submitted Journal Entry whose cost center changes -------------------------------------------------


def _cost_centers(count):
	root = frappe.db.get_value("Company", COMPANY, "cost_center")
	parent = frappe.db.get_value("Cost Center", root, "parent_cost_center") or root
	names = []
	for index in range(count):
		names.append(
			frappe.get_doc(
				{
					"doctype": "Cost Center",
					"cost_center_name": f"Zz stage cc {index}",
					"parent_cost_center": parent,
					"company": COMPANY,
					"is_group": 0,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	return names


def _cost_center_world(count=3):
	group = _group(COMPANY, "9611", "stage cost centers", masters=[{"master_doctype": "Cost Center"}])
	centers = _cost_centers(count)
	leaves = []
	for index, center in enumerate(centers):
		leaf = _leaf(COMPANY, group.name, str(index + 1), f"cc {index}")
		leaf.append("references", {"reference_doctype": "Cost Center", "reference_name": center})
		leaf.save(ignore_permissions=True)
		leaves.append(leaf.name)
	expense = (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": "Zz Stage Expense",
				"is_group": 0,
				"parent_account": frappe.db.get_value(
					"Account", _account_by_number("510101"), "parent_account"
				),
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
	_set_layers(expense, {1: (1, [(group.name, rules.ALL, [])])})
	return group, centers, leaves, expense


def _expense_journal(expense, center, amount=100):
	doc = frappe.new_doc("Journal Entry")
	doc.update({"company": COMPANY, "posting_date": nowdate(), "voucher_type": "Journal Entry"})
	doc.append("accounts", {"account": expense, "cost_center": center, "debit_in_account_currency": amount})
	doc.append("accounts", {"account": _account_by_number("110202"), "credit_in_account_currency": amount})
	return doc


@_isolated
def run_post_submit_check():
	_centers_group, centers, leaves, expense = _cost_center_world(2)
	doc = _expense_journal(expense, centers[0])
	doc.insert(ignore_permissions=True)
	assert doc.accounts[0].tafsili_1 == leaves[0] and doc.accounts[0].tafsili_auto == 1
	doc.submit()

	in_test = frappe.in_test
	frappe.in_test = True  # ERPNext reposts in the foreground in tests (the repost job is otherwise queued)
	try:
		edited = frappe.get_doc("Journal Entry", doc.name)
		edited.accounts[0].cost_center = centers[1]
		edited.save(ignore_permissions=True)
		gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_no": doc.name, "account": expense, "is_cancelled": 0},
			fields=["cost_center", "tafsili_1"],
		)
		assert [(r.cost_center, r.tafsili_1) for r in gl] == [(centers[1], leaves[1])], gl
		assert frappe.db.get_value("Journal Entry Account", edited.accounts[0].name, "tafsili_1") == leaves[1]
		# A typed cell on a submitted voucher cannot be edited (the correction document is the way): the row did not
		# move, so it is left alone and Frappe's own rule refuses the change.
		typed = frappe.get_doc("Journal Entry", doc.name)
		typed.accounts[0].tafsili_1 = leaves[0]
		_expect_error(lambda: typed.save(ignore_permissions=True), "after submission")
		# A typed cell of a layer no master explains: the standard "not allowed after submission" refusal.
		manual = _group(COMPANY, "9612", "stage manual")
		first, second = _leaf(COMPANY, manual.name, "1", "a"), _leaf(COMPANY, manual.name, "2", "b")
		free = _plain_account(COMPANY, "Zz Stage Free")
		_set_layers(free, {1: (0, [(manual.name, rules.ALL, [])])})
		plain = frappe.new_doc("Journal Entry")
		plain.update({"company": COMPANY, "posting_date": nowdate(), "voucher_type": "Journal Entry"})
		plain.append("accounts", {"account": free, "debit_in_account_currency": 7, "tafsili_1": first.name})
		plain.append("accounts", {"account": _account_by_number("110202"), "credit_in_account_currency": 7})
		plain.insert(ignore_permissions=True)
		plain.submit()
		again = frappe.get_doc("Journal Entry", plain.name)
		again.accounts[0].tafsili_1 = second.name
		_expect_error(lambda: again.save(ignore_permissions=True), "after submission")
	finally:
		frappe.in_test = in_test
		frappe.flags.through_repost_accounting_ledger = False
	return "ok"


# --- Cost-center allocation --------------------------------------------------------------------------------


@_isolated
def run_allocation_check():
	_centers_group, centers, leaves, expense = _cost_center_world(3)
	pool, part_a, part_b = centers
	allocation = frappe.get_doc(
		{
			"doctype": "Cost Center Allocation",
			"company": COMPANY,
			"main_cost_center": pool,
			"valid_from": nowdate(),
			"allocation_percentages": [
				{"cost_center": part_a, "percentage": 60},
				{"cost_center": part_b, "percentage": 40},
			],
		}
	).insert(ignore_permissions=True)
	allocation.submit()
	assert completion.has_active_allocation(COMPANY, nowdate(), pool)

	# The pooled cost center has a leaf of its own: stage A defers the cell, ERPNext splits the row, and each
	# part is derived from its own cost center (design 4.4).
	doc = _expense_journal(expense, pool, 100)
	doc.insert(ignore_permissions=True)
	assert not doc.accounts[0].tafsili_1, "deferred at the voucher"
	doc.submit()
	gl = frappe.get_all(
		"GL Entry",
		filters={"voucher_no": doc.name, "account": expense, "is_cancelled": 0},
		fields=["cost_center", "tafsili_1", "debit"],
		order_by="debit desc",
	)
	assert {(r.cost_center, r.tafsili_1) for r in gl} == {(part_a, leaves[1]), (part_b, leaves[2])}, gl
	# A leaf typed for the pooled center would reach every part: refused as a contradiction.
	typed = _expense_journal(expense, pool, 100)
	typed.accounts[0].tafsili_1 = leaves[0]
	typed.insert(ignore_permissions=True)
	_expect_error(typed.submit, "belongs to")
	return "ok"


# --- Payment Entry ---------------------------------------------------------------------------------------------


@_isolated
def run_payment_entry_check():
	"""A voucher with no Tafsili columns at all: the GL Entry stage derives the person from the party."""
	group, leaves, masters = _persons()
	receivable = _party_account("Zz Stage Receivable 4", "Receivable")
	_set_layers(receivable, {1: (1, [(group.name, rules.ALL, [])])})
	cash = _account_by_number("110202")
	payment = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": "Receive",
			"company": COMPANY,
			"posting_date": nowdate(),
			"party_type": "Customer",
			"party": masters["customer"],
			"paid_from": receivable,
			"paid_to": cash,
			"paid_amount": 100,
			"received_amount": 100,
			"source_exchange_rate": 1,
			"target_exchange_rate": 1,
			"reference_no": "ZZ-1",
			"reference_date": nowdate(),
		}
	)
	payment.insert(ignore_permissions=True)
	payment.submit()
	rows = {
		r.account: r.tafsili_1
		for r in frappe.get_all(
			"GL Entry",
			filters={"voucher_no": payment.name, "is_cancelled": 0},
			fields=["account", "tafsili_1"],
		)
	}
	assert rows[receivable] == leaves["customer"], rows
	assert not rows[cash]
	payment.cancel()
	assert all(
		r.tafsili_1 == leaves["customer"]
		for r in frappe.get_all(
			"GL Entry", filters={"voucher_no": payment.name, "account": receivable}, fields=["tafsili_1"]
		)
	)
	return "ok"


# --- A row ERPNext builds for a system account (design walkthrough 6) -----------------------------------------------


@_isolated
def run_system_row_check():
	"""Round-off, exchange or write-off rows carry a cost center the company may have no Tafsili account for.

	With the layer's setting "use the default leaf" the row is filled; with the default setting (refuse, for a
	mandatory layer) it is refused and the message names the account. Nothing is posted to a default by itself.
	"""
	group, centers, leaves, _expense = _cost_center_world(2)
	free_center = (
		frappe.get_doc(
			{
				"doctype": "Cost Center",
				"cost_center_name": "Zz stage cc free",
				"company": COMPANY,
				"is_group": 0,
				"parent_cost_center": frappe.db.get_value("Cost Center", centers[0], "parent_cost_center"),
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
	general = _group(COMPANY, "9613", "stage general")
	default = _leaf(COMPANY, general.name, "1", "other")
	system = _plain_account(COMPANY, "Zz Stage Round Off")
	doc = _set_layers(system, {1: (1, [(group.name, rules.ALL, []), (general.name, rules.ALL, [])])})
	doc.tafsili_layers[0].default_leaf = default.name
	doc.save(ignore_permissions=True)

	def row(center):
		return _gl(system, cost_center=center).insert(ignore_permissions=True)

	# Refuse (the default for a mandatory layer): a cost center without a Tafsili account stops the document.
	message = _expect_error(lambda: row(free_center), "create or connect")
	assert system in message or "Zz stage cc free" in message
	assert row(centers[0]).tafsili_1 == leaves[0], "a cost center with a leaf is derived as usual"
	# Use the default leaf: the same row is filled with it, and still derived where the cost center has a leaf.
	doc.reload()
	doc.tafsili_layers[0].if_master_has_no_leaf = rules.USE_DEFAULT
	doc.save(ignore_permissions=True)
	assert row(free_center).tafsili_1 == default.name
	assert row(centers[1]).tafsili_1 == leaves[1]
	assert _gl(system).insert(ignore_permissions=True).tafsili_1 == default.name, (
		"a row with no cost center at all"
	)
	return "ok"


# --- The durable log -------------------------------------------------------------------------------------------


def run_refusal_log_check():
	"""A refusal that ends in a real rollback (a job that failed) leaves a row in the Tafsili Refusal Log.

	This one is not wrapped in a savepoint: the rollback has to be the real thing. It starts and ends clean.
	"""
	frappe.db.rollback()
	frappe.db.delete("Tafsili Refusal Log", {"voucher_no": "ZZ-LOG"})
	frappe.db.commit()
	try:
		group, _leaves, _masters = _persons()
		plain = _plain_account(COMPANY, "Zz Stage Log")
		_set_layers(plain, {1: (1, [(group.name, rules.ALL, [])])})
		entry = _gl(plain, voucher_no="ZZ-LOG")
		_expect_error(lambda: entry.insert(ignore_permissions=True), "nothing can fill")
		frappe.db.rollback()  # what Frappe does when the job fails: the callback then queues the log row
		for _attempt in range(60):  # a background worker writes it
			rows = frappe.get_all(
				"Tafsili Refusal Log",
				filters={"voucher_no": "ZZ-LOG"},
				fields=["company", "voucher_type", "account", "layer", "code", "message", "user"],
			)
			if rows:
				break
			frappe.db.rollback()  # a fresh read sees the worker's commit
			time.sleep(0.5)
		assert len(rows) == 1, rows
		row = rows[0]
		assert row.company == COMPANY and row.layer == 1 and row.code == "mandatory_no_source"
		assert "nothing can fill" in row.message and row.account.startswith("Zz Stage Log")
		assert not frappe.db.exists("Account", plain), "the failed transaction itself stayed rolled back"
	finally:
		frappe.db.delete("Tafsili Refusal Log", {"voucher_no": "ZZ-LOG"})
		frappe.db.commit()
	return "ok"
