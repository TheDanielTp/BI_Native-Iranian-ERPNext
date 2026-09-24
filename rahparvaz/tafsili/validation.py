import frappe
from frappe import _


def validate_account(doc, method=None):
	if doc.is_group and doc.get("tafsili_layer_rules"):
		frappe.throw(_("Tafsili layer rules can only be defined for ledger accounts."))

	rules = sorted(doc.get("tafsili_layer_rules") or [], key=lambda row: row.layer_number or 0)
	expected = 1
	groups = set()
	for row in rules:
		if row.layer_number != expected:
			frappe.throw(
				_("Tafsili layers must start at 1 and remain consecutive. Expected layer {0}.").format(
					expected
				)
			)
		if row.tafsili_group in groups:
			frappe.throw(_("A Tafsili Group cannot be used twice on the same account."))
		group = frappe.db.get_value(
			"Tafsili Group", row.tafsili_group, ["company", "disabled"], as_dict=True
		)
		if not group or group.company != doc.company:
			frappe.throw(_("Every Tafsili Group must belong to the Account company."))
		if group.disabled:
			frappe.throw(_("A disabled Tafsili Group cannot be assigned to an Account."))
		groups.add(row.tafsili_group)
		expected += 1


def validate_journal_entry(doc, method=None):
	for row in doc.accounts:
		if not row.account:
			continue
		rules = get_account_rules(row.account)
		mandatory = any(rule.mandatory for rule in rules)
		if mandatory and not row.get("tafsili_allocation"):
			frappe.throw(_("Row {0}: Tafsili is required for account {1}.").format(row.idx, row.account))
		if not rules and row.get("tafsili_allocation"):
			frappe.throw(_("Row {0}: Account {1} has no Tafsili layer rules.").format(row.idx, row.account))
		if row.get("tafsili_allocation"):
			allocation = frappe.get_doc("Tafsili Allocation", row.tafsili_allocation)
			allocation.validate_against(doc.company, row.account, rules)
			row.tafsili_summary = allocation.display_title
		else:
			row.tafsili_summary = None


def get_account_rules(account):
	return frappe.get_all(
		"Tafsili Layer Rule",
		filters={"parenttype": "Account", "parent": account, "parentfield": "tafsili_layer_rules"},
		fields=["layer_number", "tafsili_group", "mandatory"],
		order_by="layer_number asc",
	)
