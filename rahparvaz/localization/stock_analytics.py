"""Stock Analytics with Jalali buckets and the upstream stock-balance algorithm."""

from datetime import timedelta

import frappe
from frappe import _, scrub
from frappe.utils import getdate

from erpnext.accounts.utils import get_fiscal_year
from erpnext.stock.report.stock_analytics import stock_analytics as upstream

from rahparvaz.localization.calendar import (
	PERSIAN_DIGITS,
	_bucket_start,
	_label,
	format_jalali,
	from_jalali,
	get_jalali_period_list,
)


def _period_ranges(filters):
	start, end = getdate(filters.from_date), getdate(filters.to_date)
	if start > end:
		frappe.throw(_("To Date cannot be less than From Date"))
	if filters.range in ("Monthly", "Quarterly"):
		width = 1 if filters.range == "Monthly" else 3
		year, month = _bucket_start(start, width)
		start = from_jalali(year, month, 1)
		periods = get_jalali_period_list(
			None,
			None,
			start,
			end,
			"Date Range",
			filters.range,
			ignore_fiscal_year=True,
		)
		return [(period.from_date, period.to_date) for period in periods]
	if filters.range == "Weekly":
		start -= timedelta(days=(start.weekday() - 5) % 7)
		result = []
		while start <= end:
			period_end = min(start + timedelta(days=6), end)
			result.append((start, period_end))
			start = period_end + timedelta(days=1)
		return result
	if filters.range == "Yearly":
		start = getdate(get_fiscal_year(start, company=filters.company)[1])
		result = []
		while start <= end:
			period_end = min(getdate(get_fiscal_year(start, company=filters.company)[2]), end)
			result.append((start, period_end))
			start = period_end + timedelta(days=1)
		return result
	frappe.throw(_("Unsupported report periodicity: {0}").format(filters.range))


def _period_label(day, filters):
	if filters.range in ("Monthly", "Quarterly"):
		width = 1 if filters.range == "Monthly" else 3
		return _label(*_bucket_start(day, width), width)
	if filters.range == "Weekly":
		day = getdate(day)
		start = day - timedelta(days=(day.weekday() - 5) % 7)
		return f"هفته {format_jalali(start)} تا {format_jalali(start + timedelta(days=6))}".translate(
			PERSIAN_DIGITS
		)
	return str(get_fiscal_year(day, company=filters.company)[0]).translate(PERSIAN_DIGITS)


def _periodic_data(entries, filters, ranges):
	"""Preserve ERPNext's reconciliation and carried-forward warehouse balance rules."""
	expected = [_period_label(end, filters) for _start, end in ranges]
	range_start = getdate(ranges[0][0]) if ranges else None
	periodic_data = {}
	for entry in entries:
		period = _period_label(entry.posting_date, filters)
		balance_quantity = 0
		upstream.fill_intermediate_periods(periodic_data, entry.item_code, period, expected)
		if periodic_data.get(entry.item_code) and not periodic_data[entry.item_code].get(period):
			periodic_data[entry.item_code][period] = periodic_data[entry.item_code]["balance"].copy()
		if entry.voucher_type == "Stock Reconciliation" and not entry.batch_no:
			balance_quantity = (
				periodic_data.get(entry.item_code, {}).get("balance", {}).get(entry.warehouse) or 0
			)
			quantity_difference = entry.qty_after_transaction - balance_quantity
		else:
			quantity_difference = entry.actual_qty
		value = quantity_difference if filters.value_quantity == "Quantity" else entry.stock_value_difference
		item = periodic_data.setdefault(entry.item_code, {})
		item.setdefault("balance", {}).setdefault(entry.warehouse, 0.0)
		item.setdefault(period, {}).setdefault(entry.warehouse, 0.0)
		item["balance"][entry.warehouse] += value
		item[period][entry.warehouse] = item["balance"][entry.warehouse]
		# Movements before the first period make its opening balance.
		if range_start and getdate(entry.posting_date) < range_start:
			item[upstream.OPENING_KEY] = item["balance"].copy()
	return periodic_data


def execute(filters=None):
	upstream.is_reposting_item_valuation_in_progress()
	filters = frappe._dict(filters or {})
	ranges = _period_ranges(filters)
	period_columns = [
		{"label": label, "fieldname": scrub(label), "fieldtype": "Float", "width": 120}
		for _start, end in ranges
		for label in (_period_label(end, filters),)
	]
	columns = upstream.get_columns(period_columns)
	items = upstream.get_items(filters)
	entries = upstream.get_stock_ledger_entries(filters, items)
	item_details = upstream.get_item_details(items, entries)
	periodic_data = _periodic_data(entries, filters, ranges)
	today = getdate()
	data = []
	for item in item_details.values():
		row = {
			"name": item.name,
			"item_name": item.item_name,
			"item_group": item.item_group,
			"uom": item.stock_uom,
			"brand": item.brand,
		}
		previous = sum(periodic_data.get(item.name, {}).get(upstream.OPENING_KEY, {}).values())
		for start, end in ranges:
			period = _period_label(end, filters)
			balance = periodic_data.get(item.name, {}).get(period)
			if balance:
				row[scrub(period)] = previous = sum(balance.values())
			else:
				row[scrub(period)] = previous if today >= start else None
		data.append(row)
	return columns, data, None, upstream.get_chart_data(period_columns)
