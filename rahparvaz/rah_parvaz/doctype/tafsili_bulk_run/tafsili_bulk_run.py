from frappe.model.document import Document


class TafsiliBulkRun(Document):
	"""One bulk connection job: what it was asked to do, its progress, and the masters it could not handle."""
