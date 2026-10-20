"""Tafsili on Payment Entry postings.

A payment posts one row for the party's account, one for the bank or cash account (two bank rows for an internal
transfer), and a row for every deduction and tax line. The two sides are held by header fields,
``paid_from_tafsili_<n>`` and ``paid_to_tafsili_<n>``, the deduction and tax rows by their own columns. The posting extension
copies the side a ledger row belongs to by its account.
"""

from rahparvaz.tafsili import settings
from rahparvaz.tafsili.posting import TafsiliPostingExtension

SIDES = (("paid_from_", "paid_from"), ("paid_to_", "paid_to"))


class TafsiliPaymentEntryExtension(TafsiliPostingExtension):
	def get_gl_dict(self, args, account_currency=None, item=None):
		if item is None or item is self:
			for prefix, account_field in SIDES:
				if args.get("account") and args.get("account") == self.get(account_field):
					for column in settings.layer_fieldnames():
						if not args.get(column):
							args[column] = self.get(f"{prefix}{column}") or None
					args["_tafsili_auto_in"] = self.get(f"{prefix}tafsili_auto")
					break
		return super().get_gl_dict(args, account_currency=account_currency, item=item)
