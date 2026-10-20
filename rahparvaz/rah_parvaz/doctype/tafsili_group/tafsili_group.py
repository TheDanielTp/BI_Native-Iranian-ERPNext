import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.tafsili.utils import clean_code


class TafsiliGroup(Document):
	def validate(self):
		self.group_code = clean_code(self.group_code, "Group Code")
		self.group_title = (self.group_title or "").strip()
		if not self.group_title:
			frappe.throw(_("Group Title is required."))
		duplicate = frappe.db.exists(
			"Tafsili Group",
			{"company": self.company, "group_code": self.group_code, "name": ("!=", self.name)},
		)
		if duplicate:
			frappe.throw(_("Group Code must be unique within the company."))
		before = self.get_doc_before_save()
		if before and before.company != self.company:
			frappe.throw(_("The company of a Tafsili group cannot change."))
		if before and (before.master_doctype or None) != (self.master_doctype or None):
			if frappe.db.exists("Tafsili Leaf", {"tafsili_group": self.name}):
				frappe.throw(_("The master type of a group cannot change once it has Tafsili accounts."))
