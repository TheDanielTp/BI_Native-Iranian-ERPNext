import frappe
from frappe import _
from frappe.utils import cint


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	max_layers = get_max_layers(filters.company)
	columns = get_columns(max_layers)
	entries = get_entries(filters)
	if not entries:
		return columns, []

	allocations = list({row.tafsili_allocation for row in entries if row.tafsili_allocation})
	details = frappe.get_all(
		"Tafsili Allocation Detail",
		filters={"parent": ("in", allocations)},
		fields=["parent", "layer_number", "tafsili_leaf"],
		order_by="parent asc, layer_number asc",
	)
	detail_map = {}
	for detail in details:
		detail_map.setdefault(detail.parent, {})[cint(detail.layer_number)] = detail.tafsili_leaf

	data = []
	for entry in entries:
		row = dict(entry)
		for layer_number, leaf in detail_map.get(entry.tafsili_allocation, {}).items():
			row[f"tafsili_{layer_number}"] = leaf
		data.append(row)
	return columns, data


def validate_filters(filters):
	for fieldname in ("company", "from_date", "to_date"):
		if not filters.get(fieldname):
			frappe.throw(_("{0} is required.").format(_(fieldname.replace("_", " ").title())))
	frappe.get_doc("Company", filters.company).check_permission("read")
	if filters.from_date > filters.to_date:
		frappe.throw(_("From Date cannot be after To Date."))


def get_max_layers(company):
	value = frappe.db.sql(
		"""
		select coalesce(max(rule.layer_number), 0)
		from `tabTafsili Layer Rule` rule
		inner join `tabAccount` account on account.name = rule.parent
		where rule.parenttype = 'Account'
		  and rule.parentfield = 'tafsili_layer_rules'
		  and account.company = %s
		""",
		company,
	)[0][0]
	return cint(value)


def get_columns(max_layers):
	columns = [
		{"fieldname": "posting_date", "label": _("Posting Date"), "fieldtype": "Date", "width": 110},
		{
			"fieldname": "account",
			"label": _("Account"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 220,
		},
	]
	for layer in range(1, max_layers + 1):
		columns.append(
			{
				"fieldname": f"tafsili_{layer}",
				"label": _("Tafsili {0}").format(layer),
				"fieldtype": "Link",
				"options": "Tafsili Leaf",
				"width": 180,
			}
		)
	columns.extend(
		[
			{"fieldname": "debit", "label": _("Debit"), "fieldtype": "Currency", "width": 130},
			{"fieldname": "credit", "label": _("Credit"), "fieldtype": "Currency", "width": 130},
			{"fieldname": "voucher_type", "label": _("Voucher Type"), "fieldtype": "Data", "width": 140},
			{
				"fieldname": "voucher_no",
				"label": _("Voucher No"),
				"fieldtype": "Dynamic Link",
				"options": "voucher_type",
				"width": 180,
			},
			{"fieldname": "remarks", "label": _("Remarks"), "fieldtype": "Data", "width": 260},
		]
	)
	return columns


def get_entries(filters):
	conditions = [
		"gle.company = %(company)s",
		"gle.posting_date between %(from_date)s and %(to_date)s",
		"gle.is_cancelled = 0",
		"coalesce(gle.tafsili_allocation, '') != ''",
	]
	if filters.get("account"):
		conditions.append("gle.account = %(account)s")
	if filters.get("tafsili_group"):
		conditions.append(
			"exists (select 1 from `tabTafsili Allocation Detail` d where d.parent = gle.tafsili_allocation and d.tafsili_group = %(tafsili_group)s)"
		)
	if filters.get("tafsili_leaf"):
		conditions.append(
			"exists (select 1 from `tabTafsili Allocation Detail` d where d.parent = gle.tafsili_allocation and d.tafsili_leaf = %(tafsili_leaf)s)"
		)

	return frappe.db.sql(
		f"""
		select gle.posting_date, gle.account, gle.debit, gle.credit,
		       gle.voucher_type, gle.voucher_no, gle.remarks, gle.tafsili_allocation
		from `tabGL Entry` gle
		where {" and ".join(conditions)}
		order by gle.posting_date, gle.creation, gle.name
		""",  # nosec B608 - conditions are fixed clauses, values remain parameterized
		filters,
		as_dict=True,
	)
