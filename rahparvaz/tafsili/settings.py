"""How many Tafsili layers a posting can carry, and the columns that hold them.

A layer is a column: ``tafsili_1 .. tafsili_N`` (links to Tafsili Leaf) on GL Entry and on
every voucher posting row. ``N`` is ``Tafsili Settings.max_layers``; raising it adds columns.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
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
	"""Create every missing ``tafsili_<n>`` column up to the configured limit. Idempotent."""
	count = max_layers()
	fields = {}
	for doctype in CUSTOM_COLUMN_DOCTYPES:
		fields[doctype] = [_column(doctype, layer) for layer in range(1, count + 1)]
	if count > DEFAULT_MAX_LAYERS:
		for doctype in OWN_COLUMN_DOCTYPES:
			fields[doctype] = [_column(doctype, layer) for layer in range(DEFAULT_MAX_LAYERS + 1, count + 1)]
	for doctype, headers in HEADER_COLUMN_DOCTYPES.items():
		fields[doctype] = []
		for prefix, after, caption in headers:
			fields[doctype] += [
				{
					"fieldname": f"{prefix}tafsili_{layer}",
					"label": f"{caption} Tafsili {layer}",
					"fieldtype": "Link",
					"options": "Tafsili Leaf",
					"insert_after": after if layer == 1 else f"{prefix}tafsili_{layer - 1}",
					"no_copy": 1,
				}
				for layer in range(1, count + 1)
			]
	# The automatic marker: bit n is set when completion filled layer n (copies recompute those cells).
	for doctype in ROW_DOCTYPES:
		fields[doctype].append(_marker(doctype, "tafsili_auto", f"tafsili_{count}", copy=True))
	for doctype, headers in HEADER_COLUMN_DOCTYPES.items():
		for prefix, _after, _caption in headers:
			fields[doctype].append(
				_marker(doctype, f"{prefix}tafsili_auto", f"{prefix}tafsili_{count}", copy=False)
			)
	create_custom_fields(fields, update=True)
	for doctype in fields:
		frappe.clear_cache(doctype=doctype)


def _column(doctype, layer):
	field = {
		"fieldname": f"tafsili_{layer}",
		"label": f"Tafsili {layer}",
		"fieldtype": "Link",
		"options": "Tafsili Leaf",
		"search_index": 1,
	}
	if layer == 1:
		field["insert_after"] = {
			"Journal Entry Account": "account",
			"Sales Invoice Item": "income_account",
			"Sales Taxes and Charges": "account_head",
			"Payment Entry Deduction": "account",
			"Advance Taxes and Charges": "account_head",
			"Purchase Invoice Item": "expense_account",
			"Purchase Taxes and Charges": "account_head",
		}.get(doctype)
	else:
		field["insert_after"] = f"tafsili_{layer - 1}"
	if doctype == "GL Entry":
		field.update(read_only=1, no_copy=1, in_standard_filter=1)
		field["insert_after"] = field["insert_after"] or "project"
	elif doctype in ROW_DOCTYPES:
		field["in_list_view"] = 1
		field["columns"] = 2
	field = {key: value for key, value in field.items() if value is not None}
	return field


def _marker(doctype, fieldname, after, *, copy):
	return {
		"fieldname": fieldname,
		"label": "Tafsili Filled Automatically",
		"fieldtype": "Int",
		"hidden": 1,
		"read_only": 1,
		"no_copy": 0 if copy else 1,
		"insert_after": after,
	}
