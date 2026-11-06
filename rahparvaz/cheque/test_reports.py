"""Checks for the cheque reports (slice I3): the statement, the cash forecast, the buckets, the calendar's events.

Run with ``bench --site <site> execute rahparvaz.cheque.test_reports.run_all``. Every check runs in a savepoint in the test company.
"""

import frappe
from frappe.utils import add_days, getdate, nowdate

from rahparvaz.cheque import reports
from rahparvaz.cheque.test_cheque import ChequeWorld
from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili.sample_data import COMPANY


def run_all():
	results = {}
	for check in (run_bucket_check, run_statement_check, run_forecast_check, run_calendar_check):
		results[check.__name__] = check()
	return results


def _world():
	"""Received: A in hand (+10 days, 1000), B in collection (+40, 500), C in hand overdue (-5, 200), E collected (700), F returned
	(+1, 100); issued: D (+10, 300) and G cleared (+3, 50)."""
	w = ChequeWorld()
	today = nowdate()
	made = {}
	for key, kind, amount, days in (
		("A", "Received", 1000, 10),
		("B", "Received", 500, 40),
		("C", "Received", 200, -5),
		("E", "Received", 700, 2),
		("F", "Received", 100, 1),
		("D", "Issued", 300, 10),
		("G", "Issued", 50, 3),
	):
		cheque = w.cheque(
			kind,
			amount=amount,
			issue_date=add_days(today, min(days, 0) - 1),
			due_date=add_days(today, days),
			number=f"R{key}",
		)
		cheque.submit()
		made[key] = cheque
	made["B"].run_step("deposit")
	made["E"].run_step("deposit")
	made["E"].run_step("collect")
	made["F"].run_step("deposit")
	made["F"].run_step("bounce")
	made["G"].run_step("clear")
	return w, made


@_isolated
def run_bucket_check():
	assert str(reports.bucket_start("2026-10-20", "Week")) == "2026-10-17", (
		"Tuesday belongs to the week that began on Saturday"
	)
	assert str(reports.bucket_start("2026-10-24", "Week")) == "2026-10-24", "Saturday starts a week"
	assert str(reports.bucket_start("2026-10-23", "Week")) == "2026-10-17", "Friday ends a week"
	assert str(reports.bucket_start("2026-10-20", "Month")) == "2026-10-01"
	assert str(reports.bucket_start("2026-10-20", "Day")) == "2026-10-20"
	return "ok"


@_isolated
def run_statement_check():
	w, made = _world()
	_columns, rows = reports.statement(frappe._dict(company=COMPANY))
	names = {row.name: row for row in rows}
	assert set(names) == {cheque.name for cheque in made.values()}, (
		"every submitted cheque, no draft or cancelled one"
	)
	assert [row.due_date for row in rows] == sorted(row.due_date for row in rows), "oldest due date first"
	assert names[made["C"].name].overdue == 1 and names[made["C"].name].days_to_due == -5
	assert names[made["A"].name].overdue == 0 and names[made["A"].name].days_to_due == 10
	assert names[made["E"].name].overdue == 0, "a collected cheque is never overdue"
	only = reports.statement(frappe._dict(company=COMPANY, status="In Hand"))[1]
	assert {row.name for row in only} == {made["A"].name, made["C"].name}
	issued = reports.statement(frappe._dict(company=COMPANY, cheque_type="Issued"))[1]
	assert {row.name for row in issued} == {made["D"].name, made["G"].name}
	window = reports.statement(
		frappe._dict(company=COMPANY, from_date=add_days(nowdate(), 5), to_date=add_days(nowdate(), 20))
	)[1]
	assert {row.name for row in window} == {made["A"].name, made["D"].name}
	summary = {item["label"]: item["value"] for item in reports.statement_summary(rows)}
	assert summary == {
		"In Hand": 1200,
		"In Collection": 500,
		"Collected": 700,
		"Returned": 100,
		"Issued": 300,
		"Cleared": 50,
	}, summary
	_expect_error(lambda: reports.statement(frappe._dict()), "Company is required")
	# A party with no cheque has an empty statement.
	assert reports.statement(frappe._dict(company=COMPANY, party=w.masters["customer_b"]))[1] == []
	return "ok"


@_isolated
def run_forecast_check():
	w, _made = _world()
	_columns, data = reports.forecast(frappe._dict(company=COMPANY, from_date=nowdate(), bucket="Week"))
	assert data[0]["period"] == "Overdue" and data[0]["inflow"] == 200 and data[0]["outflow"] == 0, data[0]
	assert round(sum(row["inflow"] for row in data), 2) == 1700, (
		"A, B and C are expected; the collected and returned ones are not"
	)
	assert round(sum(row["outflow"] for row in data), 2) == 300, (
		"only the issued cheque not yet cleared is owed"
	)
	assert data[-1]["balance"] == 1400 and sum(row["count"] for row in data) == 4
	monthly = reports.forecast(frappe._dict(company=COMPANY, from_date=nowdate(), bucket="Month"))[1]
	assert round(sum(row["net"] for row in monthly), 2) == 1400
	# Past the horizon nothing more is counted.
	short = reports.forecast(
		frappe._dict(company=COMPANY, from_date=nowdate(), to_date=add_days(nowdate(), 20), bucket="Day")
	)[1]
	assert round(sum(row["inflow"] for row in short), 2) == 1200, "A and the overdue C only"
	by_bank = reports.forecast(
		frappe._dict(company=COMPANY, from_date=nowdate(), own_bank_account=w.bank_account)
	)[1]
	assert by_bank, "the filter on the company bank account matches the cheques made with it"
	return "ok"


@_isolated
def run_calendar_check():
	_w, made = _world()
	start, end = add_days(nowdate(), -10), add_days(nowdate(), 50)
	events = reports.calendar_events(start, end)
	# The calendar spans every company; the site may hold other companies' cheques in these dates.
	assert {cheque.name for cheque in made.values()} <= {event["name"] for event in events}
	by_name = {event["name"]: event for event in events}
	assert by_name[made["A"].name]["start"] == getdate(add_days(nowdate(), 10))
	assert by_name[made["F"].name]["color"] != by_name[made["A"].name]["color"], "the colour is the status"
	narrow = reports.calendar_events(add_days(nowdate(), 9), add_days(nowdate(), 11))
	assert {event["name"] for event in narrow} == {made["A"].name, made["D"].name}
	return "ok"
