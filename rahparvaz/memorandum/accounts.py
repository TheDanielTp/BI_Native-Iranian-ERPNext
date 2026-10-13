"""Memorandum (انتظامی) accounts: the flag on Account and what it forbids.

Memorandum numbers live in ``Memorandum Ledger Entry``, never in GL Entry, so that no
ERPNext report can ever read them. Flagged accounts therefore must never be posted to
the General Ledger, and the flag has to stay consistent along the chart:

* children of a flagged group are flagged (set automatically);
* an account that already has GL rows cannot become a memorandum account;
* an account that already has memorandum rows cannot stop being one.
"""

import frappe
from frappe import _
from frappe.utils import cint


def is_memorandum_account(account):
	return bool(account) and bool(cint(frappe.get_cached_value("Account", account, "is_memorandum")))


def _subtree(doc):
	"""The account and every account below it, from the nested-set bounds."""
	if not doc.name or not frappe.db.exists("Account", doc.name):
		return [doc.name] if doc.name else []
	lft, rgt = frappe.db.get_value("Account", doc.name, ["lft", "rgt"])
	if not lft or not rgt:
		return [doc.name]
	return frappe.get_all(
		"Account", filters={"company": doc.company, "lft": [">=", lft], "rgt": ["<=", rgt]}, pluck="name"
	)


def validate_account(doc, method=None):
	flagged = cint(doc.get("is_memorandum"))
	parent_flagged = cint(frappe.get_cached_value("Account", doc.parent_account, "is_memorandum")) if doc.parent_account else 0
	was_flagged = cint(doc.get_doc_before_save().get("is_memorandum")) if doc.get_doc_before_save() else 0

	if parent_flagged and not flagged:
		if was_flagged:
			frappe.throw(_("An account inside a memorandum group is always a memorandum account."))
		doc.is_memorandum = flagged = 1

	if flagged == was_flagged:
		return
	accounts = _subtree(doc)
	if flagged:
		if accounts and frappe.db.exists("GL Entry", {"account": ["in", accounts], "is_cancelled": 0}):
			frappe.throw(
				_("Account {0} (or an account below it) already has General Ledger entries, so it cannot become a memorandum account.").format(doc.name)
			)
	elif accounts and frappe.db.exists("Memorandum Ledger Entry", {"account": ["in", accounts]}):
		frappe.throw(
			_("Account {0} (or an account below it) already has memorandum entries, so it cannot stop being a memorandum account.").format(doc.name)
		)


def propagate_flag(doc, method=None):
	"""A flagged group makes everything below it a memorandum account."""
	if not (cint(doc.get("is_memorandum")) and doc.is_group):
		return
	below = [name for name in _subtree(doc) if name != doc.name]
	if not below:
		return
	if frappe.db.exists("GL Entry", {"account": ["in", below], "is_cancelled": 0}):
		frappe.throw(_("An account below {0} already has General Ledger entries.").format(doc.name))
	frappe.db.sql("update `tabAccount` set is_memorandum = 1 where name in %s and is_memorandum != 1", (tuple(below),))
	frappe.clear_document_cache("Account")


def block_gl_entry(doc, method=None):
	"""The authoritative guard: no voucher of any kind posts to a memorandum account."""
	if is_memorandum_account(doc.account):
		frappe.throw(
			_("{0} is a memorandum account and cannot be posted to the General Ledger. Use the Memorandum Accounts section of a Journal Entry.").format(doc.account)
		)


def validate_journal_entry(doc, method=None):
	"""Friendly row-level message before the GL guard would reject the submit."""
	for row in doc.get("accounts") or []:
		if is_memorandum_account(row.account):
			frappe.throw(
				_("Row {0}: {1} is a memorandum account. Enter it in the Memorandum Accounts section.").format(row.idx, row.account)
			)
