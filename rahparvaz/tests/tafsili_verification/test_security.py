"""V-K1: every whitelisted Tafsili / register / cheque / year-end entry point called by users of different rights.

A user with no accounting role must be refused by every one (nothing may be read or written). The matrix for the other roles is
recorded for review (``probe`` writes it to /tmp/tafsili_security_probe.json).
"""

import json

import frappe

from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_matrix import World

USERS = {
	"none": ("zz.v.none@example.com", ["Employee"]),
	"sales": ("zz.v.sales@example.com", ["Sales User"]),
	"accounts_user": ("zz.v.user@example.com", ["Accounts User"]),
	"accounts_manager": ("zz.v.manager@example.com", ["Accounts Manager"]),
	"auditor": ("zz.v.auditor@example.com", ["Auditor"]),
}


def _make_users():
	for email, roles in USERS.values():
		if frappe.db.exists("User", email):
			frappe.delete_doc("User", email, force=True, ignore_permissions=True)
		frappe.get_doc({
			"doctype": "User", "email": email, "first_name": "Zz", "send_welcome_email": 0,
			"roles": [{"role": role} for role in roles if frappe.db.exists("Role", role)],
		}).insert(ignore_permissions=True)


def calls(w):
	"""name -> zero-argument callable, using the matrix world's data."""
	from rahparvaz.register import backfill, renumber, status
	from rahparvaz.tafsili import api
	from rahparvaz.cheque import reports as cheque_reports
	from rahparvaz.person_card import card

	customer, group, leaf = w.masters["customer"], w.group.name, w.leaves["customer"]
	year = frappe.db.get_value("Fiscal Year", {"name": ["like", "سال مالی آزمایشی%"]}, "name")
	return {
		"api.get_account_layers": lambda: api.get_account_layers(w.receivable),
		"api.get_company_layers": lambda: api.get_company_layers(COMPANY),
		"api.resolve_leaf": lambda: api.resolve_leaf("1", {"account": w.receivable, "layer": 1}),
		"api.get_editor_groups": lambda: api.get_editor_groups(COMPANY),
		"api.search_group_leaves": lambda: api.search_group_leaves(COMPANY, group),
		"api.match_group_leaves": lambda: api.match_group_leaves(COMPANY, group, "1"),
		"api.get_leaf_labels": lambda: api.get_leaf_labels([leaf]),
		"api.complete_row": lambda: api.complete_row(COMPANY, w.receivable, {}, {"party_type": "Customer", "party": customer}),
		"api.connection_targets": lambda: api.connection_targets("Customer", customer),
		"api.connection_similar": lambda: api.connection_similar(COMPANY, "Customer", customer),
		"api.connection_apply": lambda: api.connection_apply("Customer", customer, json.dumps([{"company": COMPANY, "action": "none"}])),
		"api.connection_remove": lambda: api.connection_remove("Customer", customer, group),
		"api.leaf_master_options": lambda: api.leaf_master_options(leaf),
		"api.leaf_create_master": lambda: api.leaf_create_master(leaf, "Customer"),
		"api.leaf_link_master": lambda: api.leaf_link_master(leaf, "Customer", customer),
		"api.connection_connected_names": lambda: api.connection_connected_names("Customer"),
		"api.type_masters": lambda: api.type_masters(frappe.db.get_value("Tafsili Group", group, "tafsili_type"), COMPANY),
		"api.bulk_preview": lambda: api.bulk_preview(COMPANY, "Customer", group),
		"api.bulk_start_connect": lambda: api.bulk_start_connect(COMPANY, "Customer", group),
		"api.bulk_start_disconnect": lambda: api.bulk_start_disconnect(COMPANY, "Customer", group, json.dumps([customer])),
		"api.bulk_start_create_masters": lambda: api.bulk_start_create_masters(COMPANY, "Customer", group),
		"api.bulk_cancel": lambda: api.bulk_cancel("no-such-run"),
		"api.bulk_retry": lambda: api.bulk_retry("no-such-run"),
		"api.bulk_propose_pairs": lambda: api.bulk_propose_pairs(COMPANY, "Customer", group),
		"api.bulk_apply_pairs": lambda: api.bulk_apply_pairs(COMPANY, "Customer", group, json.dumps([[customer, leaf]])),
		"api.excel_import": lambda: api.excel_import(COMPANY, "/files/none.xlsx"),
		"api.opening_import": lambda: api.opening_import(COMPANY, "/files/none.xlsx", "2026-01-01"),
		"api.opening_temporary_account": lambda: api.opening_temporary_account(COMPANY),
		"api.cheque_opening_import": lambda: api.cheque_opening_import(COMPANY, "/files/none.xlsx"),
		"api.cheque_opening_reconcile": lambda: api.cheque_opening_reconcile(COMPANY),
		"api.account_copy_layers": lambda: api.account_copy_layers(w.receivable, json.dumps([w.payable])),
		"api.account_below": lambda: api.account_below(frappe.db.get_value("Account", w.receivable, "parent_account")),
		"api.account_apply_below": lambda: api.account_apply_below(w.receivable, frappe.db.get_value("Account", w.receivable, "parent_account")),
		"register.make_permanent": lambda: status.make_permanent(COMPANY, year, "2026-01-31"),
		"register.make_final": lambda: status.make_final(COMPANY, year),
		"register.reopen": lambda: status.reopen(COMPANY, year, "Temporary", "probe"),
		"register.cancel_with_reason": lambda: status.cancel_with_reason("Journal Entry", "NO-SUCH-VOUCHER", "probe"),
		"register.entry_info": lambda: status.entry_info("Journal Entry", "NO-SUCH-VOUCHER"),
		"register.renumber.preview": lambda: renumber.preview(COMPANY, year),
		"register.renumber.apply": lambda: renumber.apply(COMPANY, year, "probe"),
		"register.backfill": lambda: backfill.number_existing_vouchers(COMPANY),
		"cheque.calendar_events": lambda: cheque_reports.calendar_events("2026-01-01", "2026-12-31"),
		"person_card.card": lambda: card.card(frappe._dict(company=COMPANY, leaf=leaf)),
	}


def probe():
	"""{user_key: {call_name: 'allowed' | 'refused' | 'error: …'}}; written to /tmp/tafsili_security_probe.json."""
	from rahparvaz.tafsili import bulk

	w = World()
	_make_users()
	matrix = {}
	background = bulk.BACKGROUND
	bulk.BACKGROUND = False  # a call that is wrongly allowed must not queue a real job
	for key, (email, _roles) in USERS.items():
		frappe.set_user(email)
		matrix[key] = {}
		try:
			for name, call in calls(w).items():
				frappe.db.savepoint("security_probe")
				try:
					call()
					outcome = "allowed"
				except (frappe.PermissionError, frappe.AuthenticationError):
					outcome = "refused"
				except Exception as error:  # noqa: BLE001
					text = f"{type(error).__name__}: {error}"[:140]
					outcome = "refused" if "not permitted" in text.lower() or "no permission" in text.lower() else f"error: {text}"
				finally:
					frappe.db.rollback(save_point="security_probe")
				matrix[key][name] = outcome
		finally:
			frappe.set_user("Administrator")
	bulk.BACKGROUND = background
	with open("/tmp/tafsili_security_probe.json", "w", encoding="utf-8") as handle:
		json.dump(matrix, handle, ensure_ascii=False, indent=1)
	return {user: sum(1 for value in row.values() if value == "allowed") for user, row in matrix.items()}


def run_all():
	"""A user with no accounting role is refused by every entry point (an 'allowed' is a leak or an unguarded write)."""
	matrix = probe_matrix_none()
	allowed = [name for name, outcome in matrix.items() if outcome == "allowed"]
	assert not allowed, f"entry points answering a user with no accounting role: {allowed}"
	return "ok"


def probe_matrix_none():
	probe()
	with open("/tmp/tafsili_security_probe.json", encoding="utf-8") as handle:
		return json.load(handle)["none"]
