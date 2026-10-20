import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.tafsili.utils import clean_code


class TafsiliLeaf(Document):
	"""A Tafsili account. Its code is unique inside its group; the displayed code is group/leaf."""

	def validate(self):
		self.leaf_code = clean_code(self.leaf_code, "Leaf Code")
		self.leaf_title = (self.leaf_title or "").strip()
		if not self.leaf_title:
			frappe.throw(_("Leaf Title is required."))
		group = frappe.db.get_value(
			"Tafsili Group", self.tafsili_group, ["company", "disabled", "master_doctype"], as_dict=True
		)
		if not group:
			frappe.throw(_("Tafsili Group does not exist."))
		if group.company != self.company:
			frappe.throw(_("Tafsili Group must belong to the same company."))
		before = self.get_doc_before_save()
		if (not before or before.tafsili_group != self.tafsili_group) and group.disabled:
			frappe.throw(_("Disabled Tafsili Group cannot be used."))
		if before and (before.tafsili_group != self.tafsili_group or before.company != self.company):
			from rahparvaz.tafsili.layers import leaf_in_use

			if leaf_in_use(self.name):
				frappe.throw(_("A Tafsili account that postings or account setups use cannot move to another group or company."))
		if frappe.db.exists(
			"Tafsili Leaf",
			{"tafsili_group": self.tafsili_group, "leaf_code": self.leaf_code, "name": ("!=", self.name)},
		):
			frappe.throw(_("Leaf Code must be unique within its Tafsili Group."))
		self.validate_references(group)

	def validate_references(self, group):
		seen = set()
		for row in self.get("references") or []:
			key = (row.reference_doctype, row.reference_name)
			if key in seen:
				frappe.throw(_("Row {0}: the master is listed twice.").format(row.idx))
			seen.add(key)
			if group.master_doctype and row.reference_doctype != group.master_doctype:
				frappe.throw(
					_("Row {0}: this group takes {1} masters only.").format(row.idx, group.master_doctype)
				)
			if not frappe.db.exists(row.reference_doctype, row.reference_name):
				frappe.throw(_("Row {0}: {1} {2} does not exist.").format(row.idx, row.reference_doctype, row.reference_name))
			other = frappe.db.sql(
				"""select leaf.name from `tabTafsili Leaf Reference` ref
				inner join `tabTafsili Leaf` leaf on leaf.name = ref.parent
				where leaf.tafsili_group = %s and ref.reference_doctype = %s and ref.reference_name = %s
					and leaf.name != %s limit 1""",
				(self.tafsili_group, row.reference_doctype, row.reference_name, self.name or ""),
			)
			if other:
				frappe.throw(
					_("Row {0}: {1} {2} already belongs to the Tafsili account {3}.").format(
						row.idx, row.reference_doctype, row.reference_name, other[0][0]
					)
				)
