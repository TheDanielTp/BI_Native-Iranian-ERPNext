"""Give already-imported opening, closing and account-closing vouchers their document kind."""

import frappe

from rahparvaz.accounting.document_kinds import reclassify_journal_entry
from rahparvaz.accounting_import.source_kinds import FUND_SQL_SOURCE_KINDS, VERESK_SOURCE_KINDS
from rahparvaz.setup.property_setters import ensure_voucher_types


def execute():
	ensure_voucher_types()
	if not frappe.get_meta("Journal Entry").has_field("accounting_import_source_kind"):
		return
	for mapping in (VERESK_SOURCE_KINDS, FUND_SQL_SOURCE_KINDS):
		for source_kind, kind in mapping.items():
			names = frappe.get_all(
				"Journal Entry",
				filters={"accounting_import_source_kind": source_kind},
				pluck="name",
				limit_page_length=0,
			)
			for name in names:
				reclassify_journal_entry(name, kind, comment=False)
