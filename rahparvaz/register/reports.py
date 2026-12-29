"""The Voucher Register report: the numbered documents of a company with their daily number, status and reference."""

import frappe
from frappe import _
from frappe.utils import get_fullname

from rahparvaz.register.core import ENTRY

LIMIT = 20000


def register(filters):
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	conditions, values = ["e.company = %(company)s"], {"company": filters.company, "limit": LIMIT + 1}
	for key, column in (
		("fiscal_year", "e.fiscal_year"),
		("voucher_type", "e.voucher_type"),
		("status", "e.status"),
		("state", "e.state"),
		("reviewed_by", "e.reviewed_by"),
	):
		if filters.get(key):
			conditions.append(f"{column} = %({key})s")
			values[key] = filters[key]
	for key, column, operator in (
		("from_number", "e.register_number", ">="),
		("to_number", "e.register_number", "<="),
		("from_date", "e.posting_date", ">="),
		("to_date", "e.posting_date", "<="),
	):
		if filters.get(key):
			conditions.append(f"{column} {operator} %({key})s")
			values[key] = filters[key]
	rows = frappe.db.sql(
		f"""select e.fiscal_year, e.register_number, e.daily_number, e.posting_date, e.voucher_type, e.voucher_no, e.status, e.state,
		e.reviewed_by, e.reference_number, e.reference_voucher_type, e.reference_voucher_no,
		(select ifnull(sum(gl.debit), 0) from `tabGL Entry` gl where gl.voucher_type = e.voucher_type and gl.voucher_no = e.voucher_no
			and gl.is_cancelled = 0) as total
		from `tab{ENTRY}` e where {" and ".join(conditions)} order by e.fiscal_year, e.register_number limit %(limit)s""",  # nosec B608
		values,
		as_dict=True,
	)
	if len(rows) > LIMIT:
		rows = rows[:LIMIT]
		frappe.msgprint(
			_("Only the first {0} documents are shown: narrow the filters.").format(LIMIT), alert=True
		)
	reviewers = {user: get_fullname(user) for user in {row.reviewed_by for row in rows} if user}
	for row in rows:
		row["reviewed_by"] = reviewers.get(row["reviewed_by"])
		row["state_label"] = _(row["state"])
		row["status_label"] = _(row["status"])
		row["total"] = row["total"] if row["state"] == "Live" else 0
		row["indent"] = 0
	return columns(), rows


def columns():
	return [
		{
			"fieldname": "fiscal_year",
			"label": _("Fiscal Year"),
			"fieldtype": "Link",
			"options": "Fiscal Year",
			"width": 120,
		},
		{"fieldname": "register_number", "label": _("Document Number"), "fieldtype": "Int", "width": 90},
		{"fieldname": "daily_number", "label": _("Daily Number"), "fieldtype": "Int", "width": 80},
		{"fieldname": "posting_date", "label": _("Posting Date"), "fieldtype": "Date", "width": 100},
		{
			"fieldname": "voucher_type",
			"label": _("Voucher Type"),
			"fieldtype": "Link",
			"options": "DocType",
			"width": 140,
		},
		{
			"fieldname": "voucher_no",
			"label": _("Voucher"),
			"fieldtype": "Dynamic Link",
			"options": "voucher_type",
			"width": 190,
		},
		{"fieldname": "total", "label": _("Total"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "status_label", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{"fieldname": "state", "label": _("State"), "fieldtype": "Data", "width": 80},
		{"fieldname": "reviewed_by", "label": _("Reviewed By"), "fieldtype": "Data", "width": 130},
		{"fieldname": "reference_number", "label": _("Reference Number"), "fieldtype": "Int", "width": 90},
		{
			"fieldname": "reference_voucher_no",
			"label": _("Reference Voucher"),
			"fieldtype": "Dynamic Link",
			"options": "reference_voucher_type",
			"width": 170,
		},
		{
			"fieldname": "reference_voucher_type",
			"label": _("Reference Voucher Type"),
			"fieldtype": "Data",
			"hidden": 1,
		},
	]
