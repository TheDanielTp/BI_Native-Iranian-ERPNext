import json

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili.validation import get_account_rules


@frappe.whitelist()
def get_editor_data(account, allocation=None, company=None):
	if not frappe.db.exists("Account", account):
		frappe.throw(_("Account not found."))
	account_doc = frappe.get_doc("Account", account)
	account_doc.check_permission("read")
	account_data = frappe._dict(company=account_doc.company, is_group=account_doc.is_group)
	if company and account_data.company != company:
		frappe.throw(_("Account does not belong to the selected company."))
	if account_data.is_group:
		frappe.throw(_("Tafsili can only be entered for a ledger account."))

	rules = get_account_rules(account)
	groups = {
		row.name: row
		for row in frappe.get_all(
			"Tafsili Group",
			filters={"name": ("in", [rule.tafsili_group for rule in rules] or [""])},
			fields=["name", "group_code", "group_title", "company", "disabled"],
		)
	}
	selected = {}
	if allocation:
		allocation_doc = frappe.get_doc("Tafsili Allocation", allocation)
		allocation_doc.check_permission("read")
		if allocation_doc.account != account or allocation_doc.company != account_data.company:
			frappe.throw(_("The selected Tafsili Allocation belongs to another company or account."))
		selected = {row.layer_number: row.tafsili_leaf for row in allocation_doc.details}

	for rule in rules:
		group = groups.get(rule.tafsili_group)
		if not group or group.company != account_data.company or group.disabled:
			frappe.throw(
				_("Tafsili Group for layer {0} is missing, disabled, or belongs to another company.").format(
					rule.layer_number
				)
			)

	return {
		"company": account_data.company,
		"rules": [
			{
				"layer_number": rule.layer_number,
				"tafsili_group": rule.tafsili_group,
				"group_code": groups[rule.tafsili_group].group_code,
				"group_title": groups[rule.tafsili_group].group_title,
				"mandatory": cint(rule.mandatory),
				"selected_leaf": selected.get(rule.layer_number),
			}
			for rule in rules
		],
	}


@frappe.whitelist()
def get_or_create_allocation(company, account, selections):
	if not (
		frappe.has_permission("Journal Entry", ptype="create")
		or frappe.has_permission("Journal Entry", ptype="write")
	):
		frappe.throw(_("You are not permitted to create Journal Entries."), frappe.PermissionError)
	frappe.get_doc("Company", company).check_permission("read")
	if not frappe.db.exists("Account", account):
		frappe.throw(_("Account not found."))
	frappe.get_doc("Account", account).check_permission("read")

	if isinstance(selections, str):
		selections = json.loads(selections)
	selections = {cint(key): value for key, value in (selections or {}).items() if value}

	account_company = frappe.db.get_value("Account", account, "company")
	if account_company != company:
		frappe.throw(_("Account does not belong to the selected company."))

	rules = get_account_rules(account)
	if not rules:
		return {"name": None, "display_title": None}
	if not selections and not any(rule.mandatory for rule in rules):
		return {"name": None, "display_title": None}

	details = []
	for rule in rules:
		leaf_name = selections.get(cint(rule.layer_number))
		if rule.mandatory and not leaf_name:
			frappe.throw(_("Tafsili layer {0} is mandatory.").format(rule.layer_number))

		group = frappe.db.get_value(
			"Tafsili Group",
			rule.tafsili_group,
			["company", "group_code", "group_title", "disabled"],
			as_dict=True,
		)
		if not group or group.disabled or group.company != company:
			frappe.throw(_("Tafsili Group for layer {0} is disabled or invalid.").format(rule.layer_number))
		leaf = None
		if leaf_name:
			leaf = frappe.db.get_value(
				"Tafsili Leaf",
				leaf_name,
				["company", "tafsili_group", "leaf_code", "full_code", "leaf_title", "disabled"],
				as_dict=True,
			)
			if not leaf or leaf.disabled:
				frappe.throw(_("Selected Tafsili Leaf is disabled or does not exist."))
			if leaf.company != company or leaf.tafsili_group != rule.tafsili_group:
				frappe.throw(_("Selected Tafsili Leaf is not valid for layer {0}.").format(rule.layer_number))

		details.append(
			{
				"layer_number": rule.layer_number,
				"tafsili_group": rule.tafsili_group,
				"tafsili_leaf": leaf_name,
				"mandatory": rule.mandatory,
				"group_code": group.group_code,
				"leaf_code": leaf.leaf_code if leaf else None,
				"full_code": leaf.full_code if leaf else None,
				"leaf_title": leaf.leaf_title if leaf else None,
			}
		)

	probe = frappe.new_doc("Tafsili Allocation")
	probe.company = company
	probe.account = account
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
