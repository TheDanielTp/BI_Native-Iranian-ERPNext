import frappe
from frappe.model.document import Document


class VoucherRegisterEntry(Document):
	"""One voucher's place in the company's register: its number in the fiscal year, its status, what it corrects."""


def on_doctype_update():
	"""A voucher has one entry; a number belongs to one voucher of the company's fiscal year."""
	frappe.db.add_unique(
		"Voucher Register Entry", ["voucher_type", "voucher_no"], constraint_name="vre_voucher"
	)
	frappe.db.add_unique(
		"Voucher Register Entry", ["company", "fiscal_year", "register_number"], constraint_name="vre_number"
	)
	frappe.db.add_index("Voucher Register Entry", ["company", "posting_date"], index_name="vre_company_date")
	# Every GL row asks whether its fiscal year is closed (register.status.refuse_closed_year).
	frappe.db.add_index(
		"Voucher Register Entry", ["company", "fiscal_year", "status"], index_name="vre_company_year_status"
	)
