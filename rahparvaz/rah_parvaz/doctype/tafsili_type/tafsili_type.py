import frappe
from frappe import _
from frappe.model.document import Document


class TafsiliType(Document):
	"""A template of Tafsili groups: which masters a group made from it can be connected to."""

	def validate(self):
		self.type_name = (self.type_name or "").strip()
		if not self.type_name:
			frappe.throw(_("Type Name is required."))
		seen = set()
		for row in self.get("masters") or []:
			if row.master_doctype in seen:
				frappe.throw(_("Row {0}: {1} is listed twice.").format(row.idx, row.master_doctype))
			seen.add(row.master_doctype)
			if not frappe.db.exists("DocType", row.master_doctype):
				frappe.throw(_("Row {0}: {1} is not a document type.").format(row.idx, row.master_doctype))
		before = self.get_doc_before_save()
		if before and (before.type_key or None) != (self.type_key or None):
			frappe.throw(_("The key of a shipped type cannot change."))

	def on_trash(self):
		if self.is_system:
			frappe.throw(_("A shipped Tafsili type cannot be deleted; disable it instead."))
		if frappe.db.exists("Tafsili Group", {"tafsili_type": self.name}):
			frappe.throw(_("Groups use this Tafsili type; change them first."))
