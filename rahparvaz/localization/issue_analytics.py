"""Jalali periods for ERPNext Issue Analytics, retaining its query and layout."""

from datetime import timedelta

import frappe
from frappe.utils import getdate

from erpnext.accounts.utils import get_fiscal_year
from erpnext.support.report.issue_analytics.issue_analytics import IssueAnalytics

from rahparvaz.localization.calendar import (
	PERSIAN_DIGITS,
	_bucket_start,
	_label,
	format_jalali,
	get_jalali_period_list,
)


class JalaliIssueAnalytics(IssueAnalytics):
	def get_period_date_ranges(self):
		start, end = getdate(self.filters.from_date), getdate(self.filters.to_date)
		if start > end:
			frappe.throw("To Date cannot be less than From Date")
		if self.filters.range in ("Monthly", "Quarterly"):
			periods = get_jalali_period_list(
				None,
				None,
				start,
				end,
				"Date Range",
				self.filters.range,
				ignore_fiscal_year=True,
			)
			self.periodic_daterange = [period.to_date for period in periods]
		elif self.filters.range == "Weekly":
			start -= timedelta(days=(start.weekday() - 5) % 7)
			self.periodic_daterange = []
			while start <= end:
				last = min(start + timedelta(days=6), end)
				self.periodic_daterange.append(last)
				start = last + timedelta(days=1)
		elif self.filters.range == "Yearly":
			self.periodic_daterange = []
			while start <= end:
				last = min(getdate(get_fiscal_year(start, company=self.filters.company)[2]), end)
				self.periodic_daterange.append(last)
				start = last + timedelta(days=1)
		else:
			frappe.throw("Unsupported report periodicity: {0}".format(self.filters.range))

	def get_period(self, date):
		frequency = self.filters.range
		if frequency in ("Monthly", "Quarterly"):
			width = 1 if frequency == "Monthly" else 3
			return _label(*_bucket_start(date, width), width)
		if frequency == "Weekly":
			day = getdate(date)
			start = day - timedelta(days=(day.weekday() - 5) % 7)
			return f"هفته {format_jalali(start)} تا {format_jalali(start + timedelta(days=6))}".translate(
				PERSIAN_DIGITS
			)
		return str(get_fiscal_year(date, company=self.filters.company)[0]).translate(PERSIAN_DIGITS)


def execute(filters=None):
	return JalaliIssueAnalytics(filters).run()
