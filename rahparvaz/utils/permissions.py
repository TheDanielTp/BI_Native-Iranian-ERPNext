"""User permissions for the app's own SQL queries.

Frappe applies a user's permissions (User Permissions on company, cost center, project,
party...) through frappe.get_list and ERPNext's reports through build_match_conditions. A raw
query has to add the same condition itself, or a restricted user sees everyone's figures.
"""

from frappe.desk.reportview import build_match_conditions


def match_condition(doctype, alias=""):
	"""The user's permission condition on ``doctype`` for a raw query, or "" when none applies.

	Frappe writes the condition against ``tab<doctype>``; with a table alias in the query, pass
	it as ``alias`` ("gle") and the condition is written against that instead.
	"""
	condition = build_match_conditions(doctype)
	if condition and alias:
		condition = condition.replace(f"`tab{doctype}`.", f"{alias}.")
	return condition or ""


def and_match_condition(doctype, alias=""):
	"""The same condition as an ``and (...)`` clause to append to a WHERE, or ""."""
	condition = match_condition(doctype, alias)
	return f" and ({condition})" if condition else ""
