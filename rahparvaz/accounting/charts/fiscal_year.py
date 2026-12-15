"""The setup wizard's first fiscal year for Iran (HK-A11, roadmap C3): the Jalali year, named by its Jalali years.

The wizard's dates come from ``public/js/setup_wizard.js``; ERPNext names the year by its Gregorian years ("2026-2027"), and this
names it the same way by its Jalali years ("1405", or "1405-1406" for a year that does not start on 1 Farvardin).
"""

import frappe

from rahparvaz.accounting import charts
from rahparvaz.localization.calendar import to_jalali


def jalali_name(start, end):
	first, last = to_jalali(start).year, to_jalali(end).year
	return str(first) if first == last else f"{first}-{last}"


def name_wizard_year(doc, method=None):
	"""Fiscal Year ``before_insert``: in the setup wizard, a company in Iran gets its year named by the Jalali calendar."""
	if not frappe.flags.in_setup_wizard or frappe.db.get_default("country") != charts.COUNTRY:
		return
	if doc.year_start_date and doc.year_end_date:
		doc.year = jalali_name(doc.year_start_date, doc.year_end_date)
