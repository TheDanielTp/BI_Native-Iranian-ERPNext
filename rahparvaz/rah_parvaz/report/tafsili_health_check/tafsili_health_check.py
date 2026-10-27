"""Tafsili Health Check: advisory findings about the Tafsili data of a company (see tafsili/health.py)."""

import frappe
from frappe import _

from rahparvaz.tafsili import health

SEVERITY_ORDER = {health.ERROR: 0, health.WARNING: 1, health.INFO: 2}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	rows = health.run(filters.company, filters, only=filters.get("check") or None)
	rows.sort(key=lambda row: (SEVERITY_ORDER.get(row["severity"], 3), row["check"]))
	for row in rows:
		row["check_label"] = _(health.LABELS.get(row["check"], row["check"]))
		row["severity_label"] = _(row["severity"])
	return get_columns(), rows


def get_columns():
	return [
		{"fieldname": "severity_label", "label": _("Severity"), "fieldtype": "Data", "width": 90},
		{"fieldname": "check_label", "label": _("Check"), "fieldtype": "Data", "width": 190},
		{
			"fieldname": "account",
			"label": _("Account"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 200,
		},
		{
			"fieldname": "object",
			"label": _("Object"),
			"fieldtype": "Dynamic Link",
			"options": "object_type",
			"width": 180,
		},
		{"fieldname": "detail", "label": _("Finding"), "fieldtype": "Data", "width": 520},
		{"fieldname": "count", "label": _("Postings"), "fieldtype": "Int", "width": 90},
		{"fieldname": "amount", "label": _("Amount"), "fieldtype": "Float", "width": 130},
		{"fieldname": "object_type", "label": _("Object Type"), "fieldtype": "Data", "hidden": 1},
	]
