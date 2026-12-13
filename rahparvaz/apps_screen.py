"""Who sees the app's icon on the desk's apps screen."""

import frappe

ROLES = {"Accounts User", "Accounts Manager", "Auditor", "System Manager"}


def has_app_permission():
	return frappe.session.user == "Administrator" or bool(ROLES & set(frappe.get_roles()))
