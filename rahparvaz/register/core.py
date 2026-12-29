"""Giving a voucher its place in the register: the number, the daily number, the reference, and the cancellation mark."""

from contextlib import contextmanager

import frappe
from frappe.utils import cint, now_datetime

from rahparvaz.register import CANCELLED, LIVE, REFERENCE_FIELDS, REVIEWED, TEMPORARY

ENTRY = "Voucher Register Entry"
COUNTER = "Voucher Register Counter"
# The ledgers a voucher posts to: the GL, and the memorandum ledger, the only one a memorandum-only Journal Entry posts to.
LEDGERS = ("GL Entry", "Memorandum Ledger Entry")


def ledger_rows(where):
	"""A subquery of every ledger row matching ``where``: voucher_type, voucher_no, company, posting_date, creation, is_cancelled."""
	return " union all ".join(
		f"select voucher_type, voucher_no, company, posting_date, creation, is_cancelled from `tab{ledger}` where {where}"
		for ledger in LEDGERS
	)


@contextmanager
def latest_committed():
	"""Locking reads in this block read the latest committed rows, whatever this transaction read before.

	The counter row stays locked until the posting transaction ends, so a rolled-back voucher gives its number back and a
	company's postings are numbered one after another. MariaDB 11.6 and later run with ``innodb_snapshot_isolation`` on:
	a locking read of a row that another transaction changed after this one's first read then fails with error 1020
	("Record has changed since last read"). Every posting reads before it reaches the register, so the second of two
	concurrent postings in a company would fail. In this block such a read waits for the lock and then reads the
	committed row, as InnoDB's repeatable read always did.
	"""
	switch = _snapshot_isolation_on()
	if switch:
		frappe.db.sql("set session innodb_snapshot_isolation = OFF")
	try:
		yield
	finally:
		if switch:
			frappe.db.sql("set session innodb_snapshot_isolation = ON")


def _snapshot_isolation_on():
	if frappe.db.db_type != "mariadb":
		return False
	row = frappe.db.sql("show session variables like 'innodb_snapshot_isolation'")
	return bool(row) and row[0][1] == "ON"


def enabled():
	return bool(cint(frappe.db.get_single_value("Voucher Register Settings", "enabled")))


def fiscal_year_of(company, posting_date):
	"""ERPNext's fiscal year of the company on a date, or None when there is none."""
	from erpnext.accounts.utils import get_fiscal_year

	found = get_fiscal_year(posting_date, company=company, raise_on_missing=False)
	return found[0] if found else None


def next_number(company, fiscal_year):
	"""The next number of the company's fiscal year. The counter row is locked until the posting transaction ends, so a voucher
	that is rolled back gives its number back and no gap can appear from a failure."""
	now, user = now_datetime(), frappe.session.user
	with latest_committed():
		frappe.db.sql(
			f"""insert ignore into `tab{COUNTER}` (name, company, fiscal_year, last_number, creation, modified, modified_by, owner, docstatus, idx)
			values (%s, %s, %s, 0, %s, %s, %s, %s, 0, 0)""",  # nosec B608 - fixed text, values bound
			(frappe.generate_hash(length=12), company, fiscal_year, now, now, user, user),
		)
		last = frappe.db.sql(
			f"select last_number from `tab{COUNTER}` where company = %s and fiscal_year = %s for update",
			(company, fiscal_year),  # nosec B608
		)[0][0]
		frappe.db.sql(
			f"update `tab{COUNTER}` set last_number = %s where company = %s and fiscal_year = %s",
			(cint(last) + 1, company, fiscal_year),  # nosec B608
		)
	return cint(last) + 1


def daily_number(company, posting_date):
	"""The voucher's position within its posting date. Taken under the year's counter lock, so it counts every voucher
	numbered before it, including those committed after this transaction's first read."""
	with latest_committed():
		count = frappe.db.sql(
			f"select count(*) from `tab{ENTRY}` where company = %s and posting_date = %s lock in share mode",
			(company, posting_date),  # nosec B608
		)[0][0]
	return cint(count) + 1


def reference_of(voucher_type, voucher_no):
	"""(type, name, register number) of the voucher this one amends, returns or reverses, when that has an entry."""
	meta = frappe.get_meta(voucher_type)
	for field in REFERENCE_FIELDS:
		if not meta.has_field(field):
			continue
		original = frappe.db.get_value(voucher_type, voucher_no, field)
		if not original:
			continue
		number = frappe.db.get_value(
			ENTRY, {"voucher_type": voucher_type, "voucher_no": original}, "register_number"
		)
		return voucher_type, original, number
	return None


def source_reference(voucher_type, voucher_no):
	"""With the setting on, a voucher imported from another system carries its old number as the reference number (never as the document number)."""
	if not cint(frappe.db.get_single_value("Voucher Register Settings", "source_number_as_reference")):
		return None
	if not frappe.get_meta(voucher_type).has_field("accounting_import_voucher_number"):
		return None
	source = (frappe.db.get_value(voucher_type, voucher_no, "accounting_import_voucher_number") or "").strip()
	return (None, None, cint(source)) if source.isdigit() else None


def assign(company, voucher_type, voucher_no, posting_date):
	"""Create the register entry of a voucher. Returns it, or None when the company has no fiscal year on that date."""
	fiscal_year = fiscal_year_of(company, posting_date)
	if not fiscal_year:
		return None
	number = next_number(company, fiscal_year)
	daily = daily_number(company, posting_date)
	reference = reference_of(voucher_type, voucher_no) or source_reference(voucher_type, voucher_no)
	now, user = now_datetime(), frappe.session.user
	entry = frappe.get_doc(
		{
			"doctype": ENTRY,
			"name": frappe.generate_hash(length=12),
			"company": company,
			"fiscal_year": fiscal_year,
			"voucher_type": voucher_type,
			"voucher_no": voucher_no,
			"register_number": number,
			"daily_number": daily,
			"posting_date": posting_date,
			"status": TEMPORARY,
			"state": LIVE,
			"numbered_on": now,
			"reference_voucher_type": reference[0] if reference else None,
			"reference_voucher_no": reference[1] if reference else None,
			"reference_number": reference[2] if reference else None,
			"creation": now,
			"modified": now,
			"owner": user,
			"modified_by": user,
		}
	)
	entry.db_insert()
	return entry


def entry_of(voucher_type, voucher_no):
	return frappe.db.get_value(
		ENTRY,
		{"voucher_type": voucher_type, "voucher_no": voucher_no},
		[
			"name",
			"company",
			"fiscal_year",
			"register_number",
			"daily_number",
			"status",
			"state",
			"posting_date",
		],
		as_dict=True,
	)


# --- Hooks ---------------------------------------------------------------------------------------------------------------


def number_voucher(company, voucher_type, voucher_no, posting_date):
	"""Give a voucher its register entry when it first posts. Returns the new entry, or None when it has one already.

	Ledger rows written for a voucher that was reviewed (ERPNext revalued its items, or added a landed cost) end its review: the
	reviewer has not seen them."""
	if not voucher_type or not voucher_no or not enabled():
		return None
	known = frappe.db.get_value(
		ENTRY, {"voucher_type": voucher_type, "voucher_no": voucher_no}, ["name", "status", "state"]
	)
	if known:
		if known[1:] == (REVIEWED, LIVE):
			from rahparvaz.register.review import lapse

			lapse(known[0])
		return None
	return assign(company, voucher_type, voucher_no, posting_date)


def on_gl_entry(doc, method=None):
	"""A voucher is numbered when its first GL Entry is inserted: the one place every posting voucher passes, whoever wrote it.
	A repost, a cancellation's mirror rows and every later row of the same voucher find the entry and keep it.
	A memorandum-only Journal Entry has no GL rows; the memorandum posting numbers it."""
	number_voucher(doc.company, doc.voucher_type, doc.voucher_no, doc.posting_date)


def on_cancel(doc, method=None):
	"""A cancelled voucher keeps its number, shown as cancelled (باطل), as in a paper book."""
	if doc.doctype in (ENTRY, COUNTER) or not enabled():
		return
	name = frappe.db.get_value(ENTRY, {"voucher_type": doc.doctype, "voucher_no": doc.name}, "name")
	if name:
		frappe.db.set_value(ENTRY, name, "state", CANCELLED, update_modified=False)
