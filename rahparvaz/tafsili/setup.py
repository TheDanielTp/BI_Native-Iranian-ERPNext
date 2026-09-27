import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

DIMENSION_LABEL = "Tafsili Allocation"
DIMENSION_FIELDNAME = "tafsili_allocation"


def after_migrate():
	create_tafsili_custom_fields()
	ensure_accounting_dimension()
	configure_dimension_fields()
	from rahparvaz.accounting_import.setup import create_import_custom_fields

	create_import_custom_fields()


def create_tafsili_custom_fields():
	create_custom_fields(
		{
			"Account": [
				{
					"fieldname": "tafsili_rules_section",
					"label": "Tafsili Setup",
					"fieldtype": "Section Break",
					"insert_after": "include_in_gross",
					"depends_on": "eval:!doc.is_group",
				},
				{
					"fieldname": "tafsili_layer_rules",
					"label": "Tafsili Layer Rules",
					"fieldtype": "Table",
					"options": "Tafsili Layer Rule",
					"insert_after": "tafsili_rules_section",
					"depends_on": "eval:!doc.is_group",
				},
			],
			"Journal Entry Account": [
				{
					"fieldname": "tafsili_section",
					"label": "Tafsili",
					"fieldtype": "Section Break",
					"insert_after": "project",
				},
				{
					"fieldname": "select_tafsili",
					"label": "Select Tafsili",
					"fieldtype": "Button",
					"insert_after": "tafsili_section",
				},
				{
					"fieldname": "tafsili_summary",
					"label": "Tafsili Summary",
					"fieldtype": "Data",
					"insert_after": "select_tafsili",
					"read_only": 1,
					"in_list_view": 1,
					"columns": 2,
				},
			],
		},
		update=True,
	)


def ensure_accounting_dimension():
	existing = frappe.db.get_value("Accounting Dimension", {"document_type": "Tafsili Allocation"}, "name")
	if existing:
		dimension = frappe.get_doc("Accounting Dimension", existing)
		if dimension.disabled:
			dimension.db_set("disabled", 0)
		return

	dimension = frappe.get_doc(
		{
			"doctype": "Accounting Dimension",
			"document_type": "Tafsili Allocation",
			"label": DIMENSION_LABEL,
			"fieldname": DIMENSION_FIELDNAME,
		}
	).insert(ignore_permissions=True)

	# The standard controller normally queues this work. Migration needs the
	# fields immediately, so create them synchronously and idempotently.
	from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import (
		make_dimension_in_accounting_doctypes,
	)

	make_dimension_in_accounting_doctypes(dimension)


def configure_dimension_fields():
	# The ERPNext dimension mechanism creates this field on every supported
	# accounting document. Keep it hidden until each document receives its own
	# account-aware Tafsili editor; Journal Entry is the first supported flow.
	for name in frappe.get_all("Custom Field", filters={"fieldname": DIMENSION_FIELDNAME}, pluck="name"):
		doc = frappe.get_doc("Custom Field", name)
		if doc.dt not in ("Journal Entry Account", "GL Entry") and not doc.hidden:
			doc.hidden = 1
			doc.save(ignore_permissions=True)

	properties = {
		"Journal Entry Account": {
			"read_only": 1,
			"hidden": 0,
			"in_list_view": 0,
			"insert_after": "tafsili_summary",
		},
		"GL Entry": {"hidden": 0, "in_standard_filter": 1},
	}
	for doctype, values in properties.items():
		name = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": DIMENSION_FIELDNAME})
		if not name:
			continue
		doc = frappe.get_doc("Custom Field", name)
		changed = False
		for key, value in values.items():
			if doc.get(key) != value:
				doc.set(key, value)
				changed = True
		if changed:
			doc.save(ignore_permissions=True)
		frappe.clear_cache(doctype=doctype)
