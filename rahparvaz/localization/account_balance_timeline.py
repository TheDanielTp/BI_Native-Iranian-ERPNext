"""Jalali periods for ERPNext's Account Balance Timeline dashboard source."""

from datetime import timedelta

import frappe
from frappe.utils import getdate, nowdate
from frappe.utils.dashboard import cache_source
from frappe.utils.dateutils import get_from_date_from_timespan

from erpnext.accounts.dashboard_chart_source.account_balance_timeline import (
	account_balance_timeline as upstream,
)

from rahparvaz.localization.calendar import get_jalali_period_list
from rahparvaz.localization.export_dates import date_for_display


def _dates(from_date, to_date, interval):
	start, end = getdate(from_date), getdate(to_date)
	if start > end:
		frappe.throw("To Date cannot be less than From Date")
	if interval in ("Monthly", "Quarterly", "Half-Yearly", "Yearly"):
		return [period.to_date for period in get_jalali_period_list(
			None, None, start, end, "Date Range", interval, ignore_fiscal_year=True,
		)]
	if interval == "Weekly":
		start -= timedelta(days=(start.weekday() - 5) % 7)
		result = []
		while start <= end:
			period_end = min(start + timedelta(days=6), end)
			result.append(period_end)
			start = period_end + timedelta(days=1)
		return result
	if interval == "Daily":
		return [start + timedelta(days=days) for days in range((end - start).days + 1)]
	frappe.throw("Unsupported dashboard interval: {0}".format(interval))


@frappe.whitelist()
@cache_source
def get(
	chart_name=None, chart=None, no_cache=None, filters=None,
	from_date=None, to_date=None, timespan=None, time_interval=None,
	heatmap_year=None,
):
	if chart_name:
		chart = frappe.get_doc("Dashboard Chart", chart_name)
	else:
		chart = frappe._dict(frappe.parse_json(chart))
	timespan = chart.timespan
	if timespan == "Select Date Range":
		from_date, to_date = chart.from_date, chart.to_date
	interval = chart.time_interval
	filters = frappe.parse_json(filters) or frappe.parse_json(chart.filters_json) or {}
	account = filters.get("account")
	# Preserve the source's account validation and existing report permissions.
	if chart_name and not account:
		frappe.throw("Account is not set for the dashboard chart")
	if chart_name and not frappe.db.exists("Account", account):
		frappe.throw("Account does not exist")
	to_date = to_date or nowdate()
	if not from_date:
		from_date = get_from_date_from_timespan(to_date, timespan)
	dates = _dates(from_date, to_date, interval)
	if not dates:
		return {"labels": [], "datasets": [{"name": account, "values": []}]}
	entries = upstream.get_gl_entries(account, dates[-1] + timedelta(days=1))
	result = upstream.build_result(account, dates, entries)
	return {
		"labels": [date_for_display(day) for day, _balance in result],
		"datasets": [{"name": account, "values": [balance for _day, balance in result]}],
	}
