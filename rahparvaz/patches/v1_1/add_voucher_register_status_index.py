"""The (company, fiscal_year, status) index of Voucher Register Entry, which every GL row uses to ask whether its fiscal year
is closed (register.status.refuse_closed_year).

A new site gets it from the DocType's on_doctype_update. An existing site runs that only when the DocType file changes, so
this patch runs it once. It only adds what is missing; no data changes.
"""

from rahparvaz.rah_parvaz.doctype.voucher_register_entry.voucher_register_entry import on_doctype_update


def execute():
	on_doctype_update()
