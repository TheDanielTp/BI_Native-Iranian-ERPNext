"""The Rahparvaz desk themes: make their modes storable on User and selectable from the desk.

The look lives in public/css/desk_themes.css plus one <family>_theme.css per theme, and
the Switch Theme entries in public/js/desk_themes.js. This module only lets
User.desk_theme hold the new values.
"""

import frappe

STOCK_THEMES = ("Light", "Dark", "Automatic")
THEME_FAMILIES = ("Firuzeh", "Lajevard", "Zarrin")
CUSTOM_THEMES = tuple(f"{family} {mode}" for family in THEME_FAMILIES for mode in STOCK_THEMES)


def ensure_theme_options():
	"""Offer every family's modes on User.desk_theme, keeping Frappe's own list intact."""
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	current = (frappe.get_meta("User").get_field("desk_theme").options or "").split("\n")
	options = [*current, *(t for t in CUSTOM_THEMES if t not in current)]
	if options == current:
		return False
	make_property_setter(
		"User",
		"desk_theme",
		"options",
		"\n".join(options),
		"Text",
		validate_fields_for_doctype=False,
	)
	frappe.clear_cache(doctype="User")
	return True


def after_migrate():
	ensure_theme_options()


@frappe.whitelist()
def switch_theme(theme: str):
	"""Replaces frappe.core.doctype.user.user.switch_theme, which accepts only the stock modes.

	The desk sends names such as "Lajevard-light"; store them as "Lajevard Light".
	"""
	theme = " ".join(theme.replace("-", " ").split()).title()
	if theme in (*STOCK_THEMES, *CUSTOM_THEMES):
		frappe.db.set_value("User", frappe.session.user, "desk_theme", theme)
