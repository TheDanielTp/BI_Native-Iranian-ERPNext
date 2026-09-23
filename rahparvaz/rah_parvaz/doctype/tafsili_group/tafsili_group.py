import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.tafsili.utils import clean_code


class TafsiliGroup(Document):
	def autoname(self):
		self.group_code = clean_code(self.group_code, "Group Code")
		self.name = f"{self.company}::{self.group_code}"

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
