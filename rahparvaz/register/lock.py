"""Locked ranges of the register (HK-A25 in docs/hamkaran_gap_analysis.md).

Two date rules keep the books of a closed period as they are:

* **the Permanent range**: nothing new is posted, and no amendment, dated on or before the date up to which the year was made
  permanent (``permanent_through`` on the year's counter);
* **a closed year**: nothing new is posted dated inside a fiscal year once its closing voucher (اختتامیه) exists. After the year
  is Final the closed-year rule (``status.refuse_closed_year``) already refuses everything; this rule covers the window between
  the closing and Final, a year-end run stopped halfway.

The changer role (Accounts Manager unless the settings say otherwise, System Manager always) may still post there by giving a
reason, the owner's choice (2026-12-13): through "Submit with a Reason" on the voucher (``submit_with_reason``), or for an import
the reason field on the Data Import, filled before it starts. The reason goes to the register entry's trail, and the entry is made
Permanent at once, like everything else in the range.

Cancels and ledger reposts of Permanent vouchers are guarded by ``status.guard`` as before. Imports are not exempt from these date
rules; patches, migrations, installs and the setup wizard are. The year-end tool's own vouchers are exempt by name
(``year_end_voucher``), not by a global flag, so a manual entry of the same kind is still checked. Memorandum entries follow the same
rules in their own posting path (``memorandum/journal_entry.py``), because their rows never reach the GL hook.

The permanent-through date only moves forward when vouchers are made permanent. It moves back only by the changer with a reason
(``move_lock_back``), written to the counter's trail. A year whose vouchers became Permanent another way (the backfill numbers a
closed year as Permanent; years made permanent before this date was kept) gets its date from ``fill_missing_locks``.
"""

from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime

from rahparvaz.register import LIVE, LOCKED, OPEN, PERMANENT
from rahparvaz.register.core import COUNTER, ENTRY, enabled, fiscal_year_of

LOCK_FIELD = "permanent_through"
TRAIL_FIELD = "lock_trail"
REASON_FIELD = "rahparvaz_lock_reason"
# The date rules apply to imports too; only these contexts are exempt.
EXEMPT_FLAGS = ("in_patch", "in_migrate", "in_install", "in_setup_wizard")
CLOSING_ENTRY = "Closing Entry"


def _exempt():
	return any(getattr(frappe.flags, flag, False) for flag in EXEMPT_FLAGS) or not enabled()


# --- The year-end tool's own vouchers -------------------------------------------------------------------------------


def _year_end_vouchers():
	if not hasattr(frappe.local, "rahparvaz_year_end_vouchers"):
		frappe.local.rahparvaz_year_end_vouchers = set()
	return frappe.local.rahparvaz_year_end_vouchers


@contextmanager
def year_end_voucher(name):
	"""While the year-end tool submits or cancels its own voucher ``name``, the date rules leave its rows alone."""
	vouchers = _year_end_vouchers()
	vouchers.add(name)
	try:
		yield
	finally:
		vouchers.discard(name)


# --- The permanent-through date -------------------------------------------------------------------------------------


def lock_date(company, fiscal_year):
	"""The date up to which the company's fiscal year is permanent, or None."""
	if not (company and fiscal_year):
		return None
	value = frappe.db.get_value(COUNTER, {"company": company, "fiscal_year": fiscal_year}, LOCK_FIELD)
	return getdate(value) if value else None


def _counter(company, fiscal_year):
	name = frappe.db.get_value(COUNTER, {"company": company, "fiscal_year": fiscal_year})
	if name:
		return name
	now, user = now_datetime(), frappe.session.user
	name = frappe.generate_hash(length=12)
	frappe.db.sql(
		f"""insert ignore into `tab{COUNTER}` (name, company, fiscal_year, last_number, creation, modified, modified_by, owner, docstatus, idx)
		values (%s, %s, %s, 0, %s, %s, %s, %s, 0, 0)""",  # nosec B608 - fixed text, values bound
		(name, company, fiscal_year, now, now, user, user),
	)
	return frappe.db.get_value(COUNTER, {"company": company, "fiscal_year": fiscal_year})


def _trail(counter, line):
	old = frappe.db.get_value(COUNTER, counter, TRAIL_FIELD) or ""
	text = f"{now_datetime():%Y-%m-%d %H:%M} {frappe.session.user}: {line}"
	frappe.db.set_value(COUNTER, counter, TRAIL_FIELD, (old + "\n" + text).strip(), update_modified=False)


def advance_lock(company, fiscal_year, up_to_date):
	"""After vouchers are made permanent up to a date: the lock date moves forward to it, never back."""
	up_to = getdate(up_to_date)
	current = lock_date(company, fiscal_year)
	if current and current >= up_to:
		return current
	counter = _counter(company, fiscal_year)
	frappe.db.set_value(COUNTER, counter, LOCK_FIELD, up_to, update_modified=False)
	_trail(counter, _("permanent through {0}").format(up_to))
	return up_to


def permanent_range_end(company, fiscal_year):
	"""The date the year is permanent up to, read from its vouchers, or None when none is Permanent or Final.

	A closed year (it has a closing document) with nothing open is permanent to its last day, whatever days are empty. Any
	other year is permanent up to its last Permanent voucher: later days were not made permanent."""
	year = {"company": company, "fiscal_year": fiscal_year}
	last = frappe.db.get_value(
		ENTRY,
		{**year, "status": ("in", LOCKED)},
		"posting_date",
		order_by="posting_date desc",
	)
	if not last:
		return None
	start, end = frappe.db.get_value("Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"])
	if frappe.db.exists(ENTRY, {**year, "status": ("in", OPEN), "state": LIVE}):
		return getdate(last)
	closed = frappe.db.sql(
		"""select name from `tabGL Entry` where company = %s and is_cancelled = 0 and posting_date between %s and %s
		and (voucher_type = 'Period Closing Voucher' or voucher_subtype in ('Account Closing Entry', 'Closing Entry')) limit 1""",
		(company, start, end),
	)
	return getdate(end) if closed else getdate(last)


def fill_missing_locks(company=None):
	"""Store the permanent-through date of every year that has Permanent vouchers and never had one.

	A year whose date was moved back to nothing keeps it so: its counter has a trail. Returns {(company, fiscal year): date}."""
	filters = {LOCK_FIELD: ("is", "not set"), TRAIL_FIELD: ("is", "not set")}
	if company:
		filters["company"] = company
	filled = {}
	for row in frappe.get_all(COUNTER, filters=filters, fields=["company", "fiscal_year"]):
		date = permanent_range_end(row.company, row.fiscal_year)
		if date:
			filled[(row.company, row.fiscal_year)] = advance_lock(row.company, row.fiscal_year, date)
	return filled


@frappe.whitelist()
def move_lock_back(company, fiscal_year, to_date, reason):
	"""The changer moves the permanent-through date back, with a reason. The vouchers keep their status."""
	from rahparvaz.register.status import changer_role, may_change

	if not may_change():
		frappe.throw(_("Only {0} can move the lock back.").format(changer_role()), frappe.PermissionError)
	if not (reason or "").strip():
		frappe.throw(_("Give the reason."))
	frappe.get_doc("Company", company).check_permission("read")
	current = lock_date(company, fiscal_year)
	target = getdate(to_date) if to_date else None
	if not current or (target and target >= current):
		frappe.throw(_("The lock can only move back, to a date before {0}.").format(current or "-"))
	counter = _counter(company, fiscal_year)
	frappe.db.set_value(COUNTER, counter, LOCK_FIELD, target, update_modified=False)
	_trail(counter, _("lock moved back from {0} to {1}: {2}").format(current, target or "-", reason))
	return target


# --- The rules ------------------------------------------------------------------------------------------------------


def closing_exists(company, fiscal_year, exclude_voucher=None):
	"""Whether a submitted closing voucher (اختتامیه) of the company falls in the fiscal year (other than ``exclude_voucher``)."""
	start, end = frappe.get_cached_value("Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"])
	filters = {
		"company": company,
		"docstatus": 1,
		"voucher_type": CLOSING_ENTRY,
		"posting_date": ("between", [start, end]),
	}
	if exclude_voucher:
		filters["name"] = ("!=", exclude_voucher)
	return bool(frappe.db.exists("Journal Entry", filters))


def why_locked(company, posting_date, voucher_no=None):
	"""Why a posting on that date falls in a locked range, or None."""
	fiscal_year = fiscal_year_of(company, posting_date)
	if not fiscal_year:
		return None
	through = lock_date(company, fiscal_year)
	if through and getdate(posting_date) <= through:
		return _("{0} of {1} is permanent up to {2}.").format(fiscal_year, company, through)
	if closing_exists(company, fiscal_year, voucher_no):
		return _("The closing voucher of {0} of {1} is posted.").format(fiscal_year, company)
	return None


def _import_reason(voucher_type):
	"""The reason on the Data Import of this user that is importing ``voucher_type`` now, or None."""
	meta = frappe.get_meta("Data Import")
	if not meta.has_field(REASON_FIELD):
		return None
	rows = frappe.get_all(
		"Data Import",
		filters={
			"status": ("in", ("Pending", "In Progress")),
			"reference_doctype": voucher_type,
			"modified_by": frappe.session.user,
			REASON_FIELD: ("is", "set"),
		},
		fields=[REASON_FIELD],
		order_by="modified desc",
		limit=1,
	)
	return (rows[0].get(REASON_FIELD) or "").strip() if rows else None


def _locked_postings():
	if not hasattr(frappe.local, "rahparvaz_locked_postings"):
		frappe.local.rahparvaz_locked_postings = {}
	return frappe.local.rahparvaz_locked_postings


def check(company, posting_date, voucher_type, voucher_no):
	"""Refuse a posting dated in a locked range, unless the changer gave a reason (kept to be written to the trail)."""
	if _exempt() or not (company and posting_date) or voucher_no in _year_end_vouchers():
		return
	why = why_locked(company, posting_date, voucher_no)
	if not why:
		return
	from rahparvaz.register.status import changer_role, may_change

	reason = (frappe.flags.get("register_reason") or "").strip()
	if not reason and frappe.flags.in_import:
		reason = _import_reason(voucher_type) or ""
	if may_change() and reason:
		_locked_postings()[(voucher_type, voucher_no)] = reason
		return
	if not may_change():
		message = _("Only {0} can post into it, with a reason.").format(changer_role())
	elif frappe.flags.in_import:
		message = _("Fill the reason for posting into a locked period on the Data Import before it starts.")
	else:
		message = _("Use Submit with a Reason on the voucher.")
	frappe.throw(f"{why} {message}", title=_("Locked Period"))


def validate_gl_entry(doc, method=None):
	"""GL Entry validate: a new ledger row dated in a locked range."""
	check(doc.company, doc.posting_date, doc.voucher_type, doc.voucher_no)


def mark_locked_postings(doc, method=None):
	"""``on_submit`` of every document: a voucher posted into a locked range with a reason is Permanent at once, and the
	reason goes to its trail."""
	reason = _locked_postings().pop((doc.doctype, doc.name), None)
	if not reason:
		return
	from rahparvaz.register.status import _trail

	name = frappe.db.get_value(ENTRY, {"voucher_type": doc.doctype, "voucher_no": doc.name})
	if name:
		frappe.db.set_value(ENTRY, name, "status", PERMANENT, update_modified=False)
		_trail(name, _("posted into a locked period: {0}").format(reason))


# --- The changer's actions on the form ------------------------------------------------------------------------------


@frappe.whitelist()
def lock_info(company, posting_date):
	"""For a draft voucher's form: why its date is locked, or None."""
	if not (company and posting_date) or not enabled():
		return None
	frappe.get_doc("Company", company).check_permission("read")
	return why_locked(company, posting_date)


@frappe.whitelist()
def submit_with_reason(doctype, name, reason):
	"""The changer submits a voucher dated in a locked range, or outside the posting sources of its accounts: the reason goes to
	the register's trail."""
	frappe.has_permission(doctype, "submit", name, throw=True)
	if not (reason or "").strip():
		frappe.throw(_("Give the reason."))
	frappe.flags.register_reason = reason
	try:
		doc = frappe.get_doc(doctype, name)
		# Not submit(): a Journal Entry of more than 100 rows would go to a background job, which doesn't have the reason.
		doc._submit()
	finally:
		frappe.flags.register_reason = None
	return doc.docstatus
