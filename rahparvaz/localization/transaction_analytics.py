"""Jalali period boundaries for ERPNext Sales and Purchase Analytics."""

from datetime import timedelta

import frappe
from frappe.utils import getdate

from erpnext.accounts.utils import get_fiscal_year
from erpnext.selling.report.sales_analytics import sales_analytics as upstream

from rahparvaz.localization.calendar import (
	PERSIAN_DIGITS,
	_bucket_start,
	_label,
	format_jalali,
	get_jalali_period_list,
)


class JalaliAnalytics(upstream.Analytics):
	def get_period_date_ranges(self):
		frequency = self.filters.range
		if frequency in ("Monthly", "Quarterly"):
			periods = get_jalali_period_list(
				None,
				None,
				self.filters.from_date,
				self.filters.to_date,
				"Date Range",
				frequency,
				ignore_fiscal_year=True,
			)
			self.periodic_daterange = [period.to_date for period in periods]
		elif frequency == "Weekly":
			start, end = getdate(self.filters.from_date), getdate(self.filters.to_date)
			start -= timedelta(days=(start.weekday() - 5) % 7)  # Saturday
			self.periodic_daterange = []
			while start <= end:
				period_end = min(start + timedelta(days=6), end)
				self.periodic_daterange.append(period_end)
				start = period_end + timedelta(days=1)
		elif frequency == "Yearly":
			start, end = getdate(self.filters.from_date), getdate(self.filters.to_date)
			start = getdate(get_fiscal_year(start, company=self.filters.company)[1])
			self.periodic_daterange = []
			while start <= end:
				financial_year = get_fiscal_year(start, company=self.filters.company)
				period_end = min(getdate(financial_year[2]), end)
				self.periodic_daterange.append(period_end)
				start = period_end + timedelta(days=1)
		else:
			super().get_period_date_ranges()

	def get_period(self, posting_date):
		frequency = self.filters.range
		if frequency in ("Monthly", "Quarterly"):
			width = 1 if frequency == "Monthly" else 3
			return _label(*_bucket_start(posting_date, width), width)
		if frequency == "Weekly":
			day = getdate(posting_date)
			start = day - timedelta(days=(day.weekday() - 5) % 7)
			end = start + timedelta(days=6)
			return f"هفته {format_jalali(start)} تا {format_jalali(end)}".translate(PERSIAN_DIGITS)
		return str(super().get_period(posting_date)).translate(PERSIAN_DIGITS)


def execute_sales(filters=None):
	filters = frappe._dict(filters or {})
	if filters.get("doc_type") == "All":
		filters.tree_type = "Customer"
		filters.value_quantity = "Value"
		filters.curves = "total"
		result = None
		for doctype in (
			"Quotation",
			"Sales Order",
			"Delivery Note",
			"Sales Invoice",
			"Sales Invoice (due)",
			"Payment Entry",
		):
			filters.doc_type = doctype
			result = upstream.append_report(doctype, result, JalaliAnalytics(filters).run())
		return result
	return JalaliAnalytics(filters).run()


def execute_purchase(filters=None):
	return JalaliAnalytics(filters).run()
