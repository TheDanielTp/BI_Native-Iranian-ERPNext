import frappe
from frappe.model.document import Document


class VoucherRegisterCounter(Document):
	"""The last register number given in a company's fiscal year; read with a row lock inside the posting transaction."""


def on_doctype_update():
	frappe.db.add_unique(
		"Voucher Register Counter", ["company", "fiscal_year"], constraint_name="vrc_company_year"
	)
