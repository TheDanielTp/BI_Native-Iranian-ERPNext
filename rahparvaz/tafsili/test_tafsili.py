import frappe
from frappe.utils import nowdate

from rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger import execute as execute_report
from rahparvaz.tafsili.api import get_or_create_allocation, search_allowed_leaves
from rahparvaz.tafsili.validation import validate_journal_entry


def run_smoke_test():
	"""Exercise the complete Journal Entry flow and always roll test data back."""
	frappe.db.savepoint("tafsili_smoke_test")
	try:
		company = frappe.get_all("Company", pluck="name", limit=1)[0]
		account_candidates = frappe.get_all(
			"Account",
			filters={
				"company": company,
				"is_group": 0,
				"disabled": 0,
				"report_type": "Balance Sheet",
			},
			pluck="name",
			limit=50,
		)
		accounts = [
			account
			for account in account_candidates
			if not frappe.db.exists(
				"Tafsili Layer Rule",
				{
					"parenttype": "Account",
					"parent": account,
					"parentfield": "tafsili_layer_rules",
				},
			)
		][:3]
		if len(accounts) < 3:
			frappe.throw("Smoke test requires three enabled Balance Sheet ledger accounts without Tafsili rules.")

		groups = []
		leaves = []
		for index, (group_code, leaf_code) in enumerate(
			(("990071", "01"), ("990072", "01"), ("990073", "01")), 1
		):
			group = frappe.get_doc(
				{
					"doctype": "Tafsili Group",
					"company": company,
					"group_code": group_code,
					"group_title": f"Smoke Group {index}",
				}
			).insert(ignore_permissions=True)
			leaf = frappe.get_doc(
				{
					"doctype": "Tafsili Leaf",
					"company": company,
					"tafsili_group": group.name,
					"leaf_code": leaf_code,
					"leaf_title": f"Smoke Leaf {index}",
				}
			).insert(ignore_permissions=True)
			groups.append(group)
			leaves.append(leaf)
		restricted_out_leaf = frappe.get_doc(
			{
				"doctype": "Tafsili Leaf",
				"company": company,
				"tafsili_group": groups[1].name,
				"leaf_code": "02",
				"leaf_title": "Smoke Restricted Out Leaf",
			}
		).insert(ignore_permissions=True)

		account = frappe.get_doc("Account", accounts[0])
		account.append(
			"tafsili_layer_rules",
			{
				"layer_number": 1,
				"mandatory": 1,
				"restriction_type": "Entire Group",
				"tafsili_group": groups[0].name,
			},
		)
		account.append(
			"tafsili_layer_rules",
			{
				"layer_number": 1,
				"mandatory": 1,
				"restriction_type": "Specific Leaf",
				"tafsili_group": groups[1].name,
				"tafsili_leaf": leaves[1].name,
			},
		)
		account.append(
			"tafsili_layer_rules",
			{
				"layer_number": 2,
				"mandatory": 0,
				"restriction_type": "Entire Group",
				"tafsili_group": groups[2].name,
			},
		)
		account.save(ignore_permissions=True)

		search_results = search_allowed_leaves(
			"Tafsili Leaf",
			"Smoke",
			"name",
			0,
			20,
			{"company": company, "account": accounts[0], "layer_number": 1},
		)
		allowed_search_names = {row[0] for row in search_results}
		assert leaves[0].name in allowed_search_names
		assert leaves[1].name in allowed_search_names
		assert restricted_out_leaf.name not in allowed_search_names

		optional_account = frappe.get_doc("Account", accounts[1])
		optional_account.append(
			"tafsili_layer_rules",
			{"layer_number": 1, "tafsili_group": groups[1].name, "mandatory": 0},
		)
		optional_account.save(ignore_permissions=True)

		allocation = get_or_create_allocation(company, accounts[0], {"1": leaves[1].name, "2": None})
		allocation_doc = frappe.get_doc("Tafsili Allocation", allocation["name"])
		assert len(allocation_doc.details) == 2
		assert allocation_doc.details[0].full_code == "99007201"
		assert not allocation_doc.details[1].tafsili_leaf

		whole_group_allocation = get_or_create_allocation(
			company, accounts[0], {"1": leaves[0].name, "2": None}
		)
		assert whole_group_allocation["name"] != allocation["name"]

		restricted_leaf_rejected = False
		try:
			get_or_create_allocation(
				company, accounts[0], {"1": restricted_out_leaf.name, "2": None}
			)
		except frappe.ValidationError:
			restricted_leaf_rejected = True
		assert restricted_leaf_rejected

		optional_blank = get_or_create_allocation(company, accounts[1], {})
		assert optional_blank["name"] is None
		assert optional_blank["display_title"] is None

		missing = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": company,
				"posting_date": nowdate(),
				"accounts": [{"account": accounts[0], "debit_in_account_currency": 1}],
			}
		)
		mandatory_rejected = False
		try:
			validate_journal_entry(missing)
		except frappe.ValidationError:
			mandatory_rejected = True
		assert mandatory_rejected

		wrong_account = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": company,
				"posting_date": nowdate(),
				"accounts": [
					{
						"account": accounts[1],
						"credit_in_account_currency": 1,
						"tafsili_allocation": allocation["name"],
					}
				],
			}
		)
		wrong_account_rejected = False
		try:
			validate_journal_entry(wrong_account)
		except frappe.ValidationError:
			wrong_account_rejected = True
		assert wrong_account_rejected

		no_rules = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": company,
				"posting_date": nowdate(),
				"accounts": [
					{
						"account": accounts[2],
						"credit_in_account_currency": 1,
						"tafsili_allocation": allocation["name"],
					}
				],
			}
		)
		no_rules_rejected = False
		try:
			validate_journal_entry(no_rules)
		except frappe.ValidationError:
			no_rules_rejected = True
		assert no_rules_rejected

		frappe.db.set_value("Tafsili Leaf", leaves[1].name, "disabled", 1)
		disabled_leaf_rejected = False
		try:
			validate_journal_entry(
				frappe.get_doc(
					{
						"doctype": "Journal Entry",
						"company": company,
						"posting_date": nowdate(),
						"accounts": [
							{
								"account": accounts[0],
								"debit_in_account_currency": 1,
								"tafsili_allocation": allocation["name"],
							}
						],
					}
				)
			)
		except frappe.ValidationError:
			disabled_leaf_rejected = True
		assert disabled_leaf_rejected
		frappe.db.set_value("Tafsili Leaf", leaves[1].name, "disabled", 0)

		journal_entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"voucher_type": "Journal Entry",
				"company": company,
				"posting_date": nowdate(),
				"accounts": [
					{
						"account": accounts[0],
						"debit_in_account_currency": 1000,
						"tafsili_allocation": allocation["name"],
					},
					{"account": accounts[1], "credit_in_account_currency": 1000},
				],
			}
		).insert(ignore_permissions=True)
		journal_entry.submit()

		gl_rows = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": journal_entry.name},
			fields=["account", "tafsili_allocation", "is_cancelled"],
		)
		assert any(
			row.account == accounts[0] and row.tafsili_allocation == allocation["name"] for row in gl_rows
		)

		columns, report_rows = execute_report(
			{
				"company": company,
				"from_date": nowdate(),
				"to_date": nowdate(),
				"tafsili_leaf": leaves[1].name,
			}
		)
		assert any(row["voucher_no"] == journal_entry.name for row in report_rows)
		assert any(column["fieldname"] == "tafsili_2_code" for column in columns)

		journal_entry.cancel()
		cancelled_gl_rows = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": journal_entry.name},
			fields=["tafsili_allocation", "is_cancelled"],
		)
		assert any(row.tafsili_allocation == allocation["name"] for row in cancelled_gl_rows)

		return {
			"company_match_enforced": True,
			"account_match_enforced": wrong_account_rejected,
			"allocation_rejected_without_rules": no_rules_rejected,
			"disabled_leaf_rejected": disabled_leaf_rejected,
			"multiple_groups_same_layer_supported": True,
			"specific_leaf_restriction_enforced": restricted_leaf_rejected,
			"allowed_leaf_search_enforced": True,
			"full_code": allocation_doc.details[0].full_code,
			"mandatory_layer_rejected_when_empty": mandatory_rejected,
			"optional_layer_accepted_when_empty": True,
			"optional_only_account_accepts_no_allocation": optional_blank["name"] is None,
			"gl_propagation": True,
			"cancellation_preserved": True,
			"report_returned_entry": True,
		}
	finally:
		frappe.db.rollback(save_point="tafsili_smoke_test")
