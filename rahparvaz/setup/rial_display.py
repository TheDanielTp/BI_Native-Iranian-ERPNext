"""Whole-Rial display for a new setup, without changing stored amount units.

Run once by hand (``bench --site <site> execute rahparvaz.setup.rial_display.configure``): it changes the IRR currency and the
system number format, which are the site's own settings, so no hook runs it.
"""

import frappe
from frappe.model.meta import get_precision_from_currency_format
from frappe.utils import fmt_money


def configure():
	currency = frappe.get_doc("Currency", "IRR")
	currency.number_format = "#,###"
	currency.fraction = "ریال"
	currency.fraction_units = 1
	# Persian writes the unit after the amount: «۱۲۰,۰۰۰ ریال».
	currency.symbol_on_right = 1
	currency.save(ignore_permissions=True)

	settings = frappe.get_single("System Settings")
	settings.number_format = "#,###"
	settings.use_number_format_from_currency = 1
	settings.currency_precision = ""
	settings.save(ignore_permissions=True)
	frappe.clear_cache()
	frappe.db.commit()
	return verify()


def verify():
	return {
		"currency_number_format": frappe.db.get_value("Currency", "IRR", "number_format"),
		"symbol_on_right": frappe.db.get_value("Currency", "IRR", "symbol_on_right"),
		"system_number_format": frappe.db.get_single_value("System Settings", "number_format"),
		"currency_precision": get_precision_from_currency_format("IRR"),
		"example": fmt_money(10400000, currency="IRR"),
	}
