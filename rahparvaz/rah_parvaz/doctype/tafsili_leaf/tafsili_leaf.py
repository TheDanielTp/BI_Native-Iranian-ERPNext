import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from rahparvaz.tafsili import numbering
from rahparvaz.tafsili.leaves import leaf_text
from rahparvaz.tafsili.registry import master_info
from rahparvaz.tafsili.text import title_key
from rahparvaz.tafsili.utils import clean_code

SAVEPOINT = "tafsili_leaf_code"


class TafsiliLeaf(Document):
	"""A Tafsili account. Its code is unique inside its group; the displayed code is group/leaf.

	The code is typed, or (Auto number groups) allocated on insert as the next number after the group's highest.
	"""

	def validate(self):
		self.leaf_title = (self.leaf_title or "").strip()
		if not self.leaf_title:
			frappe.throw(_("Leaf Title is required."))
		self.title_key = title_key(self.leaf_title)
		group = frappe.db.get_value(
			"Tafsili Group",
			self.tafsili_group,
			["company", "disabled", "code_mode", "code_start", "code_width"],
			as_dict=True,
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
				frappe.throw(
					_(
						"A Tafsili account that postings or account setups use cannot move to another group or company."
					)
				)
		if self.disabled and (not before or not before.disabled):
			self.check_not_a_default()
		self.set_code(group, before)
		self.validate_references(before)

	def set_code(self, group, before):
		self.leaf_code = (self.leaf_code or "").strip()
		self.flags.auto_code = False
		if not self.leaf_code:
			if before:
				frappe.throw(_("Leaf Code is required."))
			if group.code_mode == "Manual":
				frappe.throw(
					_("Leaf Code is required: this group does not number its accounts automatically.")
				)
			number = numbering.next_number(self.tafsili_group, group.code_start)
			self.leaf_code = numbering.format_code(number, group.code_width)
			self.code_number = number
			self.flags.auto_code = True
			self.flags.code_width = cint(group.code_width)
			return
		self.leaf_code = clean_code(self.leaf_code, "Leaf Code")
		self.code_number = numbering.to_number(self.leaf_code)
		if frappe.db.exists(
			"Tafsili Leaf",
			{
				"tafsili_group": self.tafsili_group,
				"code_number": self.code_number,
				"name": ("!=", self.name or ""),
			},
		):
			frappe.throw(
				_("Leaf Code must be unique within its Tafsili Group (01 and 1 are the same number).")
			)

	def on_update(self):
		_forget_caches()

	def on_trash(self):
		_forget_caches()

	def check_not_a_default(self):
		"""A leaf that a layer names as its default cannot be switched off underneath that setup."""
		account = frappe.db.get_value(
			"Account Tafsili Layer", {"default_leaf": self.name, "parenttype": "Account"}, "parent"
		)
		if account:
			frappe.throw(
				_("This Tafsili account is the default leaf of a layer of account {0}.").format(account)
			)

	def db_insert(self, *args, **kwargs):
		"""Insert; when the allocated number was taken meanwhile, try the next ones (no locks, see numbering)."""
		if not self.flags.auto_code:
			return super().db_insert(*args, **kwargs)
		number = cint(self.code_number)
		for _attempt in range(numbering.MAX_ATTEMPTS):
			frappe.db.savepoint(SAVEPOINT)
			try:
				super().db_insert(*args, **kwargs)
				frappe.db.release_savepoint(SAVEPOINT)
				return
			except frappe.UniqueValidationError:
				frappe.db.rollback(save_point=SAVEPOINT)
				frappe.clear_last_message()
				number += 1
				self.code_number = number
				self.leaf_code = numbering.format_code(number, self.flags.code_width)
		frappe.throw(_("Could not allocate a free leaf code in this group; try again."))

	def validate_references(self, before):
		seen = set()
		masters = {
			row.master_doctype: row
			for row in frappe.get_all(
				"Tafsili Group Master",
				filters={"parent": self.tafsili_group, "parenttype": "Tafsili Group"},
				fields=["master_doctype"],
				limit_page_length=0,
			)
		}
		old = {
			(row.reference_doctype, row.reference_name)
			for row in (before.get("references") if before else None) or []
		}
		for row in self.get("references") or []:
			row.tafsili_group = self.tafsili_group
			key = (row.reference_doctype, row.reference_name)
			if key in seen:
				frappe.throw(_("Row {0}: the master is listed twice.").format(row.idx))
			seen.add(key)
			if row.reference_doctype not in masters:
				frappe.throw(
					_(
						"Row {0}: group {1} is not set up for {2} records. Add {2} to the group's connectable masters first."
					).format(row.idx, self.tafsili_group, row.reference_doctype)
				)
			if not frappe.db.exists(row.reference_doctype, row.reference_name):
				frappe.throw(
					_("Row {0}: {1} {2} does not exist.").format(
						row.idx, row.reference_doctype, row.reference_name
					)
				)
			if key not in old:
				self.check_eligible(row)
			other = frappe.db.get_value(
				"Tafsili Leaf Reference",
				{
					"tafsili_group": self.tafsili_group,
					"reference_doctype": row.reference_doctype,
					"reference_name": row.reference_name,
					"parent": ("!=", self.name or ""),
					"parenttype": "Tafsili Leaf",
				},
				"parent",
			)
			if other:
				frappe.throw(
					_("Row {0}: {1} {2} already belongs to the Tafsili account {3}.").format(
						row.idx, _(row.reference_doctype), row.reference_name, leaf_text(other)
					)
				)

	def check_eligible(self, row):
		"""A new connection must be to a record that can be posted to, in this company."""
		info = master_info(row.reference_doctype)
		meta = frappe.get_meta(row.reference_doctype)
		company_field = info["company_field"]
		if company_field and meta.has_field(company_field):
			company = frappe.db.get_value(row.reference_doctype, row.reference_name, company_field)
			if company and company != self.company:
				frappe.throw(
					_("Row {0}: {1} {2} belongs to company {3}, not {4}.").format(
						row.idx, row.reference_doctype, row.reference_name, company, self.company
					)
				)
		for field, wanted in info["eligible"].items():
			if (
				meta.has_field(field)
				and cint(frappe.db.get_value(row.reference_doctype, row.reference_name, field)) != wanted
			):
				frappe.throw(
					_("Row {0}: {1} {2} cannot be connected ({3}).").format(
						row.idx, row.reference_doctype, row.reference_name, _(meta.get_label(field))
					)
				)


def on_doctype_update():
	frappe.db.add_unique(
		"Tafsili Leaf", ["tafsili_group", "code_number"], constraint_name="unique_tafsili_leaf_code"
	)
	# A word inside a title, found without scanning the leaves (the search uses it in a group above 20,000).
	frappe.db.sql_ddl(
		"alter table `tabTafsili Leaf` add fulltext index if not exists tafsili_leaf_title_ft (title_key)"
	)


def _forget_caches():
	"""The request's cached view of leaves and connections is stale once one changes (bulk jobs, tests)."""
	from rahparvaz.tafsili.layers import clear_cache

	clear_cache()
