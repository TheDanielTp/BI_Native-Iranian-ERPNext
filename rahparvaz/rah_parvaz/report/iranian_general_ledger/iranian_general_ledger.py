import frappe
from frappe import _

from erpnext.accounts.report.general_ledger.general_ledger import execute as execute_erpnext_general_ledger

from rahparvaz.tafsili.reporting import add_layer_values, get_layer_columns, get_max_layers


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)
	frappe.get_doc("Company", filters.company).check_permission("read")
	if filters.get("categorize_by") == "Categorize by Voucher (Consolidated)":
		frappe.throw(_("Consolidated voucher rows cannot show individual Tafsili layers."))

	# Let ERPNext calculate opening/closing, currencies and voucher totals.
	# Include dimensions internally to obtain each GL row's allocation reference.
	filters.include_dimensions = 1
	columns, rows = execute_erpnext_general_ledger(filters)
	max_layers = get_max_layers(filters.company)
	columns = [column for column in columns if column.get("fieldname") != "tafsili_allocation"]
	insert_at = next((i + 1 for i, column in enumerate(columns) if column.get("fieldname") == "account"), 0)
	columns[insert_at:insert_at] = get_layer_columns(max_layers)
	return columns, add_layer_values(rows, max_layers)
