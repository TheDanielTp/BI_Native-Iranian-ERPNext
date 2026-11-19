"""Room for large Rial amounts in the ledger and in the vouchers that post to it.

Frappe stores a Currency field as DECIMAL(21, 9): twelve digits before the point, so nothing from 10^12 Rial up. Rial
amounts pass that: a year's income of a mid-sized company, one large invoice, the closing balance of an account. Every
Currency field of the doctypes below gets the length ``MONEY_LENGTH`` through a Property Setter, and Frappe's own schema
sync widens the column (the nine decimals stay). It happens once: a later migrate finds the setters in place and changes
nothing. The app's own DocTypes set the same length in their JSON.

A length that someone already set higher is kept.
"""

import frappe
from frappe.utils import cint

from rahparvaz.setup.property_setters import set_property

MONEY_LENGTH = 30

# The ledgers, and the documents whose amounts reach them with their rows, taxes, advances and references.
DOCTYPES = (
	"GL Entry",
	"Payment Ledger Entry",
	"Advance Payment Ledger Entry",
	"Account Closing Balance",
	"Period Closing Voucher",
	"Journal Entry",
	"Journal Entry Account",
	"Payment Entry",
	"Payment Entry Reference",
	"Payment Entry Deduction",
	"Advance Taxes and Charges",
	"Unreconcile Payment Entries",
	"Sales Invoice",
	"Sales Invoice Item",
	"Sales Taxes and Charges",
	"Sales Invoice Advance",
	"Sales Invoice Payment",
	"Sales Invoice Timesheet",
	"Purchase Invoice",
	"Purchase Invoice Item",
	"Purchase Taxes and Charges",
	"Purchase Invoice Advance",
	"Payment Schedule",
	"Exchange Rate Revaluation",
	"Exchange Rate Revaluation Account",
)


def money_fields(doctype):
	"""The doctype's own Currency fields (not custom fields)."""
	return [
		df.fieldname
		for df in frappe.get_meta(doctype).fields
		if df.fieldtype == "Currency" and not df.get("is_custom_field")
	]


def narrow_fields():
	"""(doctype, fieldname) of every money field whose length is below ``MONEY_LENGTH``."""
	lengths = {
		(row.doc_type, row.field_name): cint(row.value)
		for row in frappe.get_all(
			"Property Setter",
			filters={"doc_type": ("in", DOCTYPES), "property": "length"},
			fields=["doc_type", "field_name", "value"],
		)
	}
	return [
		(doctype, fieldname)
		for doctype in DOCTYPES
		if frappe.db.exists("DocType", doctype)
		for fieldname in money_fields(doctype)
		if lengths.get((doctype, fieldname), 0) < MONEY_LENGTH
	]


def ensure():
	"""Widen every narrow money field; returns the doctypes whose columns changed."""
	changed = set()
	for doctype, fieldname in narrow_fields():
		set_property(doctype, fieldname, "length", MONEY_LENGTH, "Int")
		changed.add(doctype)
	for doctype in sorted(changed):
		frappe.clear_cache(doctype=doctype)
		frappe.db.updatedb(doctype)
	return sorted(changed)
