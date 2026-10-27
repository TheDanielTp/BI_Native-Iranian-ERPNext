"""Jalali chart periods for ERPNext's manufacturing summary reports.

The upstream reports continue to own their filters, data queries, columns, and
non-period charts. Only their monthly chart aggregation is replaced here.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from erpnext.manufacturing.report.job_card_summary import job_card_summary
from erpnext.manufacturing.report.work_order_summary import work_order_summary

from rahparvaz.localization.calendar import get_jalali_period_list


def _periods(filters):
	return get_jalali_period_list(
		None,
		None,
		filters.from_date,
		filters.to_date,
		"Date Range",
		"Monthly",
		ignore_fiscal_year=True,
	)


def _period_for_date(value, periods):
	if not value:
		return None
	day = getdate(value)
	return next((period for period in periods if period.from_date <= day <= period.to_date), None)


def work_order_quantity_chart(data, filters):
	periods = _periods(filters)
	values = {period.key: {"pending": 0, "completed": 0} for period in periods}
	for row in data:
		period = _period_for_date(row.planned_start_date, periods)
		if period:
			values[period.key]["pending"] += flt(row.qty) - flt(row.produced_qty)
			values[period.key]["completed"] += flt(row.produced_qty)
	return {
		"data": {
			"labels": [period.label for period in periods],
			"datasets": [
				{"name": _("Pending"), "values": [values[p.key]["pending"] for p in periods]},
				{"name": _("Completed"), "values": [values[p.key]["completed"] for p in periods]},
			],
		},
		"type": "bar",
		"barOptions": {"stacked": 1},
	}


def job_card_chart(data, filters):
	periods = _periods(filters)
	values = {period.key: {"open": 0, "completed": 0} for period in periods}
	for row in data:
		period = _period_for_date(row.posting_date, periods)
		if period:
			status = "completed" if row.status == "Completed" else "open"
			values[period.key][status] += 1
	return {
		"data": {
			"labels": [period.label for period in periods],
			"datasets": [
				{"name": _("Open"), "values": [values[p.key]["open"] for p in periods]},
				{"name": _("Completed"), "values": [values[p.key]["completed"] for p in periods]},
			],
		},
		"type": "bar",
	}


def execute_work_order(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("age"):
		filters.age = 0
	data = work_order_summary.get_data(filters)
	columns = work_order_summary.get_columns(filters)
	if filters.get("charts_based_on") == "Quantity":
		chart = work_order_quantity_chart(data, filters)
	else:
		chart = work_order_summary.get_chart_data(data, filters)
	return columns, data, None, chart


def execute_job_card(filters=None):
	filters = frappe._dict(filters or {})
	data = job_card_summary.get_data(filters)
	columns = job_card_summary.get_columns(filters)
	return columns, data, None, job_card_chart(data, filters)
