"""Every property the app changes on other apps' doctypes. The money column widths are in ``accounting_schema``.

- Journal Entry ``voucher_type``: the two closing types (``accounting.document_kinds``);
- Journal Entry ``accounts`` not mandatory: an entry may be the memorandum section alone (its controller keeps the real
  rule, at least one of the two tables has rows);
- Journal Entry Account ``user_remark``: the row's description is a column of the voucher (``voucher_entry``);
- User ``desk_theme``: the app's desk themes (``localization.desk_theme``);
- Account title: the account name without the company abbreviation, shown in links (the name keeps the abbreviation, which
  keeps accounts of different companies apart).
"""

import json

import frappe

from rahparvaz.setup import MODULE


def ensure():
	"""Apply every property; returns the doctypes that changed."""
	changed = set()
	if ensure_voucher_types():
		changed.add("Journal Entry")
	for doctype, fieldname, prop, value, property_type in (
		("Journal Entry", "accounts", "reqd", 0, "Check"),
		("Journal Entry Account", "user_remark", "in_list_view", 1, "Check"),
		("Journal Entry Account", "user_remark", "columns", 3, "Int"),
		("Journal Entry Account", "user_remark", "label", "Remark", "Data"),
		("User", "desk_theme", "options", "\n".join(desk_theme_options()), "Text"),
		("Account", None, "title_field", "account_name", "Data"),
		("Account", None, "show_title_field_in_link", 1, "Check"),
	):
		if set_property(doctype, fieldname, prop, value, property_type):
			changed.add(doctype)
	for doctype in changed:
		frappe.clear_cache(doctype=doctype)
	return sorted(changed)


def set_property(doctype, fieldname, prop, value, property_type):
	"""Make one Property Setter the app's, with this value (``fieldname`` None: a property of the doctype itself).

	Returns whether anything changed. The doctype is not validated or synced here: a caller that changes the database
	definition of a column runs Frappe's schema sync for it.
	"""
	value = str(value)
	name = frappe.db.get_value(
		"Property Setter",
		{"doc_type": doctype, "field_name": fieldname or ("is", "not set"), "property": prop},
	)
	if name:
		setter = frappe.get_doc("Property Setter", name)
		if setter.value == value and setter.module == MODULE:
			return False
		setter.update({"value": value, "module": MODULE})
		setter.save(ignore_permissions=True)
		return True
	frappe.get_doc(
		{
			"doctype": "Property Setter",
			"doctype_or_field": "DocField" if fieldname else "DocType",
			"doc_type": doctype,
			"field_name": fieldname,
			"property": prop,
			"value": value,
			"property_type": property_type,
			"is_system_generated": 1,
			"module": MODULE,
		}
	).insert(ignore_permissions=True)
	return True


def ensure_voucher_types():
	"""Offer the two closing types on Journal Entry; returns whether the list changed."""
	changed = set_property(
		"Journal Entry", "voucher_type", "options", "\n".join(voucher_type_options()), "Text"
	)
	if changed:
		frappe.clear_cache(doctype="Journal Entry")
	return changed


def voucher_type_options():
	"""ERPNext's own list, then what the site added, then the closing types.

	Built from ERPNext's definition each time, so a type that a later ERPNext version adds is not lost.
	"""
	from rahparvaz.accounting.document_kinds import ACCOUNT_CLOSING_ENTRY, CLOSING_ENTRY

	path = frappe.get_app_path("erpnext", "accounts", "doctype", "journal_entry", "journal_entry.json")
	with open(path, encoding="utf-8") as handle:
		field = next(f for f in json.load(handle)["fields"] if f["fieldname"] == "voucher_type")
	base = field["options"].split("\n")
	current = (frappe.get_meta("Journal Entry").get_field("voucher_type").options or "").split("\n")
	options = [*base, *(o for o in current if o and o not in base)]
	return options + [t for t in (CLOSING_ENTRY, ACCOUNT_CLOSING_ENTRY) if t not in options]


def desk_theme_options():
	"""Frappe's own list of desk themes, kept intact, then every mode of the app's theme families."""
	from rahparvaz.localization.desk_theme import CUSTOM_THEMES

	current = (frappe.get_meta("User").get_field("desk_theme").options or "").split("\n")
	return [*current, *(theme for theme in CUSTOM_THEMES if theme not in current)]
