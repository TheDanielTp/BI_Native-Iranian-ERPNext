"""Jalali forecast periods with ERPNext's demand and smoothing calculations."""

import frappe
from frappe.utils import cint, flt, getdate

from erpnext.manufacturing.report.exponential_smoothing_forecasting.exponential_smoothing_forecasting import (
	ForecastingReport,
)

from rahparvaz.localization.calendar import from_jalali, get_jalali_period_list, to_jalali


def _historical_start(value, years):
	"""Subtract Jalali years while clamping ۳۰ اسفند in non-leap years."""
	date = to_jalali(value)
	for day in (date.day, 29):
		try:
			return from_jalali(date.year - years, date.month, day)
		except ValueError:
			continue
	raise ValueError("Invalid Jalali forecast start date")


class JalaliForecastingReport(ForecastingReport):
	def prepare_periodical_data(self):
		self.period_wise_data = {}
		start = _historical_start(self.filters.from_date, cint(self.filters.no_of_years))
		self.period_list = get_jalali_period_list(
			None,
			None,
			start,
			self.filters.to_date,
			"Date Range",
			self.filters.periodicity,
			ignore_fiscal_year=True,
		)
		for entry in self.get_data_for_forecast() or []:
			key = (entry.item_code, entry.warehouse)
			if key not in self.period_wise_data:
				self.period_wise_data[key] = entry
			period_data = self.period_wise_data[key]
			posting_date = getdate(entry.posting_date)
			for period in self.period_list:
				if period.from_date <= posting_date <= period.to_date:
					period_data[period.key] = period_data.get(period.key, 0.0) + flt(
						entry.get(self.based_on_field)
					)
		for value in self.period_wise_data.values():
			amounts = [value.get(period.key, 0) for period in self.period_list]
			nonzero_count = sum(bool(amount) for amount in amounts)
			if nonzero_count:
				value["avg"] = flt(sum(amounts)) / nonzero_count


def execute(filters=None):
	return JalaliForecastingReport(frappe._dict(filters or {})).execute_report()
