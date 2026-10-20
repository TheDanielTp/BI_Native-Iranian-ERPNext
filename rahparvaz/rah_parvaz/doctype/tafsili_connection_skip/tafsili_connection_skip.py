import frappe
from frappe.model.document import Document


class TafsiliConnectionSkip(Document):
	"""Someone chose "None" in the connection dialog: that master is not offered again to that user."""

	def validate(self):
		self.user = self.user or frappe.session.user
