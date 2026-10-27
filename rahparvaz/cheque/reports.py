"""Cheque reports (slice I3): the statement by status and due date, the cash forecast, and the calendar's events.

Only submitted cheques count. A received cheque is *expected* money while it is in hand or in collection (a returned one is
not: it must be deposited again or settled another way); an issued cheque is money *owed* while it is issued and not cleared.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from rahparvaz.cheque import COLLECTED, ENDORSED, GIVEN_BACK, IN_COLLECTION, IN_HAND, ISSUED_STATUS, RECEIVED
from rahparvaz.utils.permissions import and_match_condition

EXPECTED_IN = (IN_HAND, IN_COLLECTION)
OPEN_STATUSES = (IN_HAND, IN_COLLECTION, "Returned", ISSUED_STATUS)
CLOSED_STATUSES = (COLLECTED, ENDORSED, GIVEN_BACK, "Cleared", "Cancelled")


def _company(filters):
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	frappe.has_permission("Cheque", "read", throw=True)


def cheques(filters, statuses=None):
	"""The submitted cheques that match the filters, as dicts, oldest due date first."""
	_company(filters)
	conditions, values = ["docstatus = 1", "company = %(company)s"], {"company": filters.company}
	for key in ("cheque_type", "party_type", "party", "status", "own_bank_account"):
		if filters.get(key):
			conditions.append(f"`{key}` = %({key})s")
			values[key] = filters[key]
	if statuses:
		conditions.append("status in %(statuses)s")
		values["statuses"] = tuple(statuses)
	if filters.get("from_date"):
		conditions.append("due_date >= %(from_date)s")
		values["from_date"] = filters.from_date
	if filters.get("to_date"):
		conditions.append("due_date <= %(to_date)s")
		values["to_date"] = filters.to_date
	return frappe.db.sql(
		f"""select name, cheque_type, cheque_number, sayad_id, party_type, party, party_name, bank_name, branch, amount, issue_date,
		due_date, status, own_bank_account from `tabCheque` where {" and ".join(conditions)}{and_match_condition("Cheque")} order by due_date, name""",  # nosec B608 - fixed text, values bound
		values,
		as_dict=True,
	)


# --- Statement ----------------------------------------------------------------------------------------------------------


def statement(filters):
	as_on = getdate(filters.get("as_on") or nowdate())
	rows = cheques(filters, [filters.status] if filters.get("status") else None)
	for row in rows:
		row["days_to_due"] = (getdate(row.due_date) - as_on).days
		row["overdue"] = int(row.status in (IN_HAND, ISSUED_STATUS, "Returned") and row["days_to_due"] < 0)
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
		{"fieldname": "days_to_due", "label": _("Days to Due"), "fieldtype": "Int", "width": 90},
		{"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
		{"fieldname": "overdue", "label": _("Overdue"), "fieldtype": "Check", "width": 70},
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
	"""Money expected from received cheques and owed on issued ones, by due date bucket, with a running balance.

	Cheques already overdue (due before ``from_date``) and still open form their own first row.
	"""
	size = filters.get("bucket") or "Week"
	start = getdate(filters.get("from_date") or nowdate())
	rows = cheques(
		frappe._dict({**filters, "status": None, "from_date": None, "to_date": filters.get("to_date")}),
		(*EXPECTED_IN, ISSUED_STATUS),
	)
	buckets = {}
	for row in rows:
		key = None if getdate(row.due_date) < start else bucket_start(row.due_date, size)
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
	ENDORSED: "#7575ff",
	GIVEN_BACK: "#8d99a6",
	ISSUED_STATUS: "#2490ef",
	"Cleared": "#29cd42",
}


@frappe.whitelist()
def calendar_events(start, end, filters=None):
	"""The cheques falling due between two dates, for the calendar view (open ones coloured by status)."""
	filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or [])
	if not frappe.has_permission("Cheque", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	events = frappe.get_list(
		"Cheque",
		fields=["name", "title", "due_date", "status", "amount", "cheque_type"],
		filters=[*filters, ["docstatus", "=", 1], ["due_date", "between", [start, end]]],
		limit_page_length=0,
	)
	return [
		{
			"name": event.name,
			"title": f"{event.title} · {event.amount:,.0f}",
			"start": event.due_date,
			"end": event.due_date,
			"allDay": 1,
			"color": COLORS.get(event.status, "#8d99a6"),
		}
		for event in events
	]
