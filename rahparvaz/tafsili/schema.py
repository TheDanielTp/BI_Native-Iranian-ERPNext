"""Custom fields of the layered Tafsili model: the layer tables on Account and the posting columns."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from rahparvaz.tafsili import settings


def after_migrate():
	create_account_layer_fields()
	settings.ensure_layer_columns()
	from rahparvaz.tafsili.type_templates import ensure_shipped_types

	ensure_shipped_types()
	from rahparvaz.accounting_import.setup import create_import_custom_fields

	create_import_custom_fields()
	from rahparvaz.cheque.setup import ensure_cheque_fields

	ensure_cheque_fields()


def create_account_layer_fields():
	"""The layer setup lives in three flat tables, edited together by one dialog."""
	tables = [
		("tafsili_layers", "Tafsili Layers", "Account Tafsili Layer"),
		("tafsili_targets", "Tafsili Layer Targets", "Account Tafsili Target"),
		("tafsili_leaves", "Tafsili Layer Leaves", "Account Tafsili Leaf"),
	]
	fields = []
	previous = "tafsili_rules_section"
	for fieldname, label, options in tables:
		fields.append(
			{
				"fieldname": fieldname,
				"label": label,
				"fieldtype": "Table",
				"options": options,
				"insert_after": previous,
				"hidden": 1,
				"no_copy": 0,
			}
		)
		previous = fieldname
	create_custom_fields({"Account": fields}, update=True)
