from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint


ENTIRE_GROUP = "Entire Group"
SPECIFIC_LEAF = "Specific Leaf"


def normalize_restriction_type(value):
	# Rows created before restriction types were introduced represented an
	# unrestricted group. Treat an empty value as that legacy meaning.
	return value or ENTIRE_GROUP


def validate_account(doc, method=None):
	rows = list(doc.get("tafsili_layer_rules") or [])
	if doc.is_group and rows:
		frappe.throw(_("Tafsili layer rules can only be defined for ledger accounts."))
	if not rows:
		return

	layers = defaultdict(list)
	group_layers = {}
	for row in rows:
		layer_number = cint(row.layer_number)
		if layer_number < 1:
			frappe.throw(_("Tafsili layer numbers must be positive integers."))
		layers[layer_number].append(row)

		group = frappe.db.get_value(
			"Tafsili Group", row.tafsili_group, ["company", "disabled"], as_dict=True
		)
		if not group or group.company != doc.company:
			frappe.throw(_("Every Tafsili Group must belong to the Account company."))
		if group.disabled:
			frappe.throw(_("A disabled Tafsili Group cannot be assigned to an Account."))

		previous_layer = group_layers.setdefault(row.tafsili_group, layer_number)
		if previous_layer != layer_number:
			frappe.throw(
				_("A Tafsili Group cannot be assigned to more than one layer on the same account.")
			)

		restriction_type = normalize_restriction_type(row.get("restriction_type"))
		if restriction_type not in (ENTIRE_GROUP, SPECIFIC_LEAF):
			frappe.throw(_("Unknown Tafsili allowed target type on layer {0}.").format(layer_number))
		if restriction_type == ENTIRE_GROUP:
			if row.get("tafsili_leaf"):
				frappe.throw(_("An Entire Group rule cannot contain a Specific Tafsili Leaf."))
			continue

		if not row.get("tafsili_leaf"):
			frappe.throw(_("A Specific Leaf rule requires a Tafsili Leaf."))
		leaf = frappe.db.get_value(
			"Tafsili Leaf",
			row.tafsili_leaf,
			["company", "tafsili_group", "disabled"],
			as_dict=True,
		)
		if (
			not leaf
			or leaf.disabled
			or leaf.company != doc.company
			or leaf.tafsili_group != row.tafsili_group
		):
			frappe.throw(
				_(
					"The Specific Tafsili Leaf is disabled, belongs to another company, or is outside the selected group."
				)
			)

	ordered_layers = sorted(layers)
	expected_layers = list(range(1, len(ordered_layers) + 1))
	if ordered_layers != expected_layers:
		frappe.throw(_("Tafsili layers must start at 1 and remain consecutive."))

	for layer_number, layer_rows in layers.items():
		mandatory_values = {cint(row.mandatory) for row in layer_rows}
		if len(mandatory_values) != 1:
			frappe.throw(
				_("All allowed targets in Tafsili layer {0} must use the same Mandatory value.").format(
					layer_number
				)
			)

		seen_targets = set()
		whole_groups = set()
		specific_groups = set()
		for row in layer_rows:
			restriction_type = normalize_restriction_type(row.get("restriction_type"))
			target = (
				restriction_type,
				row.tafsili_group,
				row.tafsili_leaf if restriction_type == SPECIFIC_LEAF else None,
			)
			if target in seen_targets:
				frappe.throw(_("A Tafsili allowed target cannot be repeated in the same layer."))
			seen_targets.add(target)
			if restriction_type == ENTIRE_GROUP:
				whole_groups.add(row.tafsili_group)
			else:
				specific_groups.add(row.tafsili_group)

		if whole_groups & specific_groups:
			frappe.throw(
				_(
					"A layer cannot allow an entire Tafsili Group and also restrict individual leaves from that group."
				)
			)


def validate_journal_entry(doc, method=None):
	for row in doc.accounts:
		if not row.account:
			continue
		layers = get_account_rules(row.account)
		mandatory = any(layer.mandatory for layer in layers)
		if mandatory and not row.get("tafsili_allocation"):
			frappe.throw(_("Row {0}: Tafsili is required for account {1}.").format(row.idx, row.account))
		if not layers and row.get("tafsili_allocation"):
			frappe.throw(_("Row {0}: Account {1} has no Tafsili layer rules.").format(row.idx, row.account))
		if row.get("tafsili_allocation"):
			allocation = frappe.get_doc("Tafsili Allocation", row.tafsili_allocation)
			allocation.validate_against(doc.company, row.account, layers)
			row.tafsili_summary = allocation.display_title
		else:
			row.tafsili_summary = None


def get_account_rules(account, account_doctype="Account"):
	"""Return account rules grouped by layer, with one or more allowed targets."""
	rows = frappe.get_all(
		"Tafsili Layer Rule",
		filters={"parenttype": account_doctype, "parent": account, "parentfield": "tafsili_layer_rules"},
		fields=[
			"name",
			"idx",
			"layer_number",
			"mandatory",
			"restriction_type",
			"tafsili_group",
			"tafsili_leaf",
		],
		order_by="layer_number asc, idx asc",
	)
	layers = []
	for layer_number in sorted({cint(row.layer_number) for row in rows}):
		layer_rows = [row for row in rows if cint(row.layer_number) == layer_number]
		layers.append(
			frappe._dict(
				layer_number=layer_number,
				mandatory=cint(layer_rows[0].mandatory),
				targets=[
					frappe._dict(
						restriction_type=normalize_restriction_type(row.restriction_type),
						tafsili_group=row.tafsili_group,
						tafsili_leaf=row.tafsili_leaf,
					)
					for row in layer_rows
				],
			)
		)
	return layers


def is_leaf_allowed(layer, leaf_name, leaf_group):
	return any(
		target.tafsili_group == leaf_group
		and (
			target.restriction_type == ENTIRE_GROUP
			or (target.restriction_type == SPECIFIC_LEAF and target.tafsili_leaf == leaf_name)
		)
		for target in layer.targets
	)
