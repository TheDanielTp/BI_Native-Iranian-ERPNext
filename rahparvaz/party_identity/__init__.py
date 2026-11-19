"""Party identity (track T2): the national code, legal id, economic code, registration and postal code of customers, suppliers,
employees and shareholders, validated by their own rules and checked for completeness and duplicates.

The fields are custom fields on the parties (``rahparvaz.setup.custom_fields.identity``).
"""

# The parties that carry the identity: doctype -> (the field the section follows, an alternative title field).
PARTIES = {
	"Customer": ("tax_id", "customer_name"),
	"Supplier": ("tax_id", "supplier_name"),
	"Employee": ("employee_name", None),
	"Shareholder": ("title", None),
}
# (fieldname, fieldtype, label, options), in the order of the section.
FIELDS = (
	("ir_person_type", "Select", "Identity Type", "Iranian Individual\nLegal Entity\nForeign National"),
	("ir_national_code", "Data", "National Code", None),
	("ir_legal_id", "Data", "Legal Entity ID", None),
	("ir_economic_code", "Data", "Economic Code", None),
	("ir_registration_number", "Data", "Registration Number", None),
	("ir_postal_code", "Data", "Postal Code", None),
)
# Fields an employee does not get: an employee is an individual.
LEGAL_ENTITY_ONLY = ("ir_legal_id", "ir_economic_code", "ir_registration_number")
# Fields looked up by value (duplicates, the person card).
INDEXED = ("ir_national_code", "ir_legal_id", "ir_economic_code", "ir_postal_code")
