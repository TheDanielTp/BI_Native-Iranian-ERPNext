"""Jalali calendar and company fiscal-period boundaries for reports."""

from datetime import timedelta

import frappe
import jdatetime
from frappe import _
from frappe.utils import getdate

from erpnext.accounts.report.financial_statements import get_fiscal_year_data
from erpnext.accounts.utils import get_fiscal_year


MONTH_NAMES = (
	"فروردین",
	"اردیبهشت",
	"خرداد",
	"تیر",
	"مرداد",
	"شهریور",
	"مهر",
	"آبان",
	"آذر",
	"دی",
	"بهمن",
	"اسفند",
)
PERIOD_MONTHS = {"Monthly": 1, "Quarterly": 3, "Half-Yearly": 6, "Yearly": 12}
PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def to_jalali(value):
	return jdatetime.date.fromgregorian(date=getdate(value))


def from_jalali(year, month, day):
	return jdatetime.date(int(year), int(month), int(day)).togregorian()


def format_jalali(value):
	date = to_jalali(value)
	return f"{date.year:04d}/{date.month:02d}/{date.day:02d}"


def _bucket_start(value, width):
	date = to_jalali(value)
	month = ((date.month - 1) // width) * width + 1
	return date.year, month


def _next_bucket(year, month, width):
	index = year * 12 + month - 1 + width
	return divmod(index, 12)[0], divmod(index, 12)[1] + 1


def _label(year, month, width):
	if width == 1:
		return f"{MONTH_NAMES[month - 1]} {year}".translate(PERSIAN_DIGITS)
	if width == 3:
		return f"سه‌ماهه تقویمی {(month - 1) // 3 + 1} سال {year}".translate(PERSIAN_DIGITS)
	if width == 6:
		return f"شش‌ماهه تقویمی {(month - 1) // 6 + 1} سال {year}".translate(PERSIAN_DIGITS)
	return f"سال تقویمی {year}".translate(PERSIAN_DIGITS)


def _add_jalali_months(value, months):
	"""Advance from the original fiscal anchor, clamping short months."""
	year, month = _next_bucket(value.year, value.month, months)
	next_year, next_month = _next_bucket(year, month, 1)
	last_jalali_day = to_jalali(from_jalali(next_year, next_month, 1) - timedelta(days=1)).day
	return from_jalali(year, month, min(value.day, last_jalali_day))


def _fiscal_bucket(cursor, width, company):
	name, fiscal_start, fiscal_end = get_fiscal_year(cursor, company=company)
	fiscal_start, fiscal_end = getdate(fiscal_start), getdate(fiscal_end)
	anchor = to_jalali(fiscal_start)
	index = 0
	last_index = 12 // width - 1
	while index < last_index and _add_jalali_months(anchor, (index + 1) * width) <= cursor:
		index += 1
	# A registered fiscal year can end a day before or after its nominal
	# 12-month Jalali anniversary. Its final period must use the registered end;
	# otherwise an extra column with the same fiscal-year label is created.
	if index == last_index:
		return name, index, fiscal_end
	boundary = _add_jalali_months(anchor, (index + 1) * width)
	return name, index, min(boundary - timedelta(days=1), fiscal_end)


def _fiscal_label(name, index, width):
	if width == 3:
		return f"سه‌ماهه {index + 1} سال مالی {name}".translate(PERSIAN_DIGITS)
	if width == 6:
		return f"شش‌ماهه {index + 1} سال مالی {name}".translate(PERSIAN_DIGITS)
	return f"سال مالی {name}".translate(PERSIAN_DIGITS)


def get_jalali_period_list(
	from_fiscal_year,
	to_fiscal_year,
	period_start_date,
	period_end_date,
	filter_based_on,
	periodicity,
	accumulated_values=False,
	company=None,
	reset_period_on_fy_change=True,
	ignore_fiscal_year=False,
):
	"""Return ERPNext-compatible Jalali periods.

	Months always follow the Jalali calendar. Fiscal Year filters anchor
	quarters, halves and years to each company's financial-year start; Date
	Range filters retain calendar seasons and halves. Period dates sent to
	ERPNext and the database remain Gregorian ``datetime.date`` objects.
	"""
	if periodicity not in PERIOD_MONTHS:
		frappe.throw(_("Unsupported report periodicity: {0}").format(periodicity))
	if filter_based_on == "Fiscal Year":
		fiscal_year = get_fiscal_year_data(from_fiscal_year, to_fiscal_year)
		if not fiscal_year.get("year_start_date") or not fiscal_year.get("year_end_date"):
			frappe.throw(_("Start Year and End Year are mandatory"))
		start = getdate(fiscal_year.get("year_start_date"))
		end = getdate(fiscal_year.get("year_end_date"))
	else:
		if not period_start_date or not period_end_date:
			frappe.throw(_("From Date and To Date are mandatory"))
		start, end = getdate(period_start_date), getdate(period_end_date)
	if not start or not end or start > end:
		frappe.throw(_("To Date cannot be less than From Date"))

	width = PERIOD_MONTHS[periodicity]
	fiscal_periods = filter_based_on == "Fiscal Year" and width > 1
	periods = []
	cursor = start
	while cursor <= end:
		if fiscal_periods:
			fiscal_name, fiscal_index, bucket_end = _fiscal_bucket(cursor, width, company)
			year, month = _bucket_start(cursor, 1)
			key = f"fy{year}_{month:02d}_{fiscal_index + 1}"
			label = _fiscal_label(fiscal_name, fiscal_index, width)
		else:
			year, month = _bucket_start(cursor, width)
			next_year, next_month = _next_bucket(year, month, width)
			bucket_end = from_jalali(next_year, next_month, 1) - timedelta(days=1)
			key = f"j{year}_{month:02d}"
			label = _label(year, month, width)
		period_end = min(bucket_end, end)
		period = frappe._dict(
			from_date=cursor,
			to_date=period_end,
			key=key,
			label=label,
			year_start_date=start,
			year_end_date=end,
		)
		if not ignore_fiscal_year:
			period.to_date_fiscal_year = get_fiscal_year(period_end, company=company)[0]
			period.from_date_fiscal_year_start_date = get_fiscal_year(cursor, company=company)[1]
		periods.append(period)
		cursor = period_end + timedelta(days=1)
	return periods
