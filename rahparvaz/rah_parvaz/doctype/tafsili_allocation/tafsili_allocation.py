import hashlib

import frappe
from frappe import _
from frappe.model.document import Document


class TafsiliAllocation(Document):
	def autoname(self):
		self.set_fingerprint_and_title()
		self.name = f"TAF-{self.fingerprint[:16].upper()}"

	def validate(self):
		self.set_fingerprint_and_title()
		if bool(self.account) == bool(self.memorandum_account):
			frappe.throw(_("Select exactly one financial or memorandum account."))
		self.validate_against(
			self.company,
			self.account or self.memorandum_account,
			account_doctype="Account" if self.account else "Memorandum Account",
		)

	def set_fingerprint_and_title(self):
		# Keep the original fingerprint for existing financial allocations.
		parts = ([self.company or "", self.account] if self.account else [self.company or "", "Memorandum Account", self.memorandum_account or ""])
		titles = []
		for row in sorted(self.details or [], key=lambda item: item.layer_number or 0):
			parts.extend([str(row.layer_number), row.tafsili_group or "", row.tafsili_leaf or ""])
			if row.tafsili_leaf:
				titles.append(f"{row.full_code} {row.leaf_title}")
		self.fingerprint = hashlib.sha256("\x1f".join(parts).encode()).hexdigest()
		self.display_title = " | ".join(titles) or _("No Tafsili selection")

	def validate_against(self, company, account, rules=None, account_doctype="Account"):
		from rahparvaz.tafsili.validation import get_account_rules, is_leaf_allowed

		selected_account = self.account if account_doctype == "Account" else self.memorandum_account
		if self.company != company or selected_account != account:
			frappe.throw(_("Tafsili Allocation does not match the company and account."))
		rules = rules if rules is not None else get_account_rules(account, account_doctype)
		details = {row.layer_number: row for row in self.details}
		if len(details) != len(self.details):
			frappe.throw(_("A Tafsili layer cannot be repeated."))
		if set(details) != {layer.layer_number for layer in rules}:
			frappe.throw(_("Tafsili Allocation does not match the current account layer rules."))

		for layer in rules:
			detail = details[layer.layer_number]
			if layer.mandatory and not detail.tafsili_leaf:
				frappe.throw(_("Tafsili layer {0} is mandatory.").format(layer.layer_number))
			if not detail.tafsili_leaf:
				continue

			leaf = frappe.db.get_value(
				"Tafsili Leaf",
				detail.tafsili_leaf,
				["company", "tafsili_group", "disabled"],
				as_dict=True,
			)
			if not leaf or leaf.disabled or leaf.company != company:
				frappe.throw(_("Tafsili Leaf is invalid for layer {0}.").format(layer.layer_number))
			if detail.tafsili_group != leaf.tafsili_group:
				frappe.throw(_("Tafsili Group does not match the selected leaf on layer {0}.").format(layer.layer_number))
			group = frappe.db.get_value(
				"Tafsili Group", leaf.tafsili_group, ["company", "disabled"], as_dict=True
			)
			if not group or group.company != company or group.disabled:
				frappe.throw(_("Tafsili Group is invalid for layer {0}.").format(layer.layer_number))
			if not is_leaf_allowed(layer, detail.tafsili_leaf, leaf.tafsili_group):
				frappe.throw(
					_("Tafsili Leaf is not an allowed target for layer {0}.").format(layer.layer_number)
				)
