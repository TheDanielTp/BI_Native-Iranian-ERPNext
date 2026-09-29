import hashlib

import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.tafsili.validation import validate_account


class MemorandumAccount(Document):
	def autoname(self):
		self.name = "MEM-" + hashlib.sha256(
			f"{self.company}\x1f{self.account_code}".encode()
		).hexdigest()[:20].upper()

	def validate(self):
		self.account_code = (self.account_code or "").strip()
		self.account_name = (self.account_name or "").strip()
		previous = self.get_doc_before_save()
		if previous and self.company != previous.company:
			frappe.throw(_("A memorandum account cannot be moved to another company."))
		if not self.account_code or not self.account_name:
			frappe.throw(_("Account code and name are required."))
		if frappe.db.exists(
			"Memorandum Account",
			{"company": self.company, "account_code": self.account_code, "name": ["!=", self.name or ""]},
		):
			frappe.throw(_("Memorandum account code must be unique within its company."))
		if self.parent_memorandum_account:
			parent = frappe.db.get_value(
				"Memorandum Account", self.parent_memorandum_account,
				["company", "is_group", "disabled", "parent_memorandum_account"], as_dict=True,
			)
			if not parent or parent.company != self.company or not parent.is_group or parent.disabled:
				frappe.throw(_("Parent must be a group memorandum account in the same company."))
			ancestor = self.parent_memorandum_account
			while ancestor:
				if ancestor == self.name:
					frappe.throw(_("Memorandum account hierarchy cannot contain a cycle."))
				ancestor = frappe.db.get_value("Memorandum Account", ancestor, "parent_memorandum_account")
		if self.is_group and frappe.db.exists(
			"Memorandum Voucher Line", {"memorandum_account": self.name}
		):
			frappe.throw(_("An account with memorandum postings cannot become a group."))
		validate_account(self)

	def on_trash(self):
		if frappe.db.exists("Memorandum Voucher Line", {"memorandum_account": self.name}):
			frappe.throw(_("An account with memorandum postings cannot be deleted."))
		if frappe.db.exists("Memorandum Account", {"parent_memorandum_account": self.name}):
			frappe.throw(_("Delete child memorandum accounts first."))
