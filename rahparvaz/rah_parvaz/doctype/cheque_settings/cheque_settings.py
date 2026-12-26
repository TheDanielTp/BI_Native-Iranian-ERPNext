import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.cheque import ROLE_ACCOUNT_TYPES


class ChequeSettings(Document):
	def validate(self):
		seen = set()
		for row in self.accounts:
			key = (row.company, row.role)
			if key in seen:
				frappe.throw(
					_("Row {0}: {1} is already set for {2}.").format(row.idx, _(row.role), row.company)
				)
			seen.add(key)
			values = frappe.db.get_value(
				"Account", row.account, ["company", "is_group", "is_memorandum", "root_type"], as_dict=True
			)
			if not values or values.company != row.company:
				frappe.throw(
					_("Row {0}: {1} does not belong to {2}.").format(row.idx, row.account, row.company)
				)
			if values.is_group or values.is_memorandum:
				frappe.throw(
					_("Row {0}: {1} must be a ledger account that carries balances.").format(
						row.idx, row.account
					)
				)
			expected = ROLE_ACCOUNT_TYPES[row.role]
			if values.root_type not in expected:
				frappe.throw(
					_("Row {0}: {1} must be an {2} account.").format(
						row.idx, _(row.role), " / ".join(_(root) for root in expected)
					)
				)
