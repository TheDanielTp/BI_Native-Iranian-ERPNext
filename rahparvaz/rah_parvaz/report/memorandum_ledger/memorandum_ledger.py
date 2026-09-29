from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import getdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	if not frappe.has_permission("Memorandum Voucher", "read"):
		frappe.throw(_("You do not have permission to read memorandum vouchers."), frappe.PermissionError)
	if not filters.get("from_date") or not filters.get("to_date"):
		frappe.throw(_("From Date and To Date are required."))
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date cannot be after To Date."))

	conditions = [
		"v.company = %(company)s",
		"v.posting_date between %(from_date)s and %(to_date)s",
		"v.docstatus = 1",
	]
	params = {"company": filters.company, "from_date": filters.from_date, "to_date": filters.to_date}
	if filters.get("memorandum_account"):
		account_company = frappe.db.get_value("Memorandum Account", filters.memorandum_account, "company")
		if account_company != filters.company:
			frappe.throw(_("Memorandum Account does not belong to the selected company."))
		conditions.append("l.memorandum_account = %(memorandum_account)s")
		params["memorandum_account"] = filters.memorandum_account
	if filters.get("source_voucher_number"):
		conditions.append("v.source_voucher_number = %(source_voucher_number)s")
		params["source_voucher_number"] = filters.source_voucher_number

	rows = frappe.db.sql(
		f"""select v.posting_date, v.name as voucher, v.source_voucher_number,
			v.source_journal_entry, a.account_code, a.account_name,
			l.tafsili_allocation, l.debit, l.credit, l.remark
		from `tabMemorandum Voucher Line` l
		inner join `tabMemorandum Voucher` v on v.name = l.parent
		inner join `tabMemorandum Account` a on a.name = l.memorandum_account
		where {' and '.join(conditions)}
		order by v.posting_date, v.name, l.idx""",
		params,
		as_dict=True,
	)
	max_layers = frappe.db.sql(
		"""select coalesce(max(r.layer_number), 0)
		from `tabTafsili Layer Rule` r
		inner join `tabMemorandum Account` a on a.name = r.parent
		where r.parenttype = 'Memorandum Account' and a.company = %s""",
		filters.company,
	)[0][0]
	columns = [
		{"fieldname": "posting_date", "label": _("Posting Date"), "fieldtype": "Date", "width": 115},
		{"fieldname": "voucher", "label": _("Memorandum Voucher"), "fieldtype": "Link", "options": "Memorandum Voucher", "width": 180},
		{"fieldname": "source_voucher_number", "label": _("Source Voucher Number"), "fieldtype": "Data", "width": 130},
		{"fieldname": "source_journal_entry", "label": _("Related Journal Entry"), "fieldtype": "Link", "options": "Journal Entry", "width": 180},
		{"fieldname": "account_code", "label": _("Account Code"), "fieldtype": "Data", "width": 110},
		{"fieldname": "account_name", "label": _("Account Title"), "fieldtype": "Data", "width": 240},
	]
	for layer in range(1, int(max_layers) + 1):
		columns.extend([
			{"fieldname": f"tafsili_code_{layer}", "label": _("Tafsili Code {0}").format(layer), "fieldtype": "Data", "width": 125},
			{"fieldname": f"tafsili_title_{layer}", "label": _("Tafsili Title {0}").format(layer), "fieldtype": "Data", "width": 200},
		])
	columns.extend([
		{"fieldname": "debit", "label": _("Debit"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "credit", "label": _("Credit"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "remark", "label": _("Remark"), "fieldtype": "Small Text", "width": 240},
	])
	allocations = list({row.tafsili_allocation for row in rows if row.tafsili_allocation})
	if allocations:
		layer_by_allocation = defaultdict(dict)
		for detail in frappe.get_all(
			"Tafsili Allocation Detail",
			filters={"parent": ["in", allocations], "parenttype": "Tafsili Allocation"},
			fields=["parent", "layer_number", "full_code", "leaf_title"],
		):
			layer_by_allocation[detail.parent][detail.layer_number] = detail
		for row in rows:
			for layer, detail in layer_by_allocation.get(row.tafsili_allocation, {}).items():
				row[f"tafsili_code_{layer}"] = detail.full_code
				row[f"tafsili_title_{layer}"] = detail.leaf_title
	return columns, rows
