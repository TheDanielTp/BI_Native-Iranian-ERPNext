"""Checks for the memorandum (انتظامی) account model.

Run with ``bench --site <site> execute rahparvaz.memorandum.test_memorandum.run_all``.
Every check works inside a savepoint that is rolled back, so no data is left behind.
"""

import frappe
from frappe.utils import add_days, nowdate


def run_all():
	results = {}
	from rahparvaz.memorandum import test_posting, test_report

	for check in (
		run_schema_check,
		run_flag_tree_check,
		run_gl_block_check,
		run_ledger_entry_check,
		run_journal_entry_check,
		*test_posting.CHECKS,
		*test_report.CHECKS,
	):
		check()
		results[check.__name__] = "ok"
	return results


def _isolated(function):
	def wrapper(*args, **kwargs):
		savepoint = f"memorandum_{function.__name__}"
		frappe.db.savepoint(savepoint)
		# The checks look for fragments of the English messages, whatever the site language is.
		language = frappe.local.lang
		frappe.local.lang = "en"
		try:
			return function(*args, **kwargs)
		finally:
			frappe.local.lang = language
			frappe.db.rollback(save_point=savepoint)
			# Refusals the check provoked queue a log write for the next full rollback; the check is over.
			frappe.db.after_rollback.reset()

	wrapper.__name__ = function.__name__
	return wrapper


def _expect_error(callable_, fragment=None):
	try:
		callable_()
	except Exception as error:  # noqa: BLE001 - any rejection counts
		if fragment and fragment not in str(error):
			raise AssertionError(f"Rejected for another reason: {error}") from error
		return str(error)
	raise AssertionError("Expected the operation to be rejected.")


def _company():
	return frappe.get_all("Company", pluck="name", order_by="creation", limit=1)[0]


def _root_group(company):
	"""A root group of the chart to hang test accounts under (its root type is inherited)."""
	return frappe.get_all(
		"Account",
		filters={
			"company": company,
			"is_group": 1,
			"parent_account": ["in", ["", None]],
			"root_type": "Asset",
		},
		pluck="name",
		limit=1,
	)[0]


def _account(company, parent, name, *, is_group=0, flagged=0):
	return frappe.get_doc(
		{
			"doctype": "Account",
			"company": company,
			"account_name": name,
			"parent_account": parent,
			"is_group": is_group,
			"is_memorandum": flagged,
		}
	).insert(ignore_permissions=True)


def _flag(name):
	return frappe.db.get_value("Account", name, "is_memorandum")


def run_schema_check():
	assert frappe.get_meta("Account").has_field("is_memorandum")
	assert frappe.get_meta("Journal Entry").has_field("memorandum_accounts")
	assert (
		frappe.get_meta("Journal Entry").get_field("memorandum_accounts").options
		== "Journal Entry Memorandum Account"
	)
	for doctype in ("Memorandum Ledger Entry", "Journal Entry Memorandum Account"):
		meta = frappe.get_meta(doctype)
		for fieldname in ("tafsili_1", "tafsili_2", "tafsili_3", "tafsili_4"):
			assert meta.has_field(fieldname), (doctype, fieldname)
	columns = frappe.db.get_table_columns("Memorandum Ledger Entry")
	for column in (
		"company",
		"posting_date",
		"account",
		"debit",
		"credit",
		"voucher_type",
		"voucher_no",
		"voucher_detail_no",
		"voucher_subtype",
		"is_opening",
		"is_cancelled",
		"remarks",
	):
		assert column in columns, column


@_isolated
def run_flag_tree_check():
	company = _company()
	root = _root_group(company)
	group = _account(company, root, "Zz Memo Group", is_group=1, flagged=1)
	assert _flag(group.name) == 1
	# A child of a flagged group is flagged automatically, even if created unflagged.
	child = _account(company, group.name, "Zz Memo Child", flagged=0)
	assert _flag(child.name) == 1
	# ... and cannot be unflagged on its own.
	child.reload()
	child.is_memorandum = 0
	_expect_error(child.save, "memorandum group")

	# Flagging an existing group flags what is below it.
	plain = _account(company, root, "Zz Plain Group", is_group=1)
	leaf = _account(company, plain.name, "Zz Plain Leaf")
	assert not _flag(leaf.name)
	plain.reload()
	plain.is_memorandum = 1
	plain.save(ignore_permissions=True)
	assert _flag(leaf.name) == 1


@_isolated
def run_gl_block_check():
	company = _company()
	root = _root_group(company)
	memo = _account(company, root, "Zz Memo Leaf", flagged=1)
	other = _account(company, root, "Zz Other Leaf")
	bank = frappe.get_all(
		"Account", filters={"company": company, "is_group": 0, "account_type": "Bank"}, pluck="name", limit=1
	)
	counter = bank[0] if bank else other.name

	# The GL guard rejects any GL row on a memorandum account.
	entry = frappe.get_doc(
		{
			"doctype": "GL Entry",
			"company": company,
			"account": memo.name,
			"debit": 10,
			"credit": 0,
			"posting_date": nowdate(),
			"voucher_type": "Journal Entry",
			"voucher_no": frappe.get_all("Journal Entry", pluck="name", limit=1)[0],
			"fiscal_year": frappe.db.get_value("Fiscal Year", {}, "name"),
		}
	)
	_expect_error(entry.insert, "memorandum account")

	# An account with GL rows cannot become a memorandum account.
	frappe.db.sql(
		"""insert into `tabGL Entry` (name, creation, modified, owner, modified_by, docstatus, company,
		account, debit, credit, posting_date, voucher_type, voucher_no)
		values ('ZZ-MEMO-GL', now(), now(), 'Administrator', 'Administrator', 1, %s, %s, 1, 0, %s,
		'Journal Entry', %s)""",
		(company, other.name, nowdate(), "ZZ-NONE"),
	)
	other.reload()
	other.is_memorandum = 1
	_expect_error(other.save, "General Ledger entries")
	assert counter


@_isolated
def run_ledger_entry_check():
	company = _company()
	memo = _account(company, _root_group(company), "Zz Memo Ledger Leaf", flagged=1)
	plain = _account(company, _root_group(company), "Zz Plain Ledger Leaf")

	voucher = frappe.get_all("Journal Entry", pluck="name", limit=1)[0]

	def make(account):
		return frappe.get_doc(
			{
				"doctype": "Memorandum Ledger Entry",
				"company": company,
				"account": account,
				"posting_date": nowdate(),
				"debit": 5,
				"credit": 0,
				"voucher_type": "Journal Entry",
				"voucher_no": voucher,
			}
		)

	# Not by hand, not for a non-memorandum account.
	_expect_error(lambda: make(memo.name).insert(ignore_permissions=True), "created by documents")
	frappe.flags.memorandum_posting = True
	try:
		_expect_error(lambda: make(plain.name).insert(ignore_permissions=True), "not a memorandum account")
		row = make(memo.name).insert(ignore_permissions=True)
	finally:
		frappe.flags.memorandum_posting = False
	assert frappe.db.exists("Memorandum Ledger Entry", row.name)
	_expect_error(
		lambda: frappe.delete_doc("Memorandum Ledger Entry", row.name, ignore_permissions=True),
		"created by documents",
	)

	# An account with memorandum rows cannot stop being one.
	memo.reload()
	memo.is_memorandum = 0
	_expect_error(memo.save, "memorandum entries")


@_isolated
def run_journal_entry_check():
	company = _company()
	root = _root_group(company)
	memo = _account(company, root, "Zz Memo Je Leaf", flagged=1)
	other = _account(company, root, "Zz Other Je Leaf")
	journal = frappe.new_doc("Journal Entry")
	journal.update(
		{"company": company, "posting_date": add_days(nowdate(), 0), "voucher_type": "Journal Entry"}
	)
	journal.append("accounts", {"account": memo.name, "debit_in_account_currency": 5})
	journal.append("accounts", {"account": other.name, "credit_in_account_currency": 5})
	# A memorandum account in the financial table is rejected with a row-level message.
	message = _expect_error(lambda: journal.run_method("validate"), "memorandum account")
	assert "1" in message
	# The section exists on the document and holds rows.
	journal.set("accounts", [])
	journal.append("memorandum_accounts", {"account": memo.name, "debit": 5})
	assert len(journal.memorandum_accounts) == 1
