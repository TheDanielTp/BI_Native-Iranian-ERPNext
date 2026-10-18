import frappe
from frappe.utils import cint

from rahparvaz.tafsili.leaves import leaf_labels


def get_max_layers(company):
	"""The highest layer any ledger account of the company defines (columns beyond it stay empty)."""
	value = frappe.db.sql(
		"""
		select coalesce(max(layer.layer_number), 0)
		from `tabAccount Tafsili Layer` layer
		inner join `tabAccount` account on account.name = layer.parent
		where layer.parenttype = 'Account'
		  and layer.parentfield = 'tafsili_layers'
		  and account.company = %s
		  and account.is_group = 0
		""",
		company,
	)[0][0]
	return cint(value)


def add_layer_values(rows, max_layers, split_code_and_title=False):
	"""Add code/title pairs or combined labels for the Tafsili layers of posting rows.

	A row carries the leaf of each layer in its ``tafsili_<n>`` columns.
	"""
	columns = [f"tafsili_{layer}" for layer in range(1, max_layers + 1)]
	labels = leaf_labels({row.get(column) for row in rows for column in columns})
	if not labels:
		return rows
	for row in rows:
		for layer, column in enumerate(columns, 1):
			label = labels.get(row.get(column))
			if not label:
				continue
			if split_code_and_title:
				row[f"tafsili_{layer}_code"] = label.code
				row[f"tafsili_{layer}_title"] = label.title
			else:
				row[f"tafsili_{layer}_label"] = f"{label.code} - {label.title}"
	return rows


def get_layer_columns(max_layers, split_code_and_title=False):
	if split_code_and_title:
		return [
			column
			for layer in range(1, max_layers + 1)
			for column in (
				{
					"fieldname": f"tafsili_{layer}_code",
					"label": frappe._("Tafsili Code {0}").format(layer),
					"fieldtype": "Data",
					"width": 130,
				},
				{
					"fieldname": f"tafsili_{layer}_title",
					"label": frappe._("Tafsili Title {0}").format(layer),
					"fieldtype": "Data",
					"width": 220,
				},
			)
		]
	return [
		{
			"fieldname": f"tafsili_{layer}_label",
			"label": frappe._("Tafsili {0}").format(layer),
			"fieldtype": "Data",
			"width": 220,
		}
		for layer in range(1, max_layers + 1)
	]
