import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import validate_email_address


class CustomAppUninstallSettings(Document):
	def validate(self):
		addresses = self.addresses()
		for address in addresses:
			validate_email_address(address, throw=True)
		self.recipients = "\n".join(addresses)

	def on_trash(self):
		"""Frappe would delete the password with it, and the next migration would bring the temporary one back."""
		frappe.throw(_("These settings can't be deleted."))

	def addresses(self):
		"""The recipients, each once, in the order they were written."""
		return list(dict.fromkeys(filter(None, re.split(r"[\s,;]+", self.recipients or ""))))
