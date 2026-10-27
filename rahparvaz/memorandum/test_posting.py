"""Checks for posting a Journal Entry's memorandum (انتظامی) section.

Part of ``rahparvaz.memorandum.test_memorandum.run_all``. Every check runs inside a
savepoint that is rolled back.
"""

import frappe
from frappe.utils import add_days, nowdate

from rahparvaz.memorandum import posting
from rahparvaz.memorandum.test_memorandum import (
	_account,
	_company,
	_expect_error,
	_isolated,
	_root_group,
)


def _financial_accounts(company, count=2):
	accounts = frappe.get_all(
		"Account",
		filters={
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"report_type": "Balance Sheet",
			"account_type": ["in", ["", None]],
			"is_memorandum": 0,
			"freeze_account": "No",
		},
		pluck="name",
		order_by="name",
		limit=80,
	)
	accounts = [
		a
		for a in accounts
		if not frappe.db.exists("Account Tafsili Layer", {"parenttype": "Account", "parent": a})
	]
	assert len(accounts) >= count, "Needs two plain Balance Sheet ledger accounts."
	return accounts[:count]


def _memo_pair(company, tag):
	group = _account(company, _root_group(company), f"Zz Memo {tag} Group", is_group=1, flagged=1)
	return (
		_account(company, group.name, f"Zz Memo {tag} A").name,
		_account(company, group.name, f"Zz Memo {tag} B").name,
	)


def _journal(company, *, financial=None, memo=None, voucher_type="Journal Entry", **extra):
	"""A Journal Entry with financial lines (account, debit, credit) and memorandum lines."""
	doc = frappe.new_doc("Journal Entry")
	doc.update(
		{
			"company": company,
			"posting_date": nowdate(),
			"voucher_type": voucher_type,
			"user_remark": "zz memorandum test",
			**extra,
		}
	)
	for account, debit, credit in financial or []:
		doc.append(
			"accounts",
			{
				"account": account,
				"debit_in_account_currency": debit,
				"credit_in_account_currency": credit,
			},
		)
	for account, debit, credit in memo or []:
		doc.append("memorandum_accounts", {"account": account, "debit": debit, "credit": credit})
	return doc


def _ledger(voucher, **filters):
	return frappe.get_all(
		"Memorandum Ledger Entry",
		filters={"voucher_type": "Journal Entry", "voucher_no": voucher, **filters},
		fields=[
			"account",
			"debit",
			"credit",
			"is_cancelled",
			"is_opening",
			"voucher_subtype",
			"voucher_detail_no",
			"posting_date",
			"remarks",
			"company",
		],
		order_by="creation, account",
	)


def _gl_count(voucher):
	return frappe.db.count("GL Entry", {"voucher_type": "Journal Entry", "voucher_no": voucher})


def _balance(company, account):
	return posting.balance(company, account)


@_isolated
def run_posting_lifecycle_check():
	company = _company()
	bank, cash = _financial_accounts(company)
	guarantee, contra = _memo_pair(company, "life")

	# A document made only of the memorandum section.
	only = _journal(company, memo=[(guarantee, 100, 0), (contra, 0, 100)])
	only.insert(ignore_permissions=True)
	assert only.title == guarantee, only.title
	assert not _ledger(only.name), "nothing posts before submit"
	only.submit()
	rows = _ledger(only.name)
	assert len(rows) == 2 and {r.account for r in rows} == {guarantee, contra}, rows
	assert all(not r.is_cancelled and r.company == company for r in rows)
	assert all(r.voucher_detail_no for r in rows)
	assert rows[0].remarks == "zz memorandum test"
	assert _gl_count(only.name) == 0, "memorandum numbers must never reach the GL"
	assert _balance(company, guarantee) == 100 and _balance(company, contra) == -100

	only.cancel()
	rows = _ledger(only.name)
	assert len(rows) == 2 and all(r.is_cancelled for r in rows), "cancel flags the rows in place"
	assert _balance(company, guarantee) == 0

	# A document with both parts: the GL receives the financial lines only.
	mixed = _journal(
		company, financial=[(bank, 50, 0), (cash, 0, 50)], memo=[(guarantee, 70, 0), (contra, 0, 70)]
	)
	mixed.insert(ignore_permissions=True)
	mixed.submit()
	assert _gl_count(mixed.name) == 2
	assert (
		frappe.db.count("GL Entry", {"voucher_no": mixed.name, "account": ["in", [guarantee, contra]]}) == 0
	)
	assert len(_ledger(mixed.name, is_cancelled=0)) == 2
	mixed.cancel()
	assert _gl_count(mixed.name) == 4 and not _ledger(mixed.name, is_cancelled=0)

	# A document without a memorandum section never touches the table.
	plain = _journal(company, financial=[(bank, 5, 0), (cash, 0, 5)])
	plain.insert(ignore_permissions=True)
	plain.submit()
	assert not _ledger(plain.name)
	plain.cancel()


@_isolated
def run_section_validation_check():
	company = _company()
	bank, cash = _financial_accounts(company)
	guarantee, contra = _memo_pair(company, "valid")
	group = frappe.db.get_value("Account", guarantee, "parent_account")

	def rejected(doc, fragment):
		_expect_error(lambda: doc.run_method("validate"), fragment)

	rejected(_journal(company), "Accounts table cannot be blank")
	rejected(_journal(company, memo=[(guarantee, 100, 0)]), "must balance")
	rejected(_journal(company, memo=[(guarantee, 100, 0), (contra, 0, 90)]), "must balance")
	rejected(_journal(company, memo=[(guarantee, 100, 100), (contra, 0, 0)]), "positive debit or credit")
	rejected(_journal(company, memo=[(guarantee, 0, 0), (contra, 0, 0)]), "positive debit or credit")
	rejected(_journal(company, memo=[(guarantee, -5, 0), (contra, 0, -5)]), "positive debit or credit")
	rejected(_journal(company, memo=[(bank, 100, 0), (contra, 0, 100)]), "not a memorandum account")
	rejected(_journal(company, memo=[(group, 100, 0), (contra, 0, 100)]), "ledger account")
	rejected(_journal(company, financial=[(guarantee, 5, 0), (cash, 0, 5)]), "Memorandum Accounts section")

	other = frappe.get_all("Company", filters={"name": ["!=", company]}, pluck="name", limit=1)
	if other:
		foreign = _account(other[0], _root_group(other[0]), "Zz Foreign Memo", flagged=1)
		rejected(_journal(company, memo=[(foreign.name, 1, 0), (contra, 0, 1)]), "another company")
	frappe.db.set_value("Account", contra, "disabled", 1)
	rejected(_journal(company, memo=[(guarantee, 1, 0), (contra, 0, 1)]), "enabled ledger account")
	frappe.db.set_value("Account", contra, "disabled", 0)

	_journal(company, memo=[(guarantee, 100.5, 0), (contra, 0, 100.5)]).run_method("validate")


@_isolated
def run_document_kind_check():
	from rahparvaz.accounting.document_kinds import (
		ACCOUNT_CLOSING_ENTRY,
		CLOSING_ENTRY,
		entry_kind,
		reclassify_journal_entry,
	)

	company = _company()
	guarantee, contra = _memo_pair(company, "kind")
	opening = _journal(company, memo=[(guarantee, 10, 0), (contra, 0, 10)], voucher_type="Opening Entry")
	opening.insert(ignore_permissions=True)
	opening.submit()
	rows = _ledger(opening.name)
	assert {(r.is_opening, r.voucher_subtype) for r in rows} == {("Yes", "Opening Entry")}, rows
	assert all(entry_kind(r) == "opening" for r in rows)

	reclassify_journal_entry(opening.name, "closing", comment=False)
	rows = _ledger(opening.name)
	assert {(r.is_opening, r.voucher_subtype) for r in rows} == {("No", CLOSING_ENTRY)}, rows
	assert all(entry_kind(r) == "closing" for r in rows)
	reclassify_journal_entry(opening.name, "account_closing", comment=False)
	assert {r.voucher_subtype for r in _ledger(opening.name)} == {ACCOUNT_CLOSING_ENTRY}
	reclassify_journal_entry(opening.name, "regular", comment=False)
	assert {(r.is_opening, r.voucher_subtype) for r in _ledger(opening.name)} == {("No", "Journal Entry")}


@_isolated
def run_amend_and_rebuild_check():
	company = _company()
	guarantee, contra = _memo_pair(company, "amend")
	original = _journal(company, memo=[(guarantee, 100, 0), (contra, 0, 100)])
	original.insert(ignore_permissions=True)
	original.submit()
	original.cancel()

	amended = frappe.copy_doc(original)
	amended.amended_from = original.name
	amended.docstatus = 0
	amended.memorandum_accounts[0].debit = amended.memorandum_accounts[1].credit = 80
	amended.insert(ignore_permissions=True)
	amended.submit()
	assert amended.name != original.name
	assert not _ledger(original.name, is_cancelled=0) and len(_ledger(original.name, is_cancelled=1)) == 2
	assert _balance(company, guarantee) == 80, "only the amended document counts"

	# Rebuild restores deleted rows, keeps cancelled history cancelled, ignores drafts.
	posting.delete(amended.name)
	assert not _ledger(amended.name)
	assert posting.rebuild_journal_entry(amended.name) == 2
	assert len(_ledger(amended.name, is_cancelled=0)) == 2
	assert posting.rebuild_journal_entry(original.name) == 2
	assert len(_ledger(original.name, is_cancelled=1)) == 2 and not _ledger(original.name, is_cancelled=0)
	assert posting.rebuild_journal_entry(amended.name) == 2 and len(_ledger(amended.name)) == 2, "idempotent"
	assert _balance(company, guarantee) == 80

	draft = _journal(company, memo=[(guarantee, 1, 0), (contra, 0, 1)])
	draft.insert(ignore_permissions=True)
	assert posting.rebuild_journal_entry(draft.name) == 0 and not _ledger(draft.name)

	done = posting.rebuild_all(company)
	assert amended.name in done and original.name in done and draft.name in done


@_isolated
def run_period_and_trash_check():
	company = _company()
	guarantee, contra = _memo_pair(company, "period")
	journal = _journal(company, memo=[(guarantee, 10, 0), (contra, 0, 10)])
	journal.insert(ignore_permissions=True)

	# Frozen books apply to memorandum lines as they do to the GL.
	frozen = add_days(nowdate(), 1)
	# A rejected request is rolled back as a whole; the savepoint plays that role here.
	frappe.db.savepoint("frozen_submit")
	frappe.db.set_value("Company", company, "accounts_frozen_till_date", frozen)
	try:
		_expect_error(journal.submit, "not authorized")
	finally:
		frappe.db.rollback(save_point="frozen_submit")
	assert not _ledger(journal.name)
	journal.reload()
	journal.submit()
	assert len(_ledger(journal.name)) == 2

	frappe.db.savepoint("frozen_cancel")
	frappe.db.set_value("Company", company, "accounts_frozen_till_date", frozen)
	try:
		_expect_error(journal.cancel, "not authorized")
	finally:
		frappe.db.rollback(save_point="frozen_cancel")
	journal.reload()
	journal.cancel()
	assert not _ledger(journal.name, is_cancelled=0)

	# Deleting the cancelled document removes its rows too.
	frappe.delete_doc("Journal Entry", journal.name, force=True, ignore_permissions=True)
	assert not _ledger(journal.name)


@_isolated
def run_efficiency_check():
	"""Posting is one bulk insert, however many lines the document has."""
	from unittest.mock import patch

	company = _company()
	guarantee, contra = _memo_pair(company, "bulk")
	lines = []
	for _ in range(100):
		lines += [(guarantee, 1, 0), (contra, 0, 1)]
	journal = _journal(company, memo=lines)
	journal.insert(ignore_permissions=True)
	calls = []
	original = frappe.db.bulk_insert

	def counting(*args, **kwargs):
		calls.append(args[0])
		return original(*args, **kwargs)

	with patch.object(frappe.db, "bulk_insert", counting):
		journal.submit()
	assert calls.count("Memorandum Ledger Entry") == 1, calls
	assert len(_ledger(journal.name)) == 200
	assert _balance(company, guarantee) == 100
	assert len({row.voucher_detail_no for row in _ledger(journal.name)}) == 200
	journal.cancel()
	assert not _ledger(journal.name, is_cancelled=0) and len(_ledger(journal.name, is_cancelled=1)) == 200


CHECKS = (
	run_posting_lifecycle_check,
	run_section_validation_check,
	run_document_kind_check,
	run_amend_and_rebuild_check,
	run_period_and_trash_check,
	run_efficiency_check,
)
