"""Tafsili on Purchase Invoice postings: the payable row takes its layers from the header, the item (expense account) and
tax rows from their own ``tafsili_<n>`` columns, which ``TafsiliPostingExtension`` copies into the GL row they post."""

from rahparvaz.tafsili import settings
from rahparvaz.tafsili.posting import TafsiliPostingExtension


class TafsiliPurchaseInvoiceExtension(TafsiliPostingExtension):
	def get_gl_dict(self, args, account_currency=None, item=None):
		if (item is None or item is self) and args.get("account") == self.get("credit_to"):
			for column in settings.layer_fieldnames():
				if not args.get(column):
					args[column] = self.get(f"payable_{column}") or None
			args["_tafsili_auto_in"] = self.get("payable_tafsili_auto")
		return super().get_gl_dict(args, account_currency=account_currency, item=item)


class _HeaderRow:
	def __init__(self, doc):
		self.doc = doc

	def get(self, fieldname):
		return self.doc.get(f"payable_{fieldname}")


def posting_rows(doc):
	from frappe import _

	yield _("Payable"), doc.get("credit_to"), _HeaderRow(doc)
	for row in doc.get("items") or []:
		yield _("Item row {0}").format(row.idx), row.get("expense_account"), row
	for row in doc.get("taxes") or []:
		yield _("Tax row {0}").format(row.idx), row.get("account_head"), row
