"""
Jalali (Shamsi) calendar utilities for the Rah Parvaz app.

Convention:
- All dates are stored in the database as Gregorian (Frappe's native behavior).
- These utilities convert Gregorian <-> Jalali for display, input, and for
  Jalali-aligned reporting (e.g. monthly reports bucketed by Jalali month,
  not Gregorian month).
"""

import jdatetime
from frappe.utils import getdate


def to_jalali(gregorian_date):
	"""Convert a Gregorian date (date/datetime/str) to a jdatetime.date."""
	gregorian_date = getdate(gregorian_date)
	return jdatetime.date.fromgregorian(date=gregorian_date)


def to_jalali_str(gregorian_date, date_format="%Y/%m/%d"):
	"""Convert a Gregorian date to a formatted Jalali string, e.g. '1405/06/02'."""
	return to_jalali(gregorian_date).strftime(date_format)


def from_jalali_str(jalali_date_str, date_format="%Y/%m/%d"):
	"""Convert a Jalali date string (e.g. '1405/06/02') to a Gregorian date object."""
	j_date = jdatetime.datetime.strptime(jalali_date_str, date_format).date()
	return j_date.togregorian()


def jalali_days_in_month(jalali_year, jalali_month):
	"""Return the number of days in the given Jalali month, handling leap-year Esfand."""
	if jalali_month == 12 and jdatetime.date(jalali_year, 1, 1).isleap():
		return 30
	return jdatetime.j_days_in_month[jalali_month - 1]


def jalali_month_bounds(jalali_year, jalali_month):
	"""
	Return (start_date, end_date) as Gregorian date objects for the given
	Jalali year/month. Correctly handles 29/30/31-day months and leap-year
	Esfand (month 12), since these don't follow a fixed pattern.
	"""
	start = jdatetime.date(jalali_year, jalali_month, 1)
	end = jdatetime.date(jalali_year, jalali_month, jalali_days_in_month(jalali_year, jalali_month))
	return start.togregorian(), end.togregorian()


def get_jalali_year_month(gregorian_date):
	"""Return (jalali_year, jalali_month) that the given Gregorian date falls in."""
	j_date = to_jalali(gregorian_date)
	return j_date.year, j_date.month


def jalali_month_label(jalali_year, jalali_month):
	"""Return a Persian display label, e.g. 'شهریور 1405'."""
	j_date = jdatetime.date(jalali_year, jalali_month, 1, locale=jdatetime.FA_LOCALE)
	return j_date.strftime("%B %Y")
