"""Status of the register's documents: making a period permanent, the guards that keep a permanent voucher from changing, and the
changer's reasoned cancel.

Temporary (موقت) documents are free. A Reviewed (بررسی‌شده) one (register/review.py) is not cancelled, reposted or corrected until
its review is taken back; it is still open: it is renumbered and made Permanent like a Temporary one, and a company may require the
review before that. A Permanent (دائم) one is cancelled, or has its ledger reposted, only by a user with the changer role
(Accounts Manager unless the settings say otherwise, System Manager always) who gives a reason, which is written to the entry's
trail; an edit after submit that leaves its ledger as it is only goes to the trail. Final (قطعی) ones do not change at all, and
nothing is posted into their fiscal year: the year is closed. From Permanent on, status moves forward by actions over a period and
back only by a System Manager, with a trail.
"""

import frappe
from frappe import _
from frappe.model import table_fields
from frappe.utils import cint, flt, get_fullname, getdate, now_datetime

from rahparvaz.register import FINAL, LIVE, OPEN, PERMANENT, REVIEWED, STATUSES, TEMPORARY
from rahparvaz.register.core import COUNTER, ENTRY, enabled, entry_of, fiscal_year_of

SYSTEM_FLAGS = ("in_import", "in_patch", "in_migrate", "in_install", "in_setup_wizard")
NO_REVIEW = {"reviewed_by": None, "reviewed_on": None}


def changer_role():
	return frappe.db.get_single_value("Voucher Register Settings", "changer_role") or "Accounts Manager"


def may_change():
	roles = set(frappe.get_roles())
	return "System Manager" in roles or changer_role() in roles


def reviewer_role():
	return frappe.db.get_single_value("Voucher Register Settings", "reviewer_role") or "Accounts Manager"


def may_review():
	roles = set(frappe.get_roles())
	return "System Manager" in roles or reviewer_role() in roles


def review_policy(company):
	"""The company's own choices about the review: ``review_required`` before a document becomes permanent, and
	``separate_reviewer``, that nobody reviews what they issued. Both are off for a company without a row."""
	row = frappe.db.get_value(
		"Voucher Register Company",
		{"parenttype": "Voucher Register Settings", "company": company},
		["review_required", "separate_reviewer"],
		as_dict=True,
	)
	return row or frappe._dict(review_required=0, separate_reviewer=0)


def trail_line(text):
	return f"{now_datetime():%Y-%m-%d %H:%M} {frappe.session.user}: {text}"


def _trail(entry_name, line):
	old = frappe.db.get_value(ENTRY, entry_name, "trail") or ""
	frappe.db.set_value(
		ENTRY, entry_name, "trail", (old + "\n" + trail_line(line)).strip(), update_modified=False
	)


# --- Making a period permanent -----------------------------------------------------------------------------------------


def _scope(company, fiscal_year, up_to_date):
	if not (company and fiscal_year and up_to_date):
		frappe.throw(_("Company, fiscal year and date are required."))
	frappe.get_doc("Company", company).check_permission("read")
	return {"company": company, "fiscal_year": fiscal_year, "up_to": getdate(up_to_date), "open": OPEN}


def not_reviewed(company, fiscal_year, up_to_date):
	"""How many live documents of the year up to a date are still to be reviewed, or 0 when the company does not require it."""
	if not cint(review_policy(company).review_required):
		return 0
	return frappe.db.count(
		ENTRY,
		{
			"company": company,
			"fiscal_year": fiscal_year,
			"posting_date": ("<=", getdate(up_to_date)),
			"status": TEMPORARY,
			"state": LIVE,
		},
	)


def review_problem(company, fiscal_year, up_to_date):
	"""Why the year cannot be made permanent up to a date for want of a review, or None."""
	left = not_reviewed(company, fiscal_year, up_to_date)
	if not left:
		return None
	from rahparvaz.localization.export_dates import date_for_display

	return _("{0} documents up to {1} are not reviewed yet, and {2} requires the review first.").format(
		left, date_for_display(getdate(up_to_date)), company
	)


def preview_permanent(company, fiscal_year, up_to_date):
	"""What making the period permanent would lock: how many documents, their numbers, and whether the books balance."""
	scope = _scope(company, fiscal_year, up_to_date)
	row = frappe.db.sql(
		f"""select count(*), min(register_number), max(register_number) from `tab{ENTRY}`
		where company = %(company)s and fiscal_year = %(fiscal_year)s and status in %(open)s and posting_date <= %(up_to)s""",  # nosec B608
		scope,
	)[0]
	debit, credit = frappe.db.sql(
		"select ifnull(sum(debit), 0), ifnull(sum(credit), 0) from `tabGL Entry` where company = %(company)s and is_cancelled = 0 and posting_date <= %(up_to)s",
		scope,
	)[0]
	return {
		"documents": cint(row[0]),
		"first_number": row[1],
		"last_number": row[2],
		"debit": flt(debit),
		"credit": flt(credit),
		"balanced": abs(flt(debit) - flt(credit)) < 0.5,
		"not_reviewed": not_reviewed(company, fiscal_year, up_to_date),
	}


@frappe.whitelist()
def make_permanent(company, fiscal_year, up_to_date, reason=None):
	"""Lock the Temporary and Reviewed documents of the fiscal year up to a date. The company's books must balance up to that date,
	and its documents must have been reviewed when it requires that."""
	if not may_change():
		frappe.throw(
			_("Only {0} can make documents permanent.").format(changer_role()), frappe.PermissionError
		)
	preview = preview_permanent(company, fiscal_year, up_to_date)
	if not preview["documents"]:
		frappe.throw(_("There is nothing temporary up to that date."))
	if not preview["balanced"]:
		frappe.throw(
			_("The books do not balance up to {0}: debit {1}, credit {2}.").format(
				up_to_date, preview["debit"], preview["credit"]
			)
		)
	if problem := review_problem(company, fiscal_year, up_to_date):
		frappe.throw(problem)
	scope = _scope(company, fiscal_year, up_to_date)
	names = frappe.db.sql_list(
		f"select name from `tab{ENTRY}` where company = %(company)s and fiscal_year = %(fiscal_year)s and status in %(open)s and posting_date <= %(up_to)s",  # nosec B608
		scope,
	)
	now = now_datetime()
	for start in range(0, len(names), 1000):
		frappe.db.sql(
			f"update `tab{ENTRY}` set status = 'Permanent', locked_by = %s, locked_on = %s where name in %s",  # nosec B608
			(frappe.session.user, now, tuple(names[start : start + 1000])),
		)
	if reason:
		frappe.logger("register").info(f"{company} {fiscal_year} permanent up to {up_to_date}: {reason}")
	# The locked range (register/lock.py): nothing new is posted on or before this date without a reason.
	from rahparvaz.register.lock import advance_lock

	advance_lock(company, fiscal_year, up_to_date)
	return preview


@frappe.whitelist()
def make_final(company, fiscal_year):
	"""Close the fiscal year: every document must already be Permanent. Part of the year-end close."""
	if "System Manager" not in frappe.get_roles() and changer_role() not in frappe.get_roles():
		frappe.throw(_("Only {0} can close a fiscal year.").format(changer_role()), frappe.PermissionError)
	frappe.get_doc("Company", company).check_permission("read")
	left = frappe.db.count(ENTRY, {"company": company, "fiscal_year": fiscal_year, "status": ("in", OPEN)})
	if left:
		frappe.throw(
			_("{0} documents of {1} are not permanent yet: make them permanent first.").format(
				left, fiscal_year
			)
		)
	now = now_datetime()
	frappe.db.sql(
		f"update `tab{ENTRY}` set status = 'Final', locked_by = %s, locked_on = %s where company = %s and fiscal_year = %s and status = 'Permanent'",  # nosec B608
		(frappe.session.user, now, company, fiscal_year),
	)
	return frappe.db.count(ENTRY, {"company": company, "fiscal_year": fiscal_year, "status": FINAL})


@frappe.whitelist()
def reopen(company, fiscal_year, to_status, reason, from_number=None, to_number=None):
	"""Move documents back to an earlier status. A System Manager only, with a reason that goes to each entry's trail.

	Back to Reviewed means as they were before they became permanent: the ones nobody had reviewed go back to Temporary. Back to
	Temporary drops the reviews too."""
	if "System Manager" not in frappe.get_roles():
		frappe.throw(_("Only a System Manager can reopen documents."), frappe.PermissionError)
	if to_status not in (TEMPORARY, REVIEWED, PERMANENT) or not (reason or "").strip():
		frappe.throw(_("Choose Temporary, Reviewed or Permanent and give a reason."))
	rows = [
		row
		for row in frappe.get_all(
			ENTRY,
			filters={"company": company, "fiscal_year": fiscal_year},
			fields=["name", "status", "register_number", "reviewed_on"],
		)
		if STATUSES.index(row.status) > STATUSES.index(to_status)
		and (not from_number or row.register_number >= cint(from_number))
		and (not to_number or row.register_number <= cint(to_number))
	]
	for row in rows:
		back = TEMPORARY if to_status == REVIEWED and not row.reviewed_on else to_status
		values = {"status": back}
		if back == TEMPORARY:
			values.update(NO_REVIEW)
		frappe.db.set_value(ENTRY, row.name, values, update_modified=False)
		_trail(row.name, _("reopened to {0}: {1}").format(_(back), reason))
	return len(rows)


# --- Guards ---------------------------------------------------------------------------------------------------------------


def _system_context():
	return any(getattr(frappe.flags, flag, False) for flag in SYSTEM_FLAGS)


def _where(voucher_type, voucher_no, entry):
	return _("{0} {1} is document number {2} of {3} and is {4}.").format(
		_(voucher_type), voucher_no, entry.register_number, entry.fiscal_year, _(entry.status)
	)


def _closed(where):
	frappe.throw(where + " " + _("The fiscal year is closed: a System Manager must reopen it first."))


def _under_review(where):
	return where + " " + _("Its review must be taken back first; {0} can do that.").format(_(reviewer_role()))


def guard(doc, action):
	"""Refuse to cancel a voucher that is no longer Temporary (``guard_voucher``)."""
	if doc.doctype in (ENTRY, COUNTER) or _system_context() or not enabled():
		return
	guard_voucher(doc.doctype, doc.name, action)


def guard_voucher(voucher_type, voucher_no, action):
	"""Refuse a change to a Reviewed voucher, and to a Permanent one unless the user may and has given a reason."""
	entry = entry_of(voucher_type, voucher_no)
	if not entry or entry.status == TEMPORARY:
		return
	where = _where(voucher_type, voucher_no, entry)
	if entry.status == REVIEWED:
		frappe.throw(_under_review(where))
	if entry.status == FINAL:
		_closed(where)
	reason = (frappe.flags.get("register_reason") or "").strip()
	if not may_change():
		frappe.throw(
			where + " " + _("Only {0} can change it.").format(changer_role()), frappe.PermissionError
		)
	if not reason:
		frappe.throw(
			where
			+ " "
			+ _(
				"Use the reasoned change on the voucher (it asks for the reason and writes it to the register)."
			)
		)
	_trail(entry.name, _("{0}: {1}").format(_(action), reason))


def _changed_fields(doc):
	"""The fields (and child tables) an edit after submit changed."""
	before = doc.get_doc_before_save()
	if not before:
		return []
	changed = []
	for field in doc.meta.fields:
		if field.fieldtype in table_fields:
			names = [f.fieldname for f in frappe.get_meta(field.options).fields if f.allow_on_submit]
			old, new = before.get(field.fieldname) or [], doc.get(field.fieldname) or []
			if len(old) != len(new) or any(
				row.get(name) != other.get(name)
				for row, other in zip(old, new, strict=True)
				for name in names
			):
				changed.append(field.fieldname)
		elif field.allow_on_submit and before.get(field.fieldname) != doc.get(field.fieldname):
			changed.append(field.fieldname)
	return changed


def correction_problem(voucher_type, voucher_no):
	"""Why a Tafsili Correction may not touch a voucher, or None (a temporary voucher, or a permanent one and a changer)."""
	if not enabled():
		return None
	entry = entry_of(voucher_type, voucher_no)
	if not entry or entry.status == TEMPORARY:
		return None
	where = _where(voucher_type, voucher_no, entry)
	if entry.status == REVIEWED:
		return _under_review(where)
	if entry.status == FINAL:
		return where + " " + _("The fiscal year is closed: a System Manager must reopen it first.")
	if not may_change():
		return where + " " + _("Only {0} can change it.").format(changer_role())
	return None


def note_correction(voucher_type, voucher_no, text):
	"""Write a change made outside the document's own save (a Tafsili correction) to the voucher's trail, when it is no longer temporary."""
	entry = entry_of(voucher_type, voucher_no) if enabled() else None
	if entry and entry.status != TEMPORARY:
		_trail(entry.name, text)


def before_cancel(doc, method=None):
	guard(doc, "cancel")


def before_update_after_submit(doc, method=None):
	"""An edit after submit of a voucher that is no longer Temporary goes to its trail.

	The edit itself is guarded only where it would change the ledger: ERPNext then reposts the voucher through a Repost
	Accounting Ledger, which ``before_repost`` guards. ERPNext's own flows (payment reconciliation, asset splits) mark their
	saves with ``ignore_validate_update_after_submit``; they are noted, never refused. A Final voucher takes no user edit.
	"""
	if doc.doctype in (ENTRY, COUNTER) or _system_context() or not enabled():
		return
	entry = entry_of(doc.doctype, doc.name)
	if not entry or entry.status == TEMPORARY:
		return
	if doc.flags.ignore_validate_update_after_submit:
		_trail(entry.name, _("updated after submit by ERPNext"))
		return
	if entry.status == FINAL:
		_closed(_where(doc.doctype, doc.name, entry))
	if changed := _changed_fields(doc):
		_trail(entry.name, _("updated after submit: {0}").format(", ".join(changed)))


def before_repost(doc, method=None):
	"""Repost Accounting Ledger before_validate: reposting changes a voucher's ledger, so it is guarded like a cancel."""
	if _system_context() or not enabled():
		return
	for row in doc.get("vouchers") or []:
		guard_voucher(row.voucher_type, row.voucher_no, "ledger repost")


def refuse_closed_year(company, posting_date):
	"""Nothing is posted into a fiscal year the register has closed (Final), not even by a System Manager: reopen it first.

	A date rule like the locked range (register/lock.py): imports are not exempt, only patches, migrations, installs and the setup
	wizard."""
	from rahparvaz.register.lock import EXEMPT_FLAGS

	if any(getattr(frappe.flags, flag, False) for flag in EXEMPT_FLAGS) or not enabled():
		return
	fiscal_year = fiscal_year_of(company, posting_date)
	if fiscal_year and frappe.db.exists(
		ENTRY, {"company": company, "fiscal_year": fiscal_year, "status": FINAL}
	):
		frappe.throw(
			_(
				"Fiscal year {0} of {1} is closed (Final) in the voucher register: a System Manager must reopen it before anything is posted into it."
			).format(fiscal_year, company),
			title=_("Fiscal Year Closed"),
		)


def validate_gl_entry(doc, method=None):
	"""GL Entry validate: every posting, cancellation and repost writes GL rows, so none reaches a closed year."""
	refuse_closed_year(doc.company, doc.posting_date)


@frappe.whitelist()
def cancel_with_reason(voucher_type, voucher_no, reason):
	"""The changer's way to cancel a permanent voucher: the reason goes to the register's trail."""
	frappe.has_permission(voucher_type, "cancel", throw=True)
	if not (reason or "").strip():
		frappe.throw(_("Give the reason."))
	frappe.flags.register_reason = reason
	try:
		frappe.get_doc(voucher_type, voucher_no).cancel()
	finally:
		frappe.flags.register_reason = None
	return entry_of(voucher_type, voucher_no)


def status_of(voucher_type, voucher_no):
	entry = entry_of(voucher_type, voucher_no)
	return entry.status if entry else None


def assert_status(value):
	if value not in STATUSES:
		frappe.throw(_("Unknown status {0}.").format(value))


@frappe.whitelist()
def entry_info(doctype, name):
	"""The register entry of a voucher for its form (number, daily number, status, state, review, reference), or None."""
	if not frappe.has_permission(doctype, "read", name):
		return None
	info = frappe.db.get_value(
		ENTRY,
		{"voucher_type": doctype, "voucher_no": name},
		[
			"name",
			"register_number",
			"daily_number",
			"fiscal_year",
			"status",
			"state",
			"reviewed_by",
			"reference_number",
			"reference_voucher_no",
		],
		as_dict=True,
	)
	if info and info.status in OPEN:
		info.may_review = may_review()
	if info and info.reviewed_by:
		info.reviewed_by = get_fullname(info.reviewed_by)
	return info
