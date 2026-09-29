from decimal import Decimal

import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.tafsili.validation import get_account_rules


class MemorandumVoucher(Document):
	def validate(self):
		if not self.lines:
			frappe.throw(_("A memorandum voucher requires at least one line."))
		if self.import_batch and self.source_voucher_key and frappe.db.exists(
			"Memorandum Voucher",
			{
				"import_batch": self.import_batch,
				"source_voucher_key": self.source_voucher_key,
				"docstatus": ["<", 2],
				"name": ["!=", self.name or ""],
			},
		):
			frappe.throw(_("This imported source voucher already has an active memorandum voucher."))
		if self.source_journal_entry:
			journal = frappe.db.get_value(
				"Journal Entry", self.source_journal_entry, ["company", "posting_date"], as_dict=True
			)
			if not journal or journal.company != self.company or str(journal.posting_date) != str(self.posting_date):
				frappe.throw(_("Related Journal Entry must belong to the same company and date."))

		debit = Decimal("0")
		credit = Decimal("0")
		for row in self.lines:
			account = frappe.db.get_value(
				"Memorandum Account", row.memorandum_account,
				["company", "is_group", "disabled"], as_dict=True,
			)
			if not account or account.company != self.company or account.is_group or account.disabled:
				frappe.throw(_("Row {0}: select an active leaf memorandum account in this company.").format(row.idx))
			row_debit = Decimal(str(row.debit or 0))
			row_credit = Decimal(str(row.credit or 0))
			if row_debit < 0 or row_credit < 0 or (row_debit > 0) == (row_credit > 0):
				frappe.throw(_("Row {0}: enter a positive debit or credit, not both.").format(row.idx))
			debit += row_debit
			credit += row_credit
			rules = get_account_rules(row.memorandum_account, "Memorandum Account")
			if row.tafsili_allocation:
				if not rules:
					frappe.throw(_("Row {0}: this account has no Tafsili rules.").format(row.idx))
				allocation = frappe.get_doc("Tafsili Allocation", row.tafsili_allocation)
				allocation.validate_against(
					self.company, row.memorandum_account, rules,
					account_doctype="Memorandum Account",
				)
				row.tafsili_summary = allocation.display_title
			elif any(rule.mandatory for rule in rules):
				frappe.throw(_("Row {0}: Tafsili is mandatory for this account.").format(row.idx))
			else:
				row.tafsili_summary = None
		if debit != credit:
			frappe.throw(_("Memorandum voucher debit and credit must balance."))
		self.total_debit = float(debit)
		self.total_credit = float(credit)
