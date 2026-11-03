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
