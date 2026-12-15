import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.tafsili import settings
from rahparvaz.year_end import closing

# Field: the account role that fills it.
ROLE_FIELDS = {
	"profit_loss_summary_account": "Profit and Loss Summary",
	"retained_earnings_account": "Retained Earnings",
	"closing_opening_account": "Closing and Opening",
}


class YearEndClosing(Document):
	"""One run of the Iranian year-end close for a company and a fiscal year: its settings, the steps it made and their status."""

	def before_validate(self):
		self.set_role_accounts()

	def set_role_accounts(self):
		"""Empty accounts come from the chart's account roles (accounting/charts)."""
		from rahparvaz.accounting.charts.readiness import role_accounts

		if not self.company:
			return
		roles = role_accounts(self.company)
		for fieldname, role in ROLE_FIELDS.items():
			if not self.get(fieldname) and roles.get(role):
				self.set(fieldname, roles[role])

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
