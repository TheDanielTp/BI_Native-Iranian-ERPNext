"""Make the app's custom fields and property setters its own (module "Rah Parvaz").

Earlier versions created them from migrate hooks without a module, so they could not be exported and would stay behind if
the app were uninstalled. Only the rows the app defines change, matched by doctype and fieldname (and property); the fields
and setters of ERPNext, HRMS and the site's own customizations keep theirs. Nothing else in a row changes. Idempotent.
"""

import frappe

from rahparvaz.setup import MODULE, accounting_schema, custom_fields

# Still on the site from earlier versions of the app: the anchor of the Tafsili layer tables on Account.
LEFTOVER_FIELDS = {"Account": ("tafsili_rules_section",)}
PROPERTIES = (
	("Journal Entry", "voucher_type", "options"),
	("Journal Entry", "accounts", "reqd"),
	("User", "desk_theme", "options"),
	("Account", None, "title_field"),
	("Account", None, "show_title_field_in_link"),
)
# Money widths set on the memorandum tables before their JSON set the same width.
MEMORANDUM_MONEY = {
	"Journal Entry Memorandum Account": ("credit", "debit"),
	"Memorandum Ledger Entry": ("credit", "debit"),
}


def execute():
	fields = {
		doctype: [field["fieldname"] for field in rows]
		for doctype, rows in custom_fields.definitions().items()
	}
	for doctype, names in LEFTOVER_FIELDS.items():
		fields.setdefault(doctype, []).extend(names)
	for doctype, names in fields.items():
		frappe.db.sql(
			"""update `tabCustom Field` set module = %s
			where dt = %s and fieldname in %s and ifnull(module, '') = ''""",
			(MODULE, doctype, tuple(names)),
		)

	for doctype, fieldname, prop in PROPERTIES:
		frappe.db.sql(
			f"""update `tabProperty Setter` set module = %s
			where doc_type = %s and property = %s and {"field_name = %s" if fieldname else "ifnull(field_name, '') = ''"}
			and ifnull(module, '') = ''""",  # nosec B608 - a fixed condition
			(MODULE, doctype, prop, fieldname) if fieldname else (MODULE, doctype, prop),
		)

	money = {
		doctype: accounting_schema.money_fields(doctype)
		for doctype in accounting_schema.DOCTYPES
		if frappe.db.exists("DocType", doctype)
	}
	money.update(MEMORANDUM_MONEY)
	for doctype, names in money.items():
		if names:
			frappe.db.sql(
				"""update `tabProperty Setter` set module = %s
				where doc_type = %s and property = 'length' and field_name in %s and ifnull(module, '') = ''""",
				(MODULE, doctype, tuple(names)),
			)
