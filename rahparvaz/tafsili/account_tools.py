"""Tools for giving many accounts the same Tafsili layers (design 5.2): copy a setup, apply it below a group account, and
(an opt-in setting) let a new ledger account take the setup its siblings share.

The company decides which accounts carry which layers; these tools only save the typing. Every target is validated exactly
as if its layers were edited by hand, so a layer that postings use cannot be taken away and a group of another company is
refused; one failing target never stops the others.
"""

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili import layers as rules


def signature(account):
	"""A comparable shape of an account's layer setup (empty tuple for none)."""
	layers = rules.get_layers(account)
	return tuple(
		(
			number,
			int(layer.mandatory),
			layer.default_leaf or "",
			layer.if_no_leaf or "",
			int(layer.auto_single),
			tuple(
				sorted(
					(group, target.scope, tuple(sorted(target.leaves)))
					for group, target in layer.targets.items()
				)
			),
		)
		for number, layer in sorted(layers.items())
	)


def _rows_of(source):
	"""The three child tables of the source as plain dicts (without names, parents or idx)."""
	doc = frappe.get_doc("Account", source)
	keep = {
		"tafsili_layers": (
			"layer_number",
			"mandatory",
			"default_leaf",
			"if_master_has_no_leaf",
			"auto_fill_single",
		),
		"tafsili_targets": ("layer_number", "tafsili_group", "leaf_scope"),
		"tafsili_leaves": ("layer_number", "tafsili_group", "tafsili_leaf"),
	}
	return {
		table: [{field: row.get(field) for field in fields} for row in doc.get(table) or []]
		for table, fields in keep.items()
	}


def copy_layers(source, targets):
	"""Give every target account the layer setup of ``source``. Returns {"copied": [...], "failed": [(account, message)]}."""
	frappe.has_permission("Account", "write", throw=True)
	frappe.has_permission("Account", "read", source, throw=True)
	source_company, source_group = frappe.db.get_value("Account", source, ["company", "is_group"])
	if cint(source_group):
		frappe.throw(_("The source must be a ledger account."))
	rows = _rows_of(source)
	if not rows["tafsili_layers"]:
		frappe.throw(_("{0} has no Tafsili layers to copy.").format(source))
	copied, failed = [], []
	for target in dict.fromkeys(targets or []):
		if target == source:
			continue
		try:
			_apply(source_company, rows, target)
			copied.append(target)
		except frappe.ValidationError as error:
			frappe.clear_last_message()
			failed.append((target, str(error)))
	rules.clear_cache()
	return {"copied": copied, "failed": failed}


def _apply(company, rows, target):
	frappe.db.savepoint("tafsili_copy_layers")
	try:
		doc = frappe.get_doc("Account", target)
		if doc.company != company:
			frappe.throw(_("{0} belongs to another company.").format(target))
		if cint(doc.is_group):
			frappe.throw(_("{0} is a group: Tafsili layers belong to ledger accounts.").format(target))
		for table, table_rows in rows.items():
			doc.set(table, [])
			for row in table_rows:
				doc.append(table, dict(row))
		doc.save()
	except Exception:
		frappe.db.rollback(save_point="tafsili_copy_layers")
		raise
	frappe.db.release_savepoint("tafsili_copy_layers")


def accounts_below(group_account):
	"""[{name, has_layers}] the ledger accounts under a group account (the tool's preview)."""
	frappe.has_permission("Account", "read", group_account, throw=True)
	lft, rgt, company = frappe.db.get_value("Account", group_account, ["lft", "rgt", "company"])
	names = frappe.get_all(
		"Account",
		filters={"company": company, "is_group": 0, "lft": [">", lft], "rgt": ["<", rgt]},
		pluck="name",
		order_by="lft",
		limit_page_length=0,
	)
	with_layers = set(
		frappe.get_all(
			"Account Tafsili Layer",
			filters={"parenttype": "Account", "parent": ["in", names or [""]]},
			pluck="parent",
			limit_page_length=0,
		)
	)
	return [{"name": name, "has_layers": int(name in with_layers)} for name in names]


def apply_below(source, group_account, only_empty=True):
	"""Copy ``source``'s layers to every ledger account below ``group_account`` (by default only those with none)."""
	targets = [row["name"] for row in accounts_below(group_account) if not (only_empty and row["has_layers"])]
	return copy_layers(source, targets)


# --- Inherit on create (opt-in) ----------------------------------------------------------------------------------------------


def inherit_on_create(doc, method=None):
	"""A new ledger account takes the layers that all its siblings share, when the company switched that on.

	Only when the siblings (the other ledger accounts under the same parent) all have the same non-empty setup: with any
	difference there is nothing to inherit and the company sets it by hand.
	"""
	if not doc.is_new() or cint(doc.is_group) or not doc.parent_account or doc.get("tafsili_layers"):
		return
	if not cint(frappe.db.get_single_value("Tafsili Settings", "inherit_layers_on_create")):
		return
	siblings = frappe.get_all(
		"Account",
		filters={"parent_account": doc.parent_account, "is_group": 0, "company": doc.company},
		pluck="name",
		limit_page_length=50,
	)
	shapes = {signature(name) for name in siblings}
	if len(shapes) != 1 or not next(iter(shapes)):
		return
	rows = _rows_of(siblings[0])
	for table, table_rows in rows.items():
		for row in table_rows:
			doc.append(table, dict(row))
