import frappe
from frappe.utils import cint


def get_max_layers(company):
	"""Return the configured company maximum, including currently unused layers."""
	value = frappe.db.sql(
		"""
		select coalesce(max(rule.layer_number), 0)
		from `tabTafsili Layer Rule` rule
		inner join `tabAccount` account on account.name = rule.parent
		where rule.parenttype = 'Account'
		  and rule.parentfield = 'tafsili_layer_rules'
		  and account.company = %s
		  and account.is_group = 0
		""",
		company,
	)[0][0]
	return cint(value)


def add_layer_values(rows, max_layers):
	"""Add one readable value per selected layer to individual ledger rows."""
	allocations = list({row.get("tafsili_allocation") for row in rows if row.get("tafsili_allocation")})
	if not allocations:
		return rows

	values = {}
	for start in range(0, len(allocations), 500):
		details = frappe.get_all(
			"Tafsili Allocation Detail",
			filters={
				"parent": ("in", allocations[start : start + 500]),
				"parenttype": "Tafsili Allocation",
				"parentfield": "details",
			},
			fields=["parent", "layer_number", "full_code", "leaf_title", "tafsili_leaf"],
		)
		for detail in details:
			layer = cint(detail.layer_number)
			if not detail.tafsili_leaf or layer < 1 or layer > max_layers:
				continue
			code = detail.full_code or ""
			title = detail.leaf_title or ""
			values.setdefault(detail.parent, {})[layer] = " - ".join(part for part in (code, title) if part)

	for row in rows:
		for layer, label in values.get(row.get("tafsili_allocation"), {}).items():
			row[f"tafsili_{layer}"] = label
	return rows


def get_layer_columns(max_layers):
	return [
		{
			"fieldname": f"tafsili_{layer}",
			"label": frappe._("Tafsili {0}").format(layer),
			"fieldtype": "Data",
			"width": 220,
		}
		for layer in range(1, max_layers + 1)
	]
