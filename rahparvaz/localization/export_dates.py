"""Jalali-only presentation helpers for downloaded report and list data.

These functions never change document values or report API responses. Excel
date cells are deliberately text: Excel date serials have Gregorian meaning.
"""

import re

from frappe.utils import get_datetime

from rahparvaz.localization.calendar import PERSIAN_DIGITS, format_jalali


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?$")


def date_for_display(value):
	return format_jalali(value).translate(PERSIAN_DIGITS) if value else value


def datetime_for_display(value):
	if not value:
		return value
	value = get_datetime(value)
	return f"{date_for_display(value.date())} {value:%H:%M:%S}".translate(PERSIAN_DIGITS)


def localize_typed_rows(columns, rows):
	"""Change only Date/Datetime columns in an export-only copy of rows."""
	for index, column in enumerate(columns):
		fieldtype = column.get("fieldtype")
		if fieldtype not in ("Date", "Datetime"):
			continue
		convert = date_for_display if fieldtype == "Date" else datetime_for_display
		fieldname = column.get("fieldname")
		for row in rows:
			if isinstance(row, dict):
				key = fieldname if fieldname in row else column.get("label")
				if key in row and row[key]:
					row[key] = convert(row[key])
			elif index < len(row) and row[index]:
				row[index] = convert(row[index])


def localize_filter_value(value):
	"""Convert exact ISO dates in visible filter summaries, not identifiers."""
	if isinstance(value, list):
		return [localize_filter_value(item) for item in value]
	if isinstance(value, tuple):
		return tuple(localize_filter_value(item) for item in value)
	if isinstance(value, str) and _ISO_DATE.fullmatch(value):
		return date_for_display(value)
	if isinstance(value, str) and _ISO_DATETIME.fullmatch(value):
		return datetime_for_display(value)
	return value
