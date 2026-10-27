import frappe
from frappe.model.document import Document


class TafsiliLeafReference(Document):
	pass


def on_doctype_update():
	# One master has at most one leaf per group (many masters may share a leaf).
	frappe.db.add_unique(
		"Tafsili Leaf Reference",
		["tafsili_group", "reference_doctype", "reference_name"],
		constraint_name="unique_tafsili_reference",
	)
	# The derivation lookup: which leaf stands for this master.
	frappe.db.add_index(
		"Tafsili Leaf Reference",
		["reference_doctype", "reference_name"],
		index_name="tafsili_reference_master_index",
	)
