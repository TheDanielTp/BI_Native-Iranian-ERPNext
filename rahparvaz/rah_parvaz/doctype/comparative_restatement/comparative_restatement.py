"""A restatement of a fiscal year's results as presented in the next year's comparative column.

Iranian Accounting Standard 34: a correction of a prior-period error or a change in
accounting policy is applied retrospectively. The books record the correction in the
current year against accumulated profit; the comparative column of the performance
statements shows the restated year «(تجدید ارائه شده)». A submitted restatement is approved
and is applied; cancelling it withdraws it.
"""

import frappe
from frappe import _
from frappe.model.document import Document

PERFORMANCE_ROOTS = ("Income", "Expense")


class ComparativeRestatement(Document):
	def validate(self):
		for row in self.lines:
			company, root, is_group = frappe.db.get_value(
				"Account", row.account, ["company", "root_type", "is_group"]
			)
			if company != self.company:
				frappe.throw(
					_("Row {0}: account {1} belongs to another company.").format(row.idx, row.account)
				)
			if is_group or root not in PERFORMANCE_ROOTS:
				frappe.throw(
					_("Row {0}: a restatement line must be an income or expense ledger account.").format(
						row.idx
					)
				)
			if not row.amount:
				frappe.throw(_("Row {0}: the effect on the result cannot be zero.").format(row.idx))
		if (
			self.correction_journal_entry
			and frappe.db.get_value("Journal Entry", self.correction_journal_entry, "company") != self.company
		):
			frappe.throw(_("The correcting Journal Entry belongs to another company."))


def approved_restatements(company, fiscal_year):
	"""{account: total effect on the result} of the submitted restatements of a year."""
	rows = (
		frappe.db.sql(
			"""select line.account, sum(line.amount)
		from `tabComparative Restatement Line` line
		inner join `tabComparative Restatement` restatement on restatement.name = line.parent
		where restatement.docstatus = 1 and restatement.company = %s and restatement.fiscal_year = %s
		group by line.account""",
			(company, fiscal_year),
		)
		if frappe.db.table_exists("Comparative Restatement")
		else []
	)
	return {account: amount for account, amount in rows if amount}
