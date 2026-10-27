"""Tafsili v2 schema: types, group fields, leaf code numbers, reference groups, the stale columns.

Idempotent. Runs after the doctypes are synced, so the new columns and the unique keys exist.
"""

import frappe

from rahparvaz.tafsili.schema import after_migrate as ensure_schema
from rahparvaz.tafsili.type_templates import ensure_shipped_types, general_type


def execute():
	ensure_schema()  # custom fields: the automatic markers
	ensure_shipped_types()
	convert_group_master_types()
	frappe.db.sql(
		"update `tabTafsili Group` set tafsili_type = %s where tafsili_type is null or tafsili_type = ''",
		general_type(),
	)
	frappe.db.sql(
		"update `tabTafsili Group` set code_mode = 'Auto number' where code_mode is null or code_mode = ''"
	)
	frappe.db.sql("update `tabTafsili Group` set code_start = 1 where code_start is null or code_start < 1")
	frappe.db.sql("update `tabTafsili Group` set code_width = 0 where code_width is null")
	frappe.db.sql(
		"update `tabTafsili Leaf` set code_number = cast(leaf_code as unsigned) where code_number is null"
	)
	frappe.db.sql(
		"""update `tabTafsili Leaf Reference` ref inner join `tabTafsili Leaf` leaf on leaf.name = ref.parent
		set ref.tafsili_group = leaf.tafsili_group where ref.tafsili_group is null or ref.tafsili_group = ''"""
	)
	for doctype, column in (
		("Tafsili Leaf", "full_code"),
		("Tafsili Leaf", "group_code"),
		("Tafsili Group", "master_doctype"),
	):
		if frappe.db.has_column(doctype, column):
			frappe.db.sql_ddl(f"alter table `tab{doctype}` drop column `{column}`")


def convert_group_master_types():
	"""A group that named one master type in the old field gets that type as its connectable master."""
	if not frappe.db.has_column("Tafsili Group", "master_doctype"):
		return
	for name, doctype in frappe.db.sql(
		"select name, master_doctype from `tabTafsili Group` where master_doctype is not null and master_doctype != ''"
	):
		if frappe.db.exists("Tafsili Group Master", {"parent": name, "master_doctype": doctype}):
			continue
		group = frappe.get_doc("Tafsili Group", name)
		group.flags.keep_masters = True
		group.append(
			"masters", {"master_doctype": doctype, "voucher_behavior": "Fill and check", "title_follows": 1}
		)
		group.save(ignore_permissions=True)
