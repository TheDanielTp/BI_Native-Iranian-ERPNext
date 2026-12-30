import re

from frappe.model.document import Document
from frappe.utils import validate_email_address


class CustomAppUninstallSettings(Document):
	def validate(self):
		addresses = self.addresses()
		for address in addresses:
			validate_email_address(address, throw=True)
		self.recipients = "\n".join(addresses)

	def addresses(self):
		"""The recipients, each once, in the order they were written."""
		return list(dict.fromkeys(filter(None, re.split(r"[\s,;]+", self.recipients or ""))))
