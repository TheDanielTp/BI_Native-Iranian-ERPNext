import hashlib

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from rahparvaz.tafsili.utils import clean_code

CODE_MODES = ("Auto number", "Manual")


class TafsiliGroup(Document):
	"""A group of Tafsili accounts. The company decides its type, its masters and how its codes are made."""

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
		self.validate_numbering()
		self.set_type(before)
		self.validate_masters(before)

	def on_update(self):
		from rahparvaz.tafsili.layers import clear_cache

		clear_cache()

	def validate_numbering(self):
		self.code_mode = self.code_mode or "Auto number"
		if self.code_mode not in CODE_MODES:
			frappe.throw(_("Unknown leaf code mode {0}.").format(self.code_mode))
		self.code_start = cint(self.code_start) or 1
		self.code_width = cint(self.code_width)
		if self.code_start < 1:
			frappe.throw(_("The first leaf number must be 1 or more."))
		if not 0 <= self.code_width <= 15:
			frappe.throw(_("The leaf code width must be between 0 and 15."))

	def set_type(self, before):
		"""The type is a label and a template: a new group copies the type's masters, nothing is forced after."""
		if not self.tafsili_type:
			from rahparvaz.tafsili.type_templates import general_type

			self.tafsili_type = general_type()
		if before or self.flags.keep_masters or self.get("masters"):
			return
		for row in frappe.get_all(
			"Tafsili Type Master",
			filters={"parent": self.tafsili_type, "parenttype": "Tafsili Type"},
			fields=["master_doctype"],
			order_by="idx",
			limit_page_length=0,
		):
			self.append(
				"masters",
				{
					"master_doctype": row.master_doctype,
					"default_for_company": 0
					if self.disabled or default_group(self.company, row.master_doctype)
					else 1,
					"title_follows": 1,
					"voucher_behavior": "Fill and check",
				},
			)

	def validate_masters(self, before):
		seen = set()
		for row in self.get("masters") or []:
			if not frappe.db.exists("DocType", row.master_doctype):
				frappe.throw(_("Row {0}: {1} is not a document type.").format(row.idx, row.master_doctype))
			if row.master_doctype in seen:
				frappe.throw(_("Row {0}: {1} is listed twice.").format(row.idx, row.master_doctype))
			seen.add(row.master_doctype)
			row.voucher_behavior = row.voucher_behavior or "Fill and check"
			if self.disabled and cint(row.default_for_company):
				row.default_for_company = 0
				frappe.msgprint(
					_("{0} is disabled, so it is no longer the default group for {1}.").format(
						self.group_title, row.master_doctype
					),
					alert=True,
				)
			if cint(row.default_for_company):
				other = default_group(self.company, row.master_doctype, exclude=self.name)
				if other:
					frappe.throw(
						_(
							"Row {0}: group {1} is already the default group for {2} in this company. "
							"Untick it there first."
						).format(row.idx, other, row.master_doctype)
					)
				row.default_key = default_key(self.company, row.master_doctype)
			else:
				row.default_key = None
		if before:
			gone = {row.master_doctype for row in before.get("masters") or []} - seen
			for doctype in sorted(gone):
				if frappe.db.exists(
					"Tafsili Leaf Reference", {"tafsili_group": self.name, "reference_doctype": doctype}
				):
					frappe.throw(
						_(
							"{0} cannot be taken out of the group: Tafsili accounts of the group are connected to {0} records."
						).format(doctype)
					)


def default_key(company, master_doctype):
	"""The value that makes 'one default group per company and master type' a unique key."""
	return hashlib.sha1(f"{company}\x00{master_doctype}".encode()).hexdigest()


def default_group(company, master_doctype, exclude=None):
	"""The group that is the default for a master type in a company, if any."""
	return frappe.db.get_value(
		"Tafsili Group Master",
		{"default_key": default_key(company, master_doctype), "parent": ("!=", exclude or "")},
		"parent",
	)


def on_doctype_update():
	frappe.db.add_unique(
		"Tafsili Group", ["company", "group_code"], constraint_name="unique_tafsili_group_code"
	)
