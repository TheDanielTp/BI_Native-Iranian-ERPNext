"""آمادگی سرفصل حساب‌ها: what a company's chart must provide, and each item's status (accounting/charts/readiness.py)."""

import frappe
from frappe import _

from rahparvaz.accounting.charts import readiness

ISSUES = (readiness.MISSING, readiness.WRONG)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	rows = readiness.requirements(filters.company)
	summary = [
		{
			"label": _(status),
			"value": sum(1 for row in rows if row["status"] == status),
			"indicator": indicator,
			"datatype": "Int",
		}
		for status, indicator in (
			(readiness.OK, "Green"),
			(readiness.MISSING, "Red"),
			(readiness.WRONG, "Orange"),
		)
	]
	if frappe.utils.cint(filters.get("only_issues")):
		rows = [row for row in rows if row["status"] in ISSUES]
	for row in rows:
		row["area_label"] = _(row["area"])
		row["requirement_label"] = _(row["requirement"])
		row["status_label"] = _(row["status"])
		row["needed_for_label"] = _(row["needed_for"]) if row["needed_for"] else None
	message = None if any(row["status"] in ISSUES for row in rows) else _("The chart is ready.")
	return columns(), rows, message, None, summary


def columns():
	return [
		{"fieldname": "area_label", "label": _("Area"), "fieldtype": "Data", "width": 180},
		{"fieldname": "requirement_label", "label": _("Requirement"), "fieldtype": "Data", "width": 260},
		{"fieldname": "status_label", "label": _("Status"), "fieldtype": "Data", "width": 110},
		{
			"fieldname": "account",
			"label": _("Account"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 260,
		},
		{"fieldname": "needed_for_label", "label": _("Needed For"), "fieldtype": "Data", "width": 140},
		{"fieldname": "note", "label": _("Note"), "fieldtype": "Data", "width": 320},
	]
