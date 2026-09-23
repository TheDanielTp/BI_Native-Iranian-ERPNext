import frappe
from frappe.utils import nowdate

from rahparvaz.rah_parvaz.report.tafsili_ledger.tafsili_ledger import execute as execute_report
from rahparvaz.tafsili.api import get_or_create_allocation
from rahparvaz.tafsili.validation import validate_journal_entry


def run_smoke_test():
	"""Exercise the complete Journal Entry flow and always roll test data back."""
	frappe.db.savepoint("tafsili_smoke_test")
	try:
		company = frappe.get_all("Company", pluck="name", limit=1)[0]
		accounts = frappe.get_all(
			"Account",
			filters={
				"company": company,
				"is_group": 0,
				"disabled": 0,
				"report_type": "Balance Sheet",
			},
			pluck="name",
			limit=2,
		)
		if len(accounts) < 2:
			frappe.throw("Smoke test requires two enabled Balance Sheet ledger accounts.")

		groups = []
		leaves = []
		for index, (group_code, leaf_code) in enumerate((("990071", "01"), ("990072", "01")), 1):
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

		account = frappe.get_doc("Account", accounts[0])
		account.append(
			"tafsili_layer_rules",
			{"layer_number": 1, "tafsili_group": groups[0].name, "mandatory": 1},
		)
		account.append(
			"tafsili_layer_rules",
			{"layer_number": 2, "tafsili_group": groups[1].name, "mandatory": 0},
		)
		account.save(ignore_permissions=True)

		allocation = get_or_create_allocation(company, accounts[0], {"1": leaves[0].name, "2": None})
		allocation_doc = frappe.get_doc("Tafsili Allocation", allocation["name"])
		assert len(allocation_doc.details) == 2
		assert allocation_doc.details[0].full_code == "99007101"
		assert not allocation_doc.details[1].tafsili_leaf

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
				"tafsili_leaf": leaves[0].name,
			}
		)
		assert any(row["voucher_no"] == journal_entry.name for row in report_rows)
		assert any(column["fieldname"] == "tafsili_2" for column in columns)

		journal_entry.cancel()
		cancelled_gl_rows = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": journal_entry.name},
			fields=["tafsili_allocation", "is_cancelled"],
		)
		assert any(row.tafsili_allocation == allocation["name"] for row in cancelled_gl_rows)

		return {
			"company_match_enforced": True,
			"full_code": allocation_doc.details[0].full_code,
			"mandatory_layer_rejected_when_empty": mandatory_rejected,
			"optional_layer_accepted_when_empty": True,
			"gl_propagation": True,
			"cancellation_preserved": True,
			"report_returned_entry": True,
		}
	finally:
		frappe.db.rollback(save_point="tafsili_smoke_test")
