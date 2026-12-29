"""Renumbering (مرتب‌سازی اسناد): put the temporary documents of a fiscal year in the order of their posting date. A reviewed
document is still open and is renumbered with them, keeping its review: were it left out, one review would hold the numbers of
every document before it.

Back-dated vouchers are numbered when they are posted, so after a period the numbers no longer follow the dates. Renumbering
re-assigns the **same set of numbers** to the temporary documents in (posting date, creation, voucher) order, so no gap can be
made. Permanent and final documents keep their numbers, and so do temporary ones numbered below the last permanent number
(renumbering them would leave holes in the permanent block). The daily numbers of the affected dates follow. Every change goes
to the entry's trail; nothing about the vouchers themselves changes.
"""

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.register import LOCKED, OPEN
from rahparvaz.register.core import ENTRY
from rahparvaz.register.status import _trail, changer_role, may_change

PREVIEW_ROWS = 50


def _tail(company, fiscal_year):
	"""The open entries above the last permanent number: [(entry, number, posting_date, voucher_type, voucher_no, created)]."""
	frappe.get_doc("Company", company).check_permission("read")
	highest = frappe.db.sql(
		f"select ifnull(max(register_number), 0) from `tab{ENTRY}` where company = %s and fiscal_year = %s and status in %s",  # nosec B608
		(company, fiscal_year, LOCKED),
	)[0][0]
	return frappe.db.sql(
		f"""select e.name, e.register_number, e.posting_date, e.voucher_type, e.voucher_no,
		ifnull((select min(gl.creation) from `tabGL Entry` gl where gl.voucher_type = e.voucher_type and gl.voucher_no = e.voucher_no), e.numbered_on)
		from `tab{ENTRY}` e where e.company = %s and e.fiscal_year = %s and e.status in %s and e.register_number > %s
		order by e.register_number""",  # nosec B608
		(company, fiscal_year, OPEN, highest),
	)


def plan(company, fiscal_year):
	"""[(entry name, old number, new number)] for the entries whose number would change."""
	tail = _tail(company, fiscal_year)
	numbers = [row[1] for row in tail]
	ordered = sorted(tail, key=lambda row: (row[2], row[5], row[4]))
	return [(row[0], row[1], new) for row, new in zip(ordered, numbers, strict=False) if row[1] != new]


@frappe.whitelist()
def preview(company, fiscal_year):
	frappe.has_permission("Voucher Register Entry", "read", throw=True)
	changes = plan(company, fiscal_year)
	return {"changed": len(changes), "first": changes[:PREVIEW_ROWS]}


@frappe.whitelist()
def apply(company, fiscal_year, reason):
	"""Renumber the temporary tail of the fiscal year. The changer role, with a reason."""
	if not may_change():
		frappe.throw(_("Only {0} can renumber documents.").format(changer_role()), frappe.PermissionError)
	if not (reason or "").strip():
		frappe.throw(_("Give the reason."))
	changes = plan(company, fiscal_year)
	if not changes:
		return 0
	offset = (
		cint(
			frappe.db.sql(
				f"select ifnull(max(register_number), 0) from `tab{ENTRY}` where company = %s and fiscal_year = %s",
				(company, fiscal_year),
			)[0][0]
		)
		+ 1
	)  # nosec B608
	# Two phases: the unique number is never held by two entries at once.
	for name, _old, new in changes:
		frappe.db.set_value(ENTRY, name, "register_number", offset + new, update_modified=False)
	for name, old, new in changes:
		frappe.db.set_value(ENTRY, name, "register_number", new, update_modified=False)
		_trail(name, _("renumbered {0} -> {1}: {2}").format(old, new, reason))
	_renumber_days(company, [name for name, _old, _new in changes])
	return len(changes)


def _renumber_days(company, names):
	"""The daily numbers of the dates the changed entries are on, in number order."""
	dates = {
		row[0]
		for row in frappe.db.sql(f"select posting_date from `tab{ENTRY}` where name in %s", (tuple(names),))
	}  # nosec B608
	for date in dates:
		rows = frappe.db.sql(
			f"select name from `tab{ENTRY}` where company = %s and posting_date = %s order by fiscal_year, register_number",
			(company, date),  # nosec B608
		)
		for position, (name,) in enumerate(rows, start=1):
			frappe.db.set_value(ENTRY, name, "daily_number", position, update_modified=False)
