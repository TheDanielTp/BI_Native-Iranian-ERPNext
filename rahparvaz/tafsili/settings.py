"""How many Tafsili layers a posting can carry, and the columns that hold them.

A layer is a column: ``tafsili_1 .. tafsili_N`` (links to Tafsili Leaf) on GL Entry and on
every voucher posting row. ``N`` is ``Tafsili Settings.max_layers``; raising it adds columns.
"""

import frappe
from frappe.utils import cint

DEFAULT_MAX_LAYERS = 4
HARD_MAX_LAYERS = 8
# Doctypes whose columns come from a custom field, and the ones that define them in their own
# JSON for the first DEFAULT_MAX_LAYERS layers (a higher limit adds custom fields to those too).
CUSTOM_COLUMN_DOCTYPES = (
	"GL Entry",
	"Journal Entry Account",
	"Sales Invoice Item",
	"Sales Taxes and Charges",
	"Payment Entry Deduction",
	"Advance Taxes and Charges",
	"Purchase Invoice Item",
	"Purchase Taxes and Charges",
)
# Posting rows that carry an automatic marker (every voucher row except the ledger itself).
ROW_DOCTYPES = (
	"Journal Entry Account",
	"Sales Invoice Item",
	"Sales Taxes and Charges",
	"Payment Entry Deduction",
	"Advance Taxes and Charges",
	"Purchase Invoice Item",
	"Purchase Taxes and Charges",
)
# Header-level posting rows (an invoice's receivable, a payment's two sides) take their layers from fields of the
# header: (column prefix, the header's account field, caption).
HEADER_COLUMN_DOCTYPES = {
	"Sales Invoice": (("receivable_", "debit_to", "Receivable"),),
	"Purchase Invoice": (("payable_", "credit_to", "Payable"),),
	"Payment Entry": (("paid_from_", "paid_from", "Paid From"), ("paid_to_", "paid_to", "Paid To")),
}
OWN_COLUMN_DOCTYPES = ("Journal Entry Memorandum Account", "Memorandum Ledger Entry")


def max_layers():
	return min(
		cint(frappe.db.get_single_value("Tafsili Settings", "max_layers")) or DEFAULT_MAX_LAYERS,
		HARD_MAX_LAYERS,
	)


def layer_fieldnames(count=None):
	return [f"tafsili_{layer}" for layer in range(1, (count or max_layers()) + 1)]


def used_layers():
	"""The highest layer number any account defines."""
	row = frappe.db.sql("select coalesce(max(layer_number), 0) from `tabAccount Tafsili Layer`")
	return cint(row[0][0]) if row else 0


def ensure_layer_columns():
	"""Create every missing ``tafsili_<n>`` column up to the configured limit (the job Tafsili Settings starts). Idempotent."""
	from rahparvaz.setup import custom_fields

	custom_fields.create(custom_fields.tafsili_columns())
