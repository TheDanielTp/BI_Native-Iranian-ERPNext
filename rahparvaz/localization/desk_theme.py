"""The Rahparvaz desk themes: make their modes storable on User and selectable from the desk.

The look lives in public/css/desk_themes.css plus one <family>_theme.css per theme, and
the Switch Theme entries in public/js/desk_themes.js. This module names the themes and
stores the user's choice; ``rahparvaz.setup.property_setters`` offers them on User.desk_theme.
"""

import frappe

STOCK_THEMES = ("Light", "Dark", "Automatic")
THEME_FAMILIES = ("Firuzeh", "Lajevard", "Zarrin", "Golab")
CUSTOM_THEMES = tuple(f"{family} {mode}" for family in THEME_FAMILIES for mode in STOCK_THEMES)


@frappe.whitelist()
def switch_theme(theme: str):
	"""Replaces frappe.core.doctype.user.user.switch_theme, which accepts only the stock modes.

	The desk sends names such as "Lajevard-light"; store them as "Lajevard Light".
	"""
	theme = " ".join(theme.replace("-", " ").split()).title()
	if theme in (*STOCK_THEMES, *CUSTOM_THEMES):
		frappe.db.set_value("User", frappe.session.user, "desk_theme", theme)
