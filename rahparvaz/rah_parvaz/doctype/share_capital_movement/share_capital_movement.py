import frappe
from frappe import _
from frappe.model.document import Document

# How each movement changes the ordinary shares outstanding.
SIGNS = {
	"Opening Balance": 1,
	"Issue": 1,
	"Bonus Issue": 1,
	"Share Split": 1,
	"Share Consolidation": -1,
	"Treasury Purchase": -1,
	"Treasury Sale": 1,
}
# Changes in the number of shares without a change in resources: applied to every period
# presented, as if they had happened at the start of the earliest one (Iranian Accounting
# Standard 30).
RETROSPECTIVE = {"Bonus Issue", "Share Split", "Share Consolidation"}


class ShareCapitalMovement(Document):
	def validate(self):
		if (self.number_of_shares or 0) <= 0:
			frappe.throw(_("The number of shares must be positive; the movement type gives its direction."))
		if self.movement_type == "Opening Balance" and frappe.db.exists(
			"Share Capital Movement",
			{"company": self.company, "movement_type": "Opening Balance", "name": ("!=", self.name)},
		):
			frappe.throw(_("A company has one opening balance of shares."))
