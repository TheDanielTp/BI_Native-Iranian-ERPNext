import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.tafsili import settings
from rahparvaz.year_end import closing


class YearEndClosing(Document):
	"""One run of the Iranian year-end close for a company and a fiscal year: its settings, the steps it made and their status."""

	def validate(self):
		if self.fiscal_year == self.next_fiscal_year:
			frappe.throw(_("The next fiscal year must be another year."))
		for year in (self.fiscal_year, self.next_fiscal_year):
			companies = frappe.get_all("Fiscal Year Company", filters={"parent": year}, pluck="company")
			if companies and self.company not in companies:
				frappe.throw(_("Fiscal year {0} is not a fiscal year of {1}.").format(year, self.company))
		if not self.carry_layers:
			for number in range(1, settings.max_layers() + 1):
				self.append("carry_layers", {"layer_number": number, "carry": 1})
		accounts = closing.accounts(self)
		if len(set(accounts.values())) != 3:
			frappe.throw(_("The three accounts must be different."))

	@frappe.whitelist()
	def preview(self):
		self.check_permission("write")
		return closing.preview(self)

	@frappe.whitelist()
	def run_step(self, step):
		"""Post one step: temporary, nature (optional), permanent or opening. Everything is one transaction: a failed check
		posts nothing."""
		self.check_permission("write")
		runner = {
			"temporary": closing.close_temporary,
			"nature": closing.adjust_nature,
			"permanent": closing.close_permanent,
			"opening": closing.open_next_year,
		}.get(step)
		if not runner:
			frappe.throw(_("Unknown step {0}.").format(step))
		runner(self)
		self.save()
		return self.status

	@frappe.whitelist()
	def undo_last_step(self):
		"""Undo the last step only: the steps are undone in reverse order."""
		self.check_permission("write")
		closing.undo_last_step(self)
		self.save()
		return self.status

	@frappe.whitelist()
	def reverse(self):
		self.check_permission("write")
		closing.reverse(self)
		self.save()
		return self.status
