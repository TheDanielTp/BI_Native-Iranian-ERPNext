import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.legal_books import build


class LegalBooksRun(Document):
	"""The legal books of a period (legal_books/__init__.py): built from locked vouchers while a draft, fixed once submitted."""

	def before_validate(self):
		if self.is_new() and not self.amended_from:
			build.continue_numbers(self)

	def validate(self):
		companies = frappe.get_all(
			"Fiscal Year Company", filters={"parent": self.fiscal_year}, pluck="company"
		)
		if companies and self.company not in companies:
			frappe.throw(
				_("Fiscal year {0} is not a fiscal year of {1}.").format(self.fiscal_year, self.company)
			)
		build.check_period(self)
		build.build(self)

	def before_submit(self):
		# Validation has just rebuilt the lines from the ledger as it is now; once submitted they stay as they are.
		if not self.journal_lines:
			frappe.throw(
				_("The period has no locked documents to put in the legal books."), title=_("Legal Books")
			)
