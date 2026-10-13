import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def after_migrate():
	create_memorandum_custom_fields()


def create_memorandum_custom_fields():
	"""The انتظامی flag on Account and the انتظامی section of the Journal Entry."""
	create_custom_fields(
		{
			"Account": [
				{
					"fieldname": "is_memorandum",
					"label": "Is Memorandum Account",
					"fieldtype": "Check",
					"default": "0",
					"insert_after": "is_group",
					"in_standard_filter": 1,
					"description": (
						"Memorandum (انتظامی) accounts hold guarantees and contingent items. "
						"They are never posted to the General Ledger and appear in no financial report."
					),
				},
			],
			"Journal Entry": [
				{
					"fieldname": "memorandum_section",
					"label": "Memorandum Accounts",
					"fieldtype": "Section Break",
					"insert_after": "accounts",
					"collapsible": 1,
					"collapsible_depends_on": "eval:doc.memorandum_accounts && doc.memorandum_accounts.length",
				},
				{
					"fieldname": "memorandum_accounts",
					"label": "Memorandum Accounts",
					"fieldtype": "Table",
					"options": "Journal Entry Memorandum Account",
					"insert_after": "memorandum_section",
				},
			],
		},
		update=True,
	)
	frappe.clear_cache(doctype="Account")
	frappe.clear_cache(doctype="Journal Entry")
