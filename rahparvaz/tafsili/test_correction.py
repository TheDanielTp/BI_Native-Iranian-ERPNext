"""Checks for the Tafsili Correction document (slice B4): replace, merge, move, with preview, approval, tie-out, reversal.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_correction.run_all``. Every check runs in a savepoint in the
test company.
"""

import json

import frappe
from frappe.utils import add_days, nowdate

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili import correction
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number, _transaction_master_names
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers
from rahparvaz.tafsili.test_stages import _party_account


def run_all():
	results = {}
	for check in (
		run_replace_check,
		run_blocked_lines_check,
		run_merge_check,
		run_move_check,
		run_header_rules_check,
		run_role_and_reversal_check,
		run_partial_and_repost_check,
		run_memorandum_check,
	):
		results[check.__name__] = check()
	return results


# --- Fixtures ------------------------------------------------------------------------------------------------------------------


class World:
	"""A manual persons group (no master connected, so postings carry what was typed) and accounts that use it."""

	def __init__(self):
		self.group = _group(COMPANY, "9631", "correction persons")
		self.wrong = _leaf(COMPANY, self.group.name, "1", "wrong person").name
		self.right = _leaf(COMPANY, self.group.name, "2", "right person").name
		self.other = _leaf(COMPANY, self.group.name, "3", "another person").name
		self.cash = _account_by_number("110202")
		self.asset = _plain_account(COMPANY, "Zz Correction Asset")
		_set_layers(self.asset, {1: (1, [(self.group.name, rules.ALL, [])])})
		self.receivable = _party_account("Zz Correction Receivable", "Receivable")
		_set_layers(self.receivable, {1: (1, [(self.group.name, rules.ALL, [])])})

	def journal(self, leaf, amount, account=None, days=0):
		doc = frappe.new_doc("Journal Entry")
		doc.update(
			{"company": COMPANY, "posting_date": add_days(nowdate(), -days), "voucher_type": "Journal Entry"}
		)
		doc.append(
			"accounts",
			{"account": account or self.asset, "debit_in_account_currency": amount, "tafsili_1": leaf},
		)
		doc.append("accounts", {"account": self.cash, "credit_in_account_currency": amount})
		doc.insert(ignore_permissions=True)
		doc.submit()
		return doc

	def invoice(self, leaf, rate=500):
		masters = _transaction_master_names()
		doc = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": masters["customer"],
				"debit_to": self.receivable,
				"receivable_tafsili_1": leaf,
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
			}
		).insert(ignore_permissions=True)
		doc.submit()
		return doc


def _refused(function, fragment):
	"""The operation must be refused, and (as in a real request) leaves nothing behind."""
	frappe.db.savepoint("refused")
	try:
		return _expect_error(function, fragment)
	finally:
		frappe.db.rollback(save_point="refused")


def _correction(w, kind="Replace", from_leaf=None, to_leaf=None, **extra):
	return frappe.get_doc(
		{
			"doctype": "Tafsili Correction",
			"company": COMPANY,
			"correction_type": kind,
			"posting_date": nowdate(),
			"reason": "wrong person typed",
			"from_leaf": from_leaf or w.wrong,
			"to_leaf": to_leaf or w.right,
			**extra,
		}
	)


def _ledger(voucher_no, account=None):
	filters = {"voucher_no": voucher_no, "is_cancelled": 0}
	if account:
		filters["account"] = account
	return sorted(
		(r.account, r.tafsili_1 or "", r.debit, r.credit)
		for r in frappe.get_all(
			"GL Entry", filters=filters, fields=["account", "tafsili_1", "debit", "credit"]
		)
	)


def _amounts(voucher_no):
	return sorted(
		(r.account, r.debit, r.credit)
		for r in frappe.get_all(
			"GL Entry", filters={"voucher_no": voucher_no}, fields=["account", "debit", "credit"]
		)
	)


# --- Checks ----------------------------------------------------------------------------------------------------------------------


@_isolated
def run_replace_check():
	w = World()
	first, second = w.journal(w.wrong, 100), w.journal(w.wrong, 200, days=1)
	good = w.journal(w.other, 300)
	invoice = w.invoice(w.wrong)
	amounts = {doc.name: _amounts(doc.name) for doc in (first, second, good, invoice)}

	doc = _correction(w)
	doc.insert(ignore_permissions=True)
	result = doc.build_preview()
	assert result == {"lines": 3, "blocked": 0}, result  # two journal rows and the invoice's receivable row
	assert {line.voucher_no for line in doc.lines} == {first.name, second.name, invoice.name}
	assert doc.line_count == 3 and not doc.blocked_count
	before = json.loads(doc.tie_out)["before"]
	assert before[f"{w.asset}|1|{w.wrong}"] == [300.0, 0.0], before
	doc.submit()

	# The ledger, the voucher rows and the invoice's header all carry the right person now; nothing else moved.
	assert [row[1] for row in _ledger(first.name, w.asset)] == [w.right]
	assert [row[1] for row in _ledger(invoice.name, w.receivable)] == [w.right]
	assert [row[1] for row in _ledger(good.name, w.asset)] == [w.other], "other postings are left alone"
	assert (
		frappe.db.get_value("Journal Entry Account", {"parent": first.name, "account": w.asset}, "tafsili_1")
		== w.right
	)
	assert frappe.db.get_value("Sales Invoice", invoice.name, "receivable_tafsili_1") == w.right
	for voucher, expected in amounts.items():
		assert _amounts(voucher) == expected, "amounts are never touched"
	tie = json.loads(frappe.db.get_value("Tafsili Correction", doc.name, "tie_out"))
	assert (
		tie["after"][f"{w.asset}|1|{w.right}"] == [300.0, 0.0]
		and f"{w.asset}|1|{w.wrong}" not in tie["after"]
	)
	assert frappe.db.exists(
		"Comment",
		{
			"reference_doctype": "Journal Entry",
			"reference_name": first.name,
			"content": ["like", "%" + doc.name + "%"],
		},
	)
	# The correction's own record is complete: old and new values of every line.
	assert all(line.old_leaf == w.wrong and line.new_leaf == w.right for line in doc.lines)

	# Cancelling puts every line back.
	doc.cancel()
	assert [row[1] for row in _ledger(first.name, w.asset)] == [w.wrong]
	assert (
		frappe.db.get_value("Journal Entry Account", {"parent": first.name, "account": w.asset}, "tafsili_1")
		== w.wrong
	)
	assert frappe.db.get_value("Sales Invoice", invoice.name, "receivable_tafsili_1") == w.wrong
	return "ok"


@_isolated
def run_blocked_lines_check():
	w = World()
	old, recent = w.journal(w.wrong, 100, days=40), w.journal(w.wrong, 200)
	# An account whose layer lists only some accounts: the new one is not accepted there.
	narrow = _plain_account(COMPANY, "Zz Correction Narrow")
	_set_layers(narrow, {1: (1, [(w.group.name, rules.ONLY, [w.wrong])])})
	locked = w.journal(w.wrong, 50, account=narrow)
	doc = _correction(w)
	doc.insert(ignore_permissions=True)
	doc.build_preview()
	problems = {line.voucher_no: line.problem for line in doc.lines}
	assert problems[locked.name] and "does not accept" in problems[locked.name]
	assert not problems[old.name] and not problems[recent.name]
	assert doc.blocked_count == 1
	_expect_error(doc.submit, "cannot be corrected")
	# Untick the blocked line: the rest goes through.
	doc.reload()
	for line in doc.lines:
		if line.voucher_no == locked.name:
			line.apply = 0
	doc.save()
	assert doc.blocked_count == 0
	doc.submit()
	assert [row[1] for row in _ledger(old.name, w.asset)] == [w.right]
	assert [row[1] for row in _ledger(locked.name, narrow)] == [w.wrong], "an unticked line is not changed"

	# A frozen period: postings on or before the frozen date cannot be corrected, whoever asks.
	w.journal(w.other, 70)
	frappe.db.set_value("Company", COMPANY, "accounts_frozen_till_date", add_days(nowdate(), 1))
	doc2 = _correction(w, from_leaf=w.other, to_leaf=w.right)
	doc2.insert(ignore_permissions=True)
	doc2.build_preview()
	assert doc2.lines and all(line.problem for line in doc2.lines), [line.problem for line in doc2.lines]
	assert recent
	return "ok"


@_isolated
def run_merge_check():
	w = World()
	a = _leaf(COMPANY, w.group.name, "10", "duplicate a").name
	b = _leaf(COMPANY, w.group.name, "11", "duplicate b").name
	customers = frappe.get_all("Customer", pluck="name", limit=2)
	group_leaf = frappe.get_doc("Tafsili Group", w.group.name)
	group_leaf.append("masters", {"master_doctype": "Customer"})
	group_leaf.save(ignore_permissions=True)
	doc_a = frappe.get_doc("Tafsili Leaf", a)
	doc_a.append("references", {"reference_doctype": "Customer", "reference_name": customers[0]})
	doc_a.save(ignore_permissions=True)
	# Accounts: one accepts everything, one lists only a, one has a as its default leaf.
	listed = _plain_account(COMPANY, "Zz Correction Listed")
	_set_layers(listed, {1: (0, [(w.group.name, rules.ONLY, [a])])})
	defaulted = _plain_account(COMPANY, "Zz Correction Defaulted")
	account = _set_layers(defaulted, {1: (0, [(w.group.name, rules.ALL, [])])})
	account.tafsili_layers[0].default_leaf = a
	account.save(ignore_permissions=True)
	v1, v2, v3 = w.journal(a, 100), w.journal(a, 200, account=listed), w.journal(b, 50)

	doc = _correction(w, "Merge", a, b)
	doc.insert(ignore_permissions=True)
	assert doc.build_preview()["blocked"] == 0, [line.problem for line in doc.lines]
	doc.submit()
	assert [row[1] for row in _ledger(v1.name, w.asset)] == [b] and [
		row[1] for row in _ledger(v2.name, listed)
	] == [b]
	assert [row[1] for row in _ledger(v3.name, w.asset)] == [b]
	assert frappe.db.get_value("Tafsili Leaf", a, "disabled") == 1, "the merged-away account is disabled"
	assert [r.reference_name for r in frappe.get_doc("Tafsili Leaf", b).references] == [customers[0]], (
		"its connections join the survivor"
	)
	assert not frappe.get_doc("Tafsili Leaf", a).references
	assert frappe.db.get_value("Account Tafsili Leaf", {"parent": listed}, "tafsili_leaf") == b, (
		"an Only Selected list names the survivor"
	)
	assert frappe.db.get_value("Account Tafsili Layer", {"parent": defaulted}, "default_leaf") == b
	assert not rules.leaf_in_use(a), "nothing uses the merged-away account any more"

	doc.cancel()
	assert [row[1] for row in _ledger(v1.name, w.asset)] == [a]
	assert frappe.db.get_value("Tafsili Leaf", a, "disabled") == 0
	assert [r.reference_name for r in frappe.get_doc("Tafsili Leaf", a).references] == [customers[0]]
	assert not frappe.get_doc("Tafsili Leaf", b).references
	assert frappe.db.get_value("Account Tafsili Leaf", {"parent": listed}, "tafsili_leaf") == a
	assert frappe.db.get_value("Account Tafsili Layer", {"parent": defaulted}, "default_leaf") == a
	return "ok"


@_isolated
def run_move_check():
	w = World()
	other_group = _group(COMPANY, "9632", "correction right group")
	misplaced = _leaf(COMPANY, w.group.name, "20", "misplaced").name
	proper = _leaf(COMPANY, other_group.name, "1", "proper").name
	voucher = w.journal(misplaced, 120)
	# The account lists only the wrong group: the new account is not accepted until the account lists the right one.
	doc = _correction(w, "Move", misplaced, proper)
	doc.insert(ignore_permissions=True)
	doc.build_preview()
	assert doc.blocked_count == 1 and "does not accept" in doc.lines[0].problem
	doc.delete()
	account = frappe.get_doc("Account", w.asset)
	account.append(
		"tafsili_targets", {"layer_number": 1, "tafsili_group": other_group.name, "leaf_scope": rules.ALL}
	)
	account.save(ignore_permissions=True)
	doc = _correction(w, "Move", misplaced, proper)
	doc.insert(ignore_permissions=True)
	assert doc.build_preview()["blocked"] == 0
	doc.submit()
	assert [row[1] for row in _ledger(voucher.name, w.asset)] == [proper]
	assert (
		not rules.leaf_in_use(misplaced)
		or frappe.db.exists("Account Tafsili Leaf", {"tafsili_leaf": misplaced}) is None
	)
	return "ok"


@_isolated
def run_header_rules_check():
	w = World()
	same_group = _correction(w, from_leaf=w.wrong, to_leaf=w.wrong)
	_expect_error(same_group.insert, "must be different")
	other_group = _group(COMPANY, "9633", "correction elsewhere")
	elsewhere = _leaf(COMPANY, other_group.name, "1", "elsewhere").name
	_expect_error(_correction(w, "Merge", w.wrong, elsewhere).insert, "same group")
	_expect_error(_correction(w, "Move", w.wrong, w.right).insert, "wrong group")
	other_company = frappe.db.get_value("Company", {"name": ["!=", COMPANY]}, "name")
	foreign = _leaf(other_company, _group(other_company, "9634", "foreign").name, "1", "foreign").name
	_expect_error(_correction(w, to_leaf=foreign).insert, "must belong to company")
	_expect_error(_correction(w, layer=9).insert, "numbered 1 to")
	empty = _correction(w).insert(ignore_permissions=True)
	_expect_error(empty.submit, "Preview the postings")
	return "ok"


@_isolated
def run_role_and_reversal_check():
	w = World()
	voucher = w.journal(w.wrong, 100)
	doc = _correction(w)
	doc.insert(ignore_permissions=True)
	doc.build_preview()
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": "zz.corrector@example.com",
			"first_name": "Corrector",
			"send_welcome_email": 0,
			"roles": [{"role": "Accounts User"}],
		}
	).insert(ignore_permissions=True)
	frappe.set_user(user.name)
	try:
		_expect_error(lambda: frappe.get_doc("Tafsili Correction", doc.name).submit(), "")
	finally:
		frappe.set_user("Administrator")
	assert correction.correction_role() == "Accounts Manager"
	frappe.db.set_value("Tafsili Settings", None, "correction_role", "System Manager")
	assert correction.correction_role() == "System Manager"
	frappe.db.set_value("Tafsili Settings", None, "correction_role", None)
	doc.reload()
	doc.submit()
	# A later change to the ledger row stops the reversal: undo that first.
	row = frappe.db.get_value(
		"GL Entry", {"voucher_no": voucher.name, "account": w.asset, "is_cancelled": 0}, "name"
	)
	frappe.db.set_value("GL Entry", row, "tafsili_1", w.other)
	_refused(doc.cancel, "cannot be reversed")
	frappe.db.set_value("GL Entry", row, "tafsili_1", w.right)
	doc.reload()
	doc.cancel()
	assert [r[1] for r in _ledger(voucher.name, w.asset)] == [w.wrong]
	return "ok"


@_isolated
def run_partial_and_repost_check():
	"""A voucher whose rows are only partly corrected keeps its typed rows; a repost reproduces a full correction."""
	w = World()
	doc_one = frappe.new_doc("Journal Entry")
	doc_one.update({"company": COMPANY, "posting_date": nowdate(), "voucher_type": "Journal Entry"})
	doc_one.append("accounts", {"account": w.asset, "debit_in_account_currency": 40, "tafsili_1": w.wrong})
	doc_one.append("accounts", {"account": w.asset, "debit_in_account_currency": 60, "tafsili_1": w.wrong})
	doc_one.append("accounts", {"account": w.cash, "credit_in_account_currency": 100})
	doc_one.insert(ignore_permissions=True)
	doc_one.submit()
	correction_doc = _correction(w)
	correction_doc.insert(ignore_permissions=True)
	correction_doc.build_preview()
	assert correction_doc.line_count == 2
	correction_doc.lines[1].apply = 0
	correction_doc.save()
	correction_doc.submit()
	rows = frappe.db.sql(
		"select tafsili_1 from `tabJournal Entry Account` where parent = %s and account = %s order by idx",
		(doc_one.name, w.asset),
	)
	assert [r[0] for r in rows] == [w.wrong, w.wrong], (
		"a ledger row of the account kept the old one: the voucher rows stay as typed"
	)
	correction_doc.cancel()

	# A full correction, then a repost: the voucher rows carry the correction, so the ledger is rebuilt the same.
	full = _correction(w)
	full.insert(ignore_permissions=True)
	full.build_preview()
	full.submit()
	before = _ledger(doc_one.name, w.asset)
	assert [r[1] for r in before] == [w.right, w.right]
	repost = frappe.get_doc(
		{
			"doctype": "Repost Accounting Ledger",
			"company": COMPANY,
			"delete_cancelled_entries": 1,
			"vouchers": [{"voucher_type": "Journal Entry", "voucher_no": doc_one.name}],
		}
	).insert(ignore_permissions=True)
	in_test = frappe.in_test
	frappe.in_test = True
	try:
		repost.submit()
	finally:
		frappe.in_test = in_test
		frappe.flags.through_repost_accounting_ledger = False
	assert _ledger(doc_one.name, w.asset) == before
	return "ok"


@_isolated
def run_memorandum_check():
	from rahparvaz.memorandum.test_memorandum import _account as memorandum_account
	from rahparvaz.memorandum.test_posting import _memo_pair

	w = World()
	guarantee, contra = _memo_pair(COMPANY, "correction")
	_set_layers(guarantee, {1: (0, [(w.group.name, rules.ALL, [])])})
	doc = frappe.new_doc("Journal Entry")
	doc.update({"company": COMPANY, "posting_date": nowdate(), "voucher_type": "Journal Entry"})
	doc.append("memorandum_accounts", {"account": guarantee, "debit": 500, "tafsili_1": w.wrong})
	doc.append("memorandum_accounts", {"account": contra, "credit": 500})
	doc.insert(ignore_permissions=True)
	doc.submit()
	rows = frappe.get_all(
		"Memorandum Ledger Entry",
		filters={"voucher_no": doc.name, "account": guarantee, "is_cancelled": 0},
		fields=["tafsili_1"],
	)
	assert [r.tafsili_1 for r in rows] == [w.wrong]
	fix = _correction(w)
	fix.insert(ignore_permissions=True)
	assert fix.build_preview()["lines"] == 1 and fix.lines[0].ledger == "Memorandum Ledger Entry"
	fix.submit()
	assert frappe.get_all(
		"Memorandum Ledger Entry", filters={"voucher_no": doc.name, "account": guarantee}, pluck="tafsili_1"
	) == [w.right]
	assert (
		frappe.db.get_value(
			"Journal Entry Memorandum Account", {"parent": doc.name, "account": guarantee}, "tafsili_1"
		)
		== w.right
	)
	assert memorandum_account
	fix.cancel()
	assert frappe.get_all(
		"Memorandum Ledger Entry", filters={"voucher_no": doc.name, "account": guarantee}, pluck="tafsili_1"
	) == [w.wrong]
	return "ok"
