"""Short-term and long-term cheques (HK-T2a).

An amount expected within twelve months after the reporting date is current; a later one is non-current. A long-term cheque
is therefore kept in its own account, under the non-current groups of the chart, and the Statement of Financial Position shows
it there. Each year end moves the ones that now fall within twelve months to the current account: that is one ``change_term``
step per cheque, dated the reporting date.

A company that sets no long-term account in Cheque Settings keeps every cheque as current. So does one that chooses
Short-Term on a cheque: the standard lets a receivable of the normal operating cycle stay current however late it falls due.
Nothing here overrides that choice; only the opposite, a long-term cheque that became current, is reported and moved.
"""

import frappe
from frappe import _
from frappe.utils import add_months, getdate, nowdate

from rahparvaz.cheque import (
	FIRST_STATUS,
	ISSUED,
	LONG_TERM,
	LONG_TERM_NOTES_PAYABLE,
	LONG_TERM_NOTES_RECEIVABLE,
	RECEIVED,
	SHORT_TERM,
	STEPS,
	expected_date,
)

MONTHS = 12
# The role that holds a long-term cheque in its first status, and the type of cheque.
STARTING_ROLES = {LONG_TERM_NOTES_RECEIVABLE: RECEIVED, LONG_TERM_NOTES_PAYABLE: ISSUED}


def after_a_year(day, reporting_date):
	"""Whether ``day`` is more than twelve months after the reporting date."""
	return getdate(day) > getdate(add_months(getdate(reporting_date), MONTHS))


def keeps_long_term(company, cheque_type):
	"""Whether the company has the account its long-term cheques of this type start in."""
	from rahparvaz.cheque.vouchers import role_account

	role = next(role for role, kind in STARTING_ROLES.items() if kind == cheque_type)
	return bool(role_account(company, role, required=False))


def term_for(cheque):
	"""The term of a cheque whose user left it empty, as it is submitted. An opening cheque is short-term unless the user says
	otherwise: its balance is already in an account that the opening entry chose."""
	if (
		not cheque.opening_balance
		and after_a_year(expected_date(cheque), cheque.transaction_date)
		and keeps_long_term(cheque.company, cheque.cheque_type)
	):
		return LONG_TERM
	return SHORT_TERM


def count_after_a_year(company, cheque_type):
	"""How many cheques of the type, in their first status, are expected more than twelve months from now."""
	rows = frappe.get_all(
		"Cheque",
		filters={
			"company": company,
			"docstatus": 1,
			"cheque_type": cheque_type,
			"status": FIRST_STATUS[cheque_type],
		},
		fields=["due_date", "agreement_date"],
		limit_page_length=0,
	)
	return sum(1 for row in rows if after_a_year(expected_date(row), nowdate()))


def due_for_current(company, as_on, every=False):
	"""The long-term cheques held on ``as_on`` whose money is expected within twelve months after it: they are current now.

	``moved_on`` is set for a cheque whose last voucher is later than ``as_on``: its history has to stay in date order, so that
	step is undone before the cheque is moved on ``as_on``. ``every`` counts the cheques this user may not see too: the year
	end asks about the company, not about its user.
	"""
	as_on = getdate(as_on)
	rows = (frappe.get_all if every else frappe.get_list)(
		"Cheque",
		filters={
			"company": company,
			"docstatus": 1,
			"term": LONG_TERM,
			"status": ["in", STEPS["change_term"].starts],
			"transaction_date": ["<=", as_on],
		},
		fields=[
			"name",
			"title",
			"cheque_type",
			"status",
			"amount",
			"due_date",
			"agreement_date",
			"transaction_date",
		],
		order_by="due_date, name",
		limit_page_length=0,
	)
	found = []
	for row in rows:
		if after_a_year(expected_date(row), as_on):
			continue
		last = frappe.get_doc("Cheque", row.name).last_voucher_date()
		row.moved_on = last if last and last > as_on else None
		row.received = int(row.cheque_type == RECEIVED)
		found.append(row)
	return found


@frappe.whitelist()
def get_due_for_current(company, as_on):
	_check(company)
	return due_for_current(company, as_on)


@frappe.whitelist()
def move_to_current(company, as_on):
	"""Move each of those cheques to its current account with a voucher dated ``as_on``: {"moved": n, "left": [names]}."""
	_check(company)
	rows = due_for_current(company, as_on)
	movable = [row.name for row in rows if not row.moved_on]
	for name in movable:
		frappe.get_doc("Cheque", name).run_step("change_term", posting_date=as_on)
	return {"moved": len(movable), "left": [row.name for row in rows if row.moved_on]}


def _check(company):
	frappe.get_doc("Company", company).check_permission("read")
	frappe.has_permission("Cheque", "read", throw=True)


def year_end_problems(doc):
	"""``rahparvaz_year_end_checks``: long-term cheques that are current at the year end being closed."""
	from rahparvaz.year_end.closing import year_dates

	_start, end, _opening = year_dates(doc)
	count = sum(1 for row in due_for_current(doc.company, end, every=True) if not row.moved_on)
	if not count:
		return []
	return [
		_(
			"{0} long-term cheques are expected within twelve months after the year end: move them to current from the Cheque Statement."
		).format(count)
	]
