"""Validation of an Account's Tafsili layer setup (the three layer tables)."""

from collections import Counter

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili import settings


def validate_account(doc, method=None):
	layer_rows = list(doc.get("tafsili_layers") or [])
	target_rows = list(doc.get("tafsili_targets") or [])
	leaf_rows = list(doc.get("tafsili_leaves") or [])
	before = _before(doc)
	if not (layer_rows or target_rows or leaf_rows):
		_check_removed(doc, before, {}, {})
		rules.clear_cache(doc.name)
		return
	if cint(doc.is_group):
		frappe.throw(_("Tafsili layers can only be defined for ledger accounts."))

	limit = settings.max_layers()
	numbers = []
	for row in layer_rows:
		row.layer_number = cint(row.layer_number)
		if not 1 <= row.layer_number <= limit:
			frappe.throw(_("Row {0}: Tafsili layers are numbered 1 to {1}.").format(row.idx, limit))
		numbers.append(row.layer_number)
	if [number for number, count in Counter(numbers).items() if count > 1]:
		frappe.throw(_("A Tafsili layer number can be used only once."))

	groups = {}
	for row in target_rows:
		row.layer_number = cint(row.layer_number)
		if row.layer_number not in numbers:
			frappe.throw(_("Row {0}: layer {1} is not defined.").format(row.idx, row.layer_number))
		if row.leaf_scope not in rules.SCOPES:
			frappe.throw(_("Row {0}: unknown scope {1}.").format(row.idx, row.leaf_scope))
		if row.tafsili_group in groups:
			frappe.throw(
				_("A Tafsili group can be used only once per account: {0}.").format(row.tafsili_group)
			)
		info = frappe.db.get_value("Tafsili Group", row.tafsili_group, ["company", "disabled"], as_dict=True)
		if not info or info.company != doc.company:
			frappe.throw(
				_("Row {0}: the Tafsili group must belong to the account's company.").format(row.idx)
			)
		known = before and any(
			target.tafsili_group == row.tafsili_group and cint(target.layer_number) == row.layer_number
			for target in before.get("tafsili_targets") or []
		)
		if info.disabled and not known:
			frappe.throw(_("Row {0}: a disabled Tafsili group cannot be added.").format(row.idx))
		groups[row.tafsili_group] = row
	for number in numbers:
		if not any(row.layer_number == number for row in target_rows):
			frappe.throw(_("Tafsili layer {0} needs at least one Tafsili group.").format(number))

	listed = Counter()
	for row in leaf_rows:
		row.layer_number = cint(row.layer_number)
		target = groups.get(row.tafsili_group)
		if not target or target.layer_number != row.layer_number:
			frappe.throw(
				_("Row {0}: {1} is not a group of layer {2}.").format(
					row.idx, row.tafsili_group, row.layer_number
				)
			)
		if target.leaf_scope == rules.ALL:
			frappe.throw(_("Row {0}: a group with all leaves allowed lists none.").format(row.idx))
		identity = rules.leaf_identity(row.tafsili_leaf)
		if not identity or identity.company != doc.company or identity.tafsili_group != row.tafsili_group:
			frappe.throw(
				_("Row {0}: the Tafsili account is not a leaf of {1}.").format(row.idx, row.tafsili_group)
			)
		known = before and any(
			leaf.tafsili_leaf == row.tafsili_leaf and cint(leaf.layer_number) == row.layer_number
			for leaf in before.get("tafsili_leaves") or []
		)
		if identity.disabled and not known:
			frappe.throw(_("Row {0}: a disabled Tafsili account cannot be added.").format(row.idx))
		listed[(row.layer_number, row.tafsili_group, row.tafsili_leaf)] += 1
	if [key for key, count in listed.items() if count > 1]:
		frappe.throw(_("A Tafsili account can be listed only once per layer."))
	for group, target in groups.items():
		if target.leaf_scope == rules.ONLY and not any(
			row.tafsili_group == group and row.layer_number == target.layer_number for row in leaf_rows
		):
			frappe.throw(_("Select at least one Tafsili account for {0}.").format(group))

	_check_layer_settings(doc, layer_rows, groups, leaf_rows, before)
	_check_removed(doc, before, {row.layer_number for row in layer_rows}, groups)
	rules.clear_cache(doc.name)
	_advise_system_account(doc, before)


def _advise_system_account(doc, before):
	"""Say (never block) when the setup would refuse the rows ERPNext builds for a system account."""
	from rahparvaz.tafsili import preflight

	if not doc.name or doc.is_new():
		return
	now = preflight.layer_risks(doc.name, rules.layers_from_document(doc))
	if not now:
		return
	if before and preflight.layer_risks(doc.name, rules.layers_from_document(before)) == now:
		return  # said already
	frappe.msgprint(" ".join(now), title=_("Tafsili layers on a system account"), indicator="orange")


def _check_layer_settings(doc, layer_rows, groups, leaf_rows, before):
	"""The completion settings of a layer: what to do when a master has no leaf, and the default leaf."""
	for row in layer_rows:
		row.if_master_has_no_leaf = row.get("if_master_has_no_leaf") or None
		choice = row.if_master_has_no_leaf
		if choice and choice not in ("Refuse", "Use the default leaf", "Leave empty"):
			frappe.throw(_("Row {0}: unknown setting {1}.").format(row.idx, choice))
		if choice == "Use the default leaf" and not row.get("default_leaf"):
			frappe.throw(_("Layer {0}: choose a default leaf, or another setting.").format(row.layer_number))
		leaf = row.get("default_leaf")
		if not leaf:
			continue
		identity = rules.leaf_identity(leaf)
		if not identity or identity.company != doc.company:
			frappe.throw(
				_("Layer {0}: the default leaf must be a Tafsili account of the account's company.").format(
					row.layer_number
				)
			)
		old = before and any(
			cint(old_row.layer_number) == row.layer_number and old_row.get("default_leaf") == leaf
			for old_row in before.get("tafsili_layers") or []
		)
		if identity.disabled and not old:
			frappe.throw(_("Layer {0}: the default leaf is disabled.").format(row.layer_number))
		target = next(
			(
				t
				for t in groups.values()
				if t.layer_number == row.layer_number and t.tafsili_group == identity.tafsili_group
			),
			None,
		)
		listed = {
			r.tafsili_leaf
			for r in leaf_rows
			if r.layer_number == row.layer_number and r.tafsili_group == identity.tafsili_group
		}
		allowed = bool(target) and (
			target.leaf_scope == rules.ALL
			or (target.leaf_scope == rules.ONLY and leaf in listed)
			or (target.leaf_scope == rules.EXCEPT and leaf not in listed)
		)
		if not allowed:
			frappe.throw(
				_("Layer {0}: the default leaf {1} is not one the layer accepts.").format(
					row.layer_number, leaf
				)
			)


def _before(doc):
	before = doc.get_doc_before_save()
	return before if before and before.name == doc.name else None


def _check_removed(doc, before, kept_layers, kept_groups):
	"""A layer or a group that postings already use cannot be taken away."""
	if not before:
		return
	for row in before.get("tafsili_layers") or []:
		number = cint(row.layer_number)
		if number not in kept_layers and rules.layer_in_use(doc.name, number):
			frappe.throw(
				_("Tafsili layer {0} is used by postings of {1} and cannot be removed.").format(
					number, doc.name
				)
			)
	for row in before.get("tafsili_targets") or []:
		number = cint(row.layer_number)
		if (
			number in kept_layers
			and row.tafsili_group not in kept_groups
			and rules.layer_in_use(doc.name, number, row.tafsili_group)
		):
			frappe.throw(
				_("Postings of {0} use {1} in layer {2}; it cannot be removed.").format(
					doc.name, row.tafsili_group, number
				)
			)


def before_rename_account(doc, method=None, old=None, new=None, merge=False):
	"""A merge moves every posting of the old account to the surviving one.

	A layer that postings use cannot disappear (the rule for removing a layer), so a merge is refused when the
	surviving account would not accept a Tafsili account that the old account's postings carry in a layer.
	"""
	if not merge or not new or old == new:
		return
	survivor = rules.get_layers(new)
	for layer, leaves in sorted(rules.used_leaves(old).items()):
		accepted = survivor.get(layer)
		for leaf in leaves:
			identity = rules.leaf_identity(leaf)
			if not accepted or not identity or not accepted.allows(identity.tafsili_group, leaf):
				frappe.throw(
					_(
						"Account {0} cannot be merged into {1}: its postings carry Tafsili accounts in layer {2} that {1} does not accept."
					).format(old, new, layer)
				)
