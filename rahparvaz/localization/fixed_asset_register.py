"""Jalali monthly chart for ERPNext Fixed Asset Register."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from erpnext.assets.report.fixed_asset_register import fixed_asset_register as upstream

from rahparvaz.localization.calendar import _bucket_start, get_jalali_period_list


def prepare_chart_data(data, filters):
	if not data:
		return None
	if filters.get("filter_based_on") in ("Date Range", "Fiscal Year"):
		date_field = frappe.scrub(filters.get("date_based_on") or "Purchase Date")
		if filters.filter_based_on == "Fiscal Year":
			start, end = filters.year_start_date, filters.year_end_date
		else:
			start, end = filters.from_date, filters.to_date
	else:
		date_field = "purchase_date"
		dates = [getdate(row.get(date_field)) for row in data if row.get(date_field)]
		if not dates:
			return None
		start, end = min(dates), max(dates)
	periods = get_jalali_period_list(
		None,
		None,
		start,
		end,
		"Date Range",
		"Monthly",
		ignore_fiscal_year=True,
	)
	values = {period.key: {"asset_value": 0, "depreciated_amount": 0} for period in periods}
	for row in data:
		date = row.get(date_field)
		if not date or not (getdate(start) <= getdate(date) <= getdate(end)):
			continue
		year, month = _bucket_start(date, 1)
		bucket = values[f"j{year}_{month:02d}"]
		bucket["asset_value"] += flt(row.get("asset_value"))
		bucket["depreciated_amount"] += flt(row.get("depreciated_amount"))
	return {
		"data": {
			"labels": [period.label for period in periods],
			"datasets": [
				{"name": _("Asset Value"), "values": [values[p.key]["asset_value"] for p in periods]},
				{
					"name": _("Depreciated Amount"),
					"values": [values[p.key]["depreciated_amount"] for p in periods],
				},
			],
		},
		"type": "bar",
		"barOptions": {"stacked": 1},
	}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = upstream.get_columns(filters)
	data = upstream.get_data(filters)
	chart = (
		prepare_chart_data(data, filters)
		if filters.get("group_by") not in ("Asset Category", "Location")
		else {}
	)
	return columns, data, None, chart
