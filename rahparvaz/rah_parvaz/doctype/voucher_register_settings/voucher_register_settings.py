import frappe
from frappe import _
from frappe.model.document import Document


class VoucherRegisterSettings(Document):
	def validate(self):
		companies = [row.company for row in self.companies]
		if repeated := next((company for company in companies if companies.count(company) > 1), None):
			frappe.throw(_("{0} has more than one row: keep one.").format(repeated))
