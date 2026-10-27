"""The ``cheque`` field the ledger stage reads: a Journal Entry row or a Payment Entry that names a cheque derives the cheque's
Tafsili account like any other master."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def ensure_cheque_fields():
	create_custom_fields(
		{
			"Journal Entry Account": [
				{
					"fieldname": "cheque",
					"label": "Cheque",
					"fieldtype": "Link",
					"options": "Cheque",
					"insert_after": "bank_account",
					"no_copy": 1,
					"read_only": 1,
					"search_index": 1,
				}
			],
			"Payment Entry": [
				{
					"fieldname": "cheque",
					"label": "Cheque",
					"fieldtype": "Link",
					"options": "Cheque",
					"insert_after": "reference_date",
					"no_copy": 1,
					"read_only": 1,
				}
			],
		},
		update=True,
	)
