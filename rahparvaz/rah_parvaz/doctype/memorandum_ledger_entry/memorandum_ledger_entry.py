import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class MemorandumLedgerEntry(Document):
	"""A row of the انتظامی ledger, the counterpart of GL Entry for memorandum accounts.

	Only the posting code writes it (it sets ``flags.memorandum_posting``); nothing in
	ERPNext reads it, which is what keeps memorandum numbers out of every other report.
	"""

	def validate(self):
		self._require_posting_code()
		if flt(self.debit) < 0 or flt(self.credit) < 0:
			frappe.throw(_("Debit and credit cannot be negative."))
		if not frappe.db.get_value("Account", self.account, "is_memorandum"):
			frappe.throw(_("Account {0} is not a memorandum account.").format(self.account))

	def on_trash(self):
		self._require_posting_code()

	def _require_posting_code(self):
		if not self.flags.get("memorandum_posting") and not frappe.flags.get("memorandum_posting"):
			frappe.throw(_("Memorandum ledger entries are created by documents, not by hand."))
