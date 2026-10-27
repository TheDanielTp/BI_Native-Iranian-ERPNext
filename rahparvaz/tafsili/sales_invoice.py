"""Tafsili on Sales Invoice postings.

The item rows (income account) and tax rows carry their own ``tafsili_<n>`` columns, which
``TafsiliPostingExtension`` copies into the GL row they post. The receivable row is built from
the header, so the header holds its layers as ``receivable_tafsili_<n>``. Nothing cascades from
the header to the other rows.
"""

from rahparvaz.tafsili import settings
from rahparvaz.tafsili.posting import TafsiliPostingExtension


class TafsiliSalesInvoiceExtension(TafsiliPostingExtension):
	def get_gl_dict(self, args, account_currency=None, item=None):
		if (item is None or item is self) and args.get("account") == self.get("debit_to"):
			for column in settings.layer_fieldnames():
				if not args.get(column):
					args[column] = self.get(f"receivable_{column}") or None
			args["_tafsili_auto_in"] = self.get("receivable_tafsili_auto")
		return super().get_gl_dict(args, account_currency=account_currency, item=item)


def posting_rows(doc):
	"""(label, account, row) for every row of the invoice that posts with Tafsili values."""
	from frappe import _

	yield _("Receivable"), doc.get("debit_to"), _HeaderRow(doc)
	for row in doc.get("items") or []:
		account = (
			row.get("deferred_revenue_account")
			if row.get("enable_deferred_revenue") and not doc.get("is_return")
			else row.get("income_account")
		)
		yield _("Item row {0}").format(row.idx), account, row
	for row in doc.get("taxes") or []:
		yield _("Tax row {0}").format(row.idx), row.get("account_head"), row


class _HeaderRow:
	"""The invoice header read as a posting row: ``tafsili_<n>`` is ``receivable_tafsili_<n>``."""

	def __init__(self, doc):
		self.doc = doc

	def get(self, fieldname):
		return self.doc.get(f"receivable_{fieldname}")
