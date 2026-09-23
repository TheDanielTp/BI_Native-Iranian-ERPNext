import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.tafsili.utils import clean_code, make_full_code


class TafsiliLeaf(Document):
	def autoname(self):
		self.set_codes()
		self.name = f"{self.company}::{self.full_code}"

	def validate(self):
		self.set_codes()
		self.leaf_title = (self.leaf_title or "").strip()
		if not self.leaf_title:
			frappe.throw(_("Leaf Title is required."))
		duplicate = frappe.db.exists(
			"Tafsili Leaf",
			{
				"company": self.company,
				"tafsili_group": self.tafsili_group,
				"leaf_code": self.leaf_code,
				"name": ("!=", self.name),
			},
		)
		if duplicate:
			frappe.throw(_("Leaf Code must be unique within its Tafsili Group."))
		duplicate_full_code = frappe.db.exists(
			"Tafsili Leaf",
			{"company": self.company, "full_code": self.full_code, "name": ("!=", self.name)},
		)
		if duplicate_full_code:
			frappe.throw(_("Full Code must be unique within the company."))

	def set_codes(self):
		self.leaf_code = clean_code(self.leaf_code, "Leaf Code")
		group = frappe.db.get_value(
			"Tafsili Group", self.tafsili_group, ["company", "group_code", "disabled"], as_dict=True
		)
		if not group:
			frappe.throw(_("Tafsili Group does not exist."))
		if group.disabled:
			frappe.throw(_("Disabled Tafsili Group cannot be used."))
		if group.company != self.company:
			frappe.throw(_("Tafsili Group must belong to the same company."))
		self.group_code = group.group_code
		self.full_code = make_full_code(group.group_code, self.leaf_code)
