"""Production Analytics using the same Jalali buckets as Stock Analytics."""

import frappe
from frappe import _, scrub
from frappe.utils import getdate, today

from erpnext.manufacturing.report.production_analytics import production_analytics as upstream

from rahparvaz.localization.stock_analytics import _period_label, _period_ranges


def execute(filters=None):
	filters = frappe._dict(filters or {})
	ranges = [
		(start, end, _period_label(end, filters))
		for start, end in _period_ranges(filters)
	]
	period_columns = [
		{"label": label, "fieldname": scrub(label), "fieldtype": "Float", "width": 120}
		for _start, _end, label in ranges
	]
	columns = upstream.get_columns(period_columns)
	labels = [scrub(label) for _start, _end, label in ranges]
	periodic_data = {
		status: {label: 0 for label in labels}
		for status in upstream.WORK_ORDER_STATUS_LIST
	}
	for entry in upstream.get_work_orders(filters):
		if entry.status == "Completed":
			if not entry.actual_end_date:
				continue
			label = scrub(upstream.get_period_for_date(getdate(entry.actual_end_date), ranges))
			if label:
				periodic_data["Completed"][label] += 1
			continue
		label = scrub(upstream.get_period_for_date(getdate(entry.creation), ranges))
		if not label:
			continue
		if entry.status in ("Not Started", "Closed", "Stopped"):
			periodic_data[entry.status][label] += 1
		elif entry.planned_end_date and getdate(today()) > getdate(entry.planned_end_date):
			periodic_data["Overdue"][label] += 1
		else:
			periodic_data["Pending"][label] += 1
	data = []
	for status in upstream.WORK_ORDER_STATUS_LIST:
		row = {"status": _(status)}
		for _start, _end, label in ranges:
			row[scrub(label)] = periodic_data[status].get(scrub(label), 0)
		data.append(row)
	chart = upstream.get_chart_data(periodic_data, period_columns)
	return columns, data, None, chart
