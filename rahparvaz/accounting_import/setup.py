import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def create_import_custom_fields():
	create_custom_fields(
		{
			"Accounting Import Batch": [
				{
					"fieldname": "source_amount_scale",
					"label": "Source Amount to Rial Multiplier",
					"fieldtype": "Int",
					"default": "1",
					"insert_after": "target_currency",
					"read_only": 1,
				},
			],
			"Journal Entry": [
				{
					"fieldname": "accounting_import_section",
					"label": "Accounting Import Source",
					"fieldtype": "Section Break",
					"insert_after": "user_remark",
					"collapsible": 1,
				},
				{
					"fieldname": "accounting_import_batch",
					"label": "Accounting Import Batch",
					"fieldtype": "Link",
					"options": "Accounting Import Batch",
					"insert_after": "accounting_import_section",
					"read_only": 1,
					"in_standard_filter": 1,
				},
				{
					"fieldname": "accounting_import_source_key",
					"label": "Source Voucher Key",
					"fieldtype": "Data",
					"insert_after": "accounting_import_batch",
					"read_only": 1,
				},
				{
					"fieldname": "accounting_import_fingerprint",
					"label": "Import Fingerprint",
					"fieldtype": "Data",
					"insert_after": "accounting_import_source_key",
					"read_only": 1,
					"hidden": 1,
					"unique": 1,
				},
				{
					"fieldname": "accounting_import_voucher_number",
					"label": "Source Voucher Number",
					"fieldtype": "Data",
					"insert_after": "accounting_import_fingerprint",
					"read_only": 1,
					"in_standard_filter": 1,
				},
				{
					"fieldname": "accounting_import_fiscal_year",
					"label": "Source Fiscal Year",
					"fieldtype": "Data",
					"insert_after": "accounting_import_voucher_number",
					"read_only": 1,
					"in_standard_filter": 1,
				},
				{
					"fieldname": "accounting_import_source_kind",
					"label": "Source Voucher Kind",
					"fieldtype": "Data",
					"insert_after": "accounting_import_fiscal_year",
					"read_only": 1,
				},
			],
			"Journal Entry Account": [
				{
					"fieldname": "accounting_import_source_line_key",
					"label": "Source Voucher Line Key",
					"fieldtype": "Data",
					"insert_after": "user_remark",
					"read_only": 1,
				},
			],
		},
		update=True,
	)
	frappe.clear_cache(doctype="Journal Entry")
	frappe.clear_cache(doctype="Journal Entry Account")
