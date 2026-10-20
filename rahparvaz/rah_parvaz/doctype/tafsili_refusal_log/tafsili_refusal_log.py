from frappe.model.document import Document


class TafsiliRefusalLog(Document):
	"""One refusal of a Tafsili rule, written after the failed transaction was rolled back (see tafsili/refusals.py)."""
