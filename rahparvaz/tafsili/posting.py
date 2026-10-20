"""Carrying a voucher row's Tafsili values into the GL Entry it posts."""

import frappe

from rahparvaz.tafsili import settings

# The account fields of a posting row. ERPNext builds several GL rows from one child row (an invoice
# item also posts inventory, cost of sales, discount and asset-disposal rows, all passed ``item=row``),
# so a row's layers belong only to the GL row that posts to one of its own accounts.
ROW_ACCOUNTS = {
	"Journal Entry Account": ("account",),
	"Sales Invoice Item": ("income_account", "deferred_revenue_account"),
	"Sales Taxes and Charges": ("account_head",),
}


def row_posts_to(row, account):
	"""Whether ``account`` is one of the accounts the child row itself posts to."""
	fields = ROW_ACCOUNTS.get(row.get("doctype"))
	return bool(fields and account and account in {row.get(field) for field in fields if row.get(field)})


class TafsiliPostingExtension:
	"""Mixin for voucher doctypes: the posted GL row carries the Tafsili layers of its source row.

	Journal Entry hands its row to ``get_gl_dict`` as ``item``. A header-level row (an invoice's
	receivable, for example) has no row of its own, so the voucher passes its values in ``args``.

	ERPNext merges GL rows with equal account, party, dimensions and so on when the Accounts
	Setting asks for it. The layers are not part of that key, so a row that carries one is
	never merged.
	"""

	def get_gl_dict(self, args, account_currency=None, item=None):
		entry = super().get_gl_dict(args, account_currency=account_currency, item=item)
		source = item if item is not None and item is not self else None
		if source is not None and not row_posts_to(source, entry.get("account")):
			source = None
		carried = False
		for column in settings.layer_fieldnames():
			value = args.get(column) or (source.get(column) if source is not None else None) or None
			entry[column] = value
			carried = carried or bool(value)
		if carried:
			entry["_skip_merge"] = 1
		return entry
