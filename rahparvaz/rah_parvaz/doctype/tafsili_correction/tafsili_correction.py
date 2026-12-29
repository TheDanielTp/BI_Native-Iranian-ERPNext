import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.tafsili import correction
from rahparvaz.tafsili.leaves import leaf_texts


class TafsiliCorrection(Document):
	"""Replace, merge or move a Tafsili account on posted vouchers, with a preview, an approval role and a tie-out."""

	def onload(self):
		# The tie-out keeps the names of the two accounts; a person reads their code and title.
		self.set_onload("leaf_texts", leaf_texts([self.from_leaf, self.to_leaf]))

	def validate(self):
		correction.check_header(self)
		if self.docstatus == 0:
			self.line_count = len(self.lines)
			self.blocked_count = sum(1 for line in self.lines if line.apply and line.problem)

	@frappe.whitelist()
	def build_preview(self):
		"""List the postings the scope selects and check each (replaces the previous preview)."""
		self.check_permission("write")
		correction.build_lines(self)
		self.save()
		return {"lines": len(self.lines), "blocked": self.blocked_count}

	def before_submit(self):
		correction.before_submit(self)

	def on_submit(self):
		correction.apply(self)

	def before_cancel(self):
		if correction.correction_role() not in frappe.get_roles():
			frappe.throw(
				_("Only users with the role {0} can reverse a Tafsili Correction.").format(
					correction.correction_role()
				)
			)
		correction.refuse_locked_vouchers(self)

	def on_cancel(self):
		correction.reverse(self)
		correction.note_reversal(self)
