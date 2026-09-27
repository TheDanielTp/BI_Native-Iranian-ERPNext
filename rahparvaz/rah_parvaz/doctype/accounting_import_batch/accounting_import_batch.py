import frappe
from frappe import _
from frappe.model.document import Document


class AccountingImportBatch(Document):
	def validate(self):
		self.target_company_name = (self.target_company_name or "").strip()
		if not self.target_company_name:
			frappe.throw(_("Target Company Name is required."))

		if not self.is_new():
			previous = self.get_doc_before_save()
			if previous and previous.source_sha256 and self.source_sha256 != previous.source_sha256:
				frappe.throw(_("The source checksum of an Accounting Import Batch is immutable."))
			if previous and previous.source_file and self.source_file != previous.source_file:
				frappe.throw(_("The source file of an analyzed Accounting Import Batch is immutable."))

	def on_trash(self):
		if self.status in ("Importing", "Masters Imported", "Completed"):
			frappe.throw(_("An importing or completed Accounting Import Batch cannot be deleted."))
