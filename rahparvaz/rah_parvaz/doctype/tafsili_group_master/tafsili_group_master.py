import frappe
from frappe.model.document import Document


class TafsiliGroupMaster(Document):
	pass


def on_doctype_update():
	# One default group per company and master type (the key is NULL when the row is not a default).
	frappe.db.add_unique(
		"Tafsili Group Master", ["default_key"], constraint_name="unique_tafsili_default_group"
	)
