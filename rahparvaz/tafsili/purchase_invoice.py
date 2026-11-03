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
