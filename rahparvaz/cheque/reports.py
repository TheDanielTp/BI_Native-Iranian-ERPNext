"""Cheque reports (slice I3): the statement by status and due date, the cash forecast, and the calendar's events.

Only submitted cheques count. A received cheque is *expected* money while it is in hand or in collection (a returned one is
not: it must be deposited again or settled another way); an issued cheque is money *owed* while it is issued and not cleared.
The money is expected on the agreement date when the parties agreed on one, otherwise on the due date. A cheque held as a
guarantee is neither expected nor overdue.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from rahparvaz.cheque import (
	COLLECTED,
	ENDORSED,
	GIVEN_BACK,
	GUARANTEE,
	IN_COLLECTION,
	IN_HAND,
	IN_LEGAL_ACTION,
	ISSUED_STATUS,
	OVERDUE_STATUSES,
	RECEIVED,
	WRITTEN_OFF,
	expected_date,
)
from rahparvaz.utils.permissions import and_match_condition

EXPECTED_IN = (IN_HAND, IN_COLLECTION)
EXPECTED_ON = "ifnull(agreement_date, due_date)"


def _company(filters):
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	frappe.has_permission("Cheque", "read", throw=True)


def cheques(filters, statuses=None):
	"""The submitted cheques that match the filters, as dicts, by the day their money is expected."""
	_company(filters)
	conditions, values = ["docstatus = 1", "company = %(company)s"], {"company": filters.company}
	for key in ("cheque_type", "party_type", "party", "status", "own_bank_account", "term", "nature"):
		if filters.get(key):
			conditions.append(f"`{key}` = %({key})s")
			values[key] = filters[key]
	if statuses:
		conditions.append("status in %(statuses)s")
		values["statuses"] = tuple(statuses)
	if filters.get("from_date"):
		conditions.append(f"{EXPECTED_ON} >= %(from_date)s")
		values["from_date"] = filters.from_date
	if filters.get("to_date"):
		conditions.append(f"{EXPECTED_ON} <= %(to_date)s")
		values["to_date"] = filters.to_date
	return frappe.db.sql(
		f"""select name, cheque_type, cheque_number, sayad_id, party_type, party, party_name, bank_name, branch, amount, issue_date,
		due_date, agreement_date, {EXPECTED_ON} as expected_on, status, term, nature, held_in, endorsed_to, own_bank_account
		from `tabCheque` where {" and ".join(conditions)}{and_match_condition("Cheque")} order by expected_on, name""",  # nosec B608 - fixed text, values bound
		values,
		as_dict=True,
	)


# --- Statement ----------------------------------------------------------------------------------------------------------


def statement(filters):
	as_on = getdate(filters.get("as_on") or nowdate())
	rows = cheques(filters, [filters.status] if filters.get("status") else None)
	for row in rows:
		row["days_to_due"] = (getdate(row.expected_on) - as_on).days
		row["overdue"] = int(
			row.status in OVERDUE_STATUSES[row.cheque_type]
			and row.nature != GUARANTEE
			and row["days_to_due"] < 0
		)
	return statement_columns(), rows


def statement_columns():
	return [
		{"fieldname": "name", "label": _("Cheque"), "fieldtype": "Link", "options": "Cheque", "width": 120},
		{"fieldname": "cheque_type", "label": _("Type"), "fieldtype": "Data", "width": 80},
		{"fieldname": "cheque_number", "label": _("Cheque Number"), "fieldtype": "Data", "width": 110},
		{"fieldname": "sayad_id", "label": _("Sayad ID"), "fieldtype": "Data", "width": 150},
		{"fieldname": "party_name", "label": _("Party"), "fieldtype": "Data", "width": 180},
		{"fieldname": "bank_name", "label": _("Bank"), "fieldtype": "Data", "width": 110},
		{"fieldname": "due_date", "label": _("Due Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "agreement_date", "label": _("Agreement Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "days_to_due", "label": _("Days to Due"), "fieldtype": "Int", "width": 90},
		{"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
		{"fieldname": "overdue", "label": _("Overdue"), "fieldtype": "Check", "width": 70},
		{"fieldname": "term", "label": _("Cheque Term"), "fieldtype": "Data", "width": 90},
		{"fieldname": "nature", "label": _("Cheque Nature"), "fieldtype": "Data", "width": 90},
		{
			"fieldname": "held_in",
			"label": _("Held In Account"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 180,
		},
	]


def statement_summary(rows):
	"""Totals by status: what the headline numbers of the report show."""
	totals = {}
	for row in rows:
		totals[row["status"]] = flt(totals.get(row["status"], 0)) + flt(row["amount"])
	return [
		{"label": _(status), "value": value, "datatype": "Currency"}
		for status, value in sorted(totals.items())
	]


# --- Forecast -----------------------------------------------------------------------------------------------------------


def bucket_start(day, size):
	"""The first day of the day, week (starting Saturday, the Iranian week) or month that holds ``day``."""
	day = getdate(day)
	if size == "Day":
		return day
	if size == "Week":
		return add_days(day, -((day.weekday() - 5) % 7))
	return day.replace(day=1)


def forecast(filters):
	"""Money expected from received cheques and owed on issued ones, by date bucket, with a running balance.

	Cheques already overdue (expected before ``from_date``) and still open form their own first row.
	"""
	size = filters.get("bucket") or "Week"
	start = getdate(filters.get("from_date") or nowdate())
	rows = cheques(
		frappe._dict({**filters, "status": None, "from_date": None, "to_date": filters.get("to_date")}),
		(*EXPECTED_IN, ISSUED_STATUS),
	)
	buckets = {}
	for row in rows:
		if row.nature == GUARANTEE:
			continue
		key = None if getdate(row.expected_on) < start else bucket_start(row.expected_on, size)
		bucket = buckets.setdefault(key, {"inflow": 0.0, "outflow": 0.0, "count": 0})
		bucket["inflow" if row.cheque_type == RECEIVED else "outflow"] += flt(row.amount)
		bucket["count"] += 1
	data, running = [], 0.0
	for key in sorted(buckets, key=lambda value: (value is not None, value or start)):
		bucket = buckets[key]
		running += bucket["inflow"] - bucket["outflow"]
		data.append(
			{
				"period": _("Overdue") if key is None else str(key),
				"inflow": bucket["inflow"],
				"outflow": bucket["outflow"],
				"net": bucket["inflow"] - bucket["outflow"],
				"balance": running,
				"count": bucket["count"],
			}
		)
	return forecast_columns(), data


def forecast_columns():
	return [
		{"fieldname": "period", "label": _("Period Starting"), "fieldtype": "Data", "width": 140},
		{"fieldname": "count", "label": _("Cheques"), "fieldtype": "Int", "width": 80},
		{"fieldname": "inflow", "label": _("Expected In"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "outflow", "label": _("Due Out"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "net", "label": _("Net"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "balance", "label": _("Running Balance"), "fieldtype": "Currency", "width": 150},
	]


# --- Calendar -----------------------------------------------------------------------------------------------------------

COLORS = {
	IN_HAND: "#2490ef",
	IN_COLLECTION: "#f5a623",
	COLLECTED: "#29cd42",
	"Returned": "#ff5858",
	IN_LEGAL_ACTION: "#b52a2a",
	WRITTEN_OFF: "#525252",
	ENDORSED: "#7575ff",
	GIVEN_BACK: "#8d99a6",
	ISSUED_STATUS: "#2490ef",
	"Cleared": "#29cd42",
}


@frappe.whitelist()
def calendar_events(start, end, filters=None):
	"""The cheques whose money is expected between two dates, for the calendar view, coloured by status."""
	filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or [])
	if not frappe.has_permission("Cheque", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	events = []
	for dates in (
		[["agreement_date", "between", [start, end]]],
		[["agreement_date", "is", "not set"], ["due_date", "between", [start, end]]],
	):
		events += frappe.get_list(
			"Cheque",
			fields=["name", "title", "due_date", "agreement_date", "status", "amount", "cheque_type"],
			filters=[*filters, ["docstatus", "=", 1], *dates],
			limit_page_length=0,
		)
	return [
		{
			"name": event.name,
			"title": f"{event.title} · {event.amount:,.0f}",
			"start": expected_date(event),
			"end": expected_date(event),
			"allDay": 1,
			"color": COLORS.get(event.status, "#8d99a6"),
		}
		for event in events
	]
