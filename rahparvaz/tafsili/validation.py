"""Document hooks of the layered Tafsili rules.

The work is done in ``stages`` (completion at the voucher, at the GL Entry, and the authoritative check). The names
here are kept because other modules and the hooks refer to them.
"""

from rahparvaz.tafsili import stages


def validate_journal_entry(doc, method=None):
	stages.complete_voucher(doc)


def validate_sales_invoice(doc, method=None):
	stages.complete_voucher(doc)


def validate_purchase_invoice(doc, method=None):
	stages.complete_voucher(doc)


def validate_gl_entry(doc, method=None):
	stages.validate_gl_entry(doc)
