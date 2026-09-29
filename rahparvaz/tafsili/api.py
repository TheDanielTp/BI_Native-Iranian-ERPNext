import json

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili.validation import (
	ENTIRE_GROUP,
	SPECIFIC_LEAF,
	get_account_rules,
	is_leaf_allowed,
)


@frappe.whitelist()
def get_editor_data(account, allocation=None, company=None):
	return _get_editor_data(account, allocation, company, "Account")


@frappe.whitelist()
def get_memorandum_editor_data(account, allocation=None, company=None):
	return _get_editor_data(account, allocation, company, "Memorandum Account")


def _get_editor_data(account, allocation, company, account_doctype):
	if not frappe.db.exists(account_doctype, account):
		frappe.throw(_("Account not found."))
	account_doc = frappe.get_doc(account_doctype, account)
	account_doc.check_permission("read")
	account_data = frappe._dict(company=account_doc.company, is_group=account_doc.is_group)
	if company and account_data.company != company:
		frappe.throw(_("Account does not belong to the selected company."))
	if account_data.is_group:
		frappe.throw(_("Tafsili can only be entered for a ledger account."))

	layers = get_account_rules(account, account_doctype)
	group_names = list(
		{
			target.tafsili_group
			for layer in layers
			for target in layer.targets
			if target.tafsili_group
		}
	)
	groups = {
		row.name: row
		for row in frappe.get_all(
			"Tafsili Group",
			filters={"name": ("in", group_names or [""])},
			fields=["name", "group_code", "group_title", "company", "disabled"],
		)
	}
	exact_leaf_names = list(
		{
			target.tafsili_leaf
			for layer in layers
			for target in layer.targets
			if target.restriction_type == SPECIFIC_LEAF and target.tafsili_leaf
		}
	)
	exact_leaves = {
		row.name: row
		for row in frappe.get_all(
			"Tafsili Leaf",
			filters={"name": ("in", exact_leaf_names or [""])},
			fields=["name", "full_code", "leaf_title", "tafsili_group", "company", "disabled"],
		)
	}

	selected = {}
	if allocation:
		allocation_doc = frappe.get_doc("Tafsili Allocation", allocation)
		allocation_doc.check_permission("read")
		selected_account = allocation_doc.account if account_doctype == "Account" else allocation_doc.memorandum_account
		if selected_account != account or allocation_doc.company != account_data.company:
			frappe.throw(_("The selected Tafsili Allocation belongs to another company or account."))
		selected = {row.layer_number: row.tafsili_leaf for row in allocation_doc.details}

	result_layers = []
	for layer in layers:
		targets = []
		for target in layer.targets:
			group = groups.get(target.tafsili_group)
			if not group or group.company != account_data.company or group.disabled:
				frappe.throw(
					_("Tafsili Group for layer {0} is missing, disabled, or belongs to another company.").format(
						layer.layer_number
					)
				)
			target_data = {
				"restriction_type": target.restriction_type,
				"tafsili_group": target.tafsili_group,
				"group_code": group.group_code,
				"group_title": group.group_title,
				"tafsili_leaf": target.tafsili_leaf,
			}
			if target.restriction_type == SPECIFIC_LEAF:
				leaf = exact_leaves.get(target.tafsili_leaf)
				if (
					not leaf
					or leaf.disabled
					or leaf.company != account_data.company
					or leaf.tafsili_group != target.tafsili_group
				):
					frappe.throw(
						_("Specific Tafsili Leaf for layer {0} is missing, disabled, or invalid.").format(
							layer.layer_number
						)
					)
				target_data.update(full_code=leaf.full_code, leaf_title=leaf.leaf_title)
			targets.append(target_data)

		result_layers.append(
			{
				"layer_number": layer.layer_number,
				"mandatory": cint(layer.mandatory),
				"selected_leaf": selected.get(layer.layer_number),
				"allowed_targets": targets,
				"allowed_summary": _allowed_summary(targets),
			}
		)

	return {"company": account_data.company, "rules": result_layers}


def _allowed_summary(targets):
	labels = []
	for target in targets:
		if target["restriction_type"] == ENTIRE_GROUP:
			labels.append(f'{target["group_code"]} {target["group_title"]}')
		else:
			labels.append(f'{target["full_code"]} {target["leaf_title"]}')
	return " | ".join(labels)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_allowed_leaves(doctype, txt, searchfield, start, page_len, filters):
	return _search_allowed_leaves(doctype, txt, searchfield, start, page_len, filters, "Account")


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_allowed_memorandum_leaves(doctype, txt, searchfield, start, page_len, filters):
	return _search_allowed_leaves(doctype, txt, searchfield, start, page_len, filters, "Memorandum Account")


def _search_allowed_leaves(doctype, txt, searchfield, start, page_len, filters, account_doctype):
	filters = frappe.parse_json(filters) or {}
	account = filters.get("account")
	company = filters.get("company")
	layer_number = cint(filters.get("layer_number"))
	if not account or not company or not layer_number:
		return []

	account_data = frappe.db.get_value(account_doctype, account, ["company", "is_group"], as_dict=True)
	if not account_data or account_data.company != company or account_data.is_group:
		return []
	frappe.get_doc(account_doctype, account).check_permission("read")

	layer = next(
		(layer for layer in get_account_rules(account, account_doctype) if layer.layer_number == layer_number), None
	)
	if not layer:
		return []

	whole_groups = [
		target.tafsili_group
		for target in layer.targets
		if target.restriction_type == ENTIRE_GROUP
	]
	exact_leaves = [
		target.tafsili_leaf
		for target in layer.targets
		if target.restriction_type == SPECIFIC_LEAF and target.tafsili_leaf
	]
	candidate_names = set(exact_leaves)
	if whole_groups:
		candidate_names.update(
			frappe.get_all(
				"Tafsili Leaf",
				filters={
					"company": company,
					"tafsili_group": ("in", whole_groups),
					"disabled": 0,
				},
				pluck="name",
			)
		)
	if not candidate_names:
		return []

	text_filter = f"%{txt}%"
	rows = frappe.get_list(
		"Tafsili Leaf",
		filters={"name": ("in", list(candidate_names)), "company": company, "disabled": 0},
		or_filters={
			"name": ("like", text_filter),
			"full_code": ("like", text_filter),
			"leaf_title": ("like", text_filter),
		},
		fields=["name", "full_code", "leaf_title"],
		order_by="full_code asc",
		limit_start=cint(start),
		limit_page_length=cint(page_len),
	)
	return [[row.name, row.full_code, row.leaf_title] for row in rows]


@frappe.whitelist()
def get_or_create_allocation(company, account, selections):
	return _get_or_create_allocation(company, account, selections, "Account", "Journal Entry")


@frappe.whitelist()
def get_or_create_memorandum_allocation(company, account, selections):
	return _get_or_create_allocation(
		company, account, selections, "Memorandum Account", "Memorandum Voucher"
	)


def _get_or_create_allocation(company, account, selections, account_doctype, voucher_doctype):
	if not (
		frappe.has_permission(voucher_doctype, ptype="create")
		or frappe.has_permission(voucher_doctype, ptype="write")
	):
		frappe.throw(_("You are not permitted to create accounting vouchers."), frappe.PermissionError)
	frappe.get_doc("Company", company).check_permission("read")
	if not frappe.db.exists(account_doctype, account):
		frappe.throw(_("Account not found."))
	frappe.get_doc(account_doctype, account).check_permission("read")

	if isinstance(selections, str):
		selections = json.loads(selections)
	selections = {cint(key): value for key, value in (selections or {}).items() if value}

	account_company = frappe.db.get_value(account_doctype, account, "company")
	if account_company != company:
		frappe.throw(_("Account does not belong to the selected company."))

	layers = get_account_rules(account, account_doctype)
	if not layers:
		return {"name": None, "display_title": None}
	if not selections and not any(layer.mandatory for layer in layers):
		return {"name": None, "display_title": None}

	details = []
	for layer in layers:
		leaf_name = selections.get(cint(layer.layer_number))
		if layer.mandatory and not leaf_name:
			frappe.throw(_("Tafsili layer {0} is mandatory.").format(layer.layer_number))

		leaf = None
		if leaf_name:
			leaf = frappe.db.get_value(
				"Tafsili Leaf",
				leaf_name,
				[
					"company",
					"tafsili_group",
					"leaf_code",
					"full_code",
					"leaf_title",
					"disabled",
				],
				as_dict=True,
			)
			if not leaf or leaf.disabled or leaf.company != company:
				frappe.throw(_("Selected Tafsili Leaf is disabled, does not exist, or belongs to another company."))
			if not is_leaf_allowed(layer, leaf_name, leaf.tafsili_group):
				frappe.throw(
					_("Selected Tafsili Leaf is not allowed for layer {0}.").format(layer.layer_number)
				)

		details.append(
			{
				"layer_number": layer.layer_number,
				"tafsili_group": leaf.tafsili_group if leaf else None,
				"tafsili_leaf": leaf_name,
				"mandatory": layer.mandatory,
				"group_code": (
					frappe.db.get_value("Tafsili Group", leaf.tafsili_group, "group_code") if leaf else None
				),
				"leaf_code": leaf.leaf_code if leaf else None,
				"full_code": leaf.full_code if leaf else None,
				"leaf_title": leaf.leaf_title if leaf else None,
			}
		)

	probe = frappe.new_doc("Tafsili Allocation")
	probe.company = company
	if account_doctype == "Account":
		probe.account = account
	else:
		probe.memorandum_account = account
	for detail in details:
		probe.append("details", detail)
	probe.set_fingerprint_and_title()

	existing = frappe.db.get_value(
		"Tafsili Allocation", {"company": company, "fingerprint": probe.fingerprint}, "name"
	)
	if existing:
		return {
			"name": existing,
			"display_title": frappe.db.get_value("Tafsili Allocation", existing, "display_title"),
		}

	probe.insert(ignore_permissions=True)
	return {"name": probe.name, "display_title": probe.display_title}
