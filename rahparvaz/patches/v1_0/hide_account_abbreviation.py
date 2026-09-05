"""Show clean account names (without the company abbreviation) across the desk.

Background
----------
Every ERPNext Account is stored under a name like "1 - دارایی‌های جاری - RP".
That full string is the document's primary key (referenced by every GL Entry,
Journal Entry, Invoice, Payment Entry, etc.) and the " - RP" suffix is what keeps
account names unique across companies — so it CANNOT be removed from the data,
especially with multi-company on the roadmap.

The `account_name` field, however, holds the clean value "دارایی‌های جاری" with
no abbreviation. Frappe can display a doctype's *title field* instead of its
docname in link fields, form titles and report link columns when
`show_title_field_in_link` is enabled. Pointing Account's title field at
`account_name` therefore hides the abbreviation everywhere those surfaces are
used, while leaving the underlying (abbreviated) name intact.

Note: the Chart of Accounts tree already labels nodes with `account_name`
(the account number is shown as a separate badge), so it is unaffected.

This patch is idempotent — `make_property_setter` updates the existing setter if
it is already present, so re-running does no harm.
"""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter


def execute():
	# Use the clean account name as the doctype's title field.
	make_property_setter(
		"Account", None, "title_field", "account_name", "Data", for_doctype=True
	)
	# Display that title (instead of the abbreviated docname) in link fields.
	make_property_setter(
		"Account", None, "show_title_field_in_link", "1", "Check", for_doctype=True
	)

	frappe.clear_cache(doctype="Account")
