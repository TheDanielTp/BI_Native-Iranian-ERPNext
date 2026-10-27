"""The identity fields on the parties (custom fields, created after migrate)."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

PARTIES = {
	"Customer": ("tax_id", "customer_name"),
	"Supplier": ("tax_id", "supplier_name"),
	"Employee": ("employee_name", None),
	"Shareholder": ("title", None),
}
FIELDS = (
	("ir_person_type", "Select", "Identity Type", "Iranian Individual\nLegal Entity\nForeign National"),
	("ir_national_code", "Data", "National Code", None),
	("ir_legal_id", "Data", "Legal Entity ID", None),
	("ir_economic_code", "Data", "Economic Code", None),
	("ir_registration_number", "Data", "Registration Number", None),
	("ir_postal_code", "Data", "Postal Code", None),
)


def ensure_identity_fields():
	fields = {}
	for doctype, (anchor, _alt) in PARTIES.items():
		rows = [
			{
				"fieldname": "ir_identity_section",
				"label": "Iranian Identity",
				"fieldtype": "Section Break",
				"insert_after": anchor,
				"collapsible": 1,
			}
		]
		previous = "ir_identity_section"
		for fieldname, fieldtype, label, options in FIELDS:
			if doctype == "Employee" and fieldname in (
				"ir_legal_id",
				"ir_economic_code",
				"ir_registration_number",
			):
				continue  # an employee is an individual
			row = {
				"fieldname": fieldname,
				"label": label,
				"fieldtype": fieldtype,
				"insert_after": previous,
				"no_copy": 1,
			}
			if options:
				row["options"] = options
			if fieldname in ("ir_national_code", "ir_legal_id", "ir_economic_code", "ir_postal_code"):
				row["search_index"] = 1
			rows.append(row)
			previous = fieldname
		fields[doctype] = rows
	create_custom_fields(fields, update=True)
