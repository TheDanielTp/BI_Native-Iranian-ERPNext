"""Carrying a voucher row's Tafsili values into the GL Entry it posts."""

import frappe
from frappe.utils import cint

from rahparvaz.tafsili import completion, settings
from rahparvaz.tafsili import layers as rules

# The account fields of a posting row. ERPNext builds several GL rows from one child row (an invoice
# item also posts inventory, cost of sales, discount and asset-disposal rows, all passed ``item=row``),
# so a row's layers belong only to the GL row that posts to one of its own accounts.
ROW_ACCOUNTS = {
	"Journal Entry Account": ("account",),
	"Sales Invoice Item": ("income_account", "deferred_revenue_account"),
	"Sales Taxes and Charges": ("account_head",),
	"Payment Entry Deduction": ("account",),
	"Advance Taxes and Charges": ("account_head",),
	"Purchase Invoice Item": ("expense_account",),
	"Purchase Taxes and Charges": ("account_head",),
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
		stored = {}
		for number, column in enumerate(settings.layer_fieldnames(), start=1):
			value = args.get(column) or (source.get(column) if source is not None else None) or None
			if value:
				stored[number] = value
		company = entry.get("company") or self.get("company")
		# A year-end row repeats the tuple of the ledger rows it closes or reopens, whatever the account's rules say today
		# (a rule tightened since must not leave a leaf unclosed); the GL stages leave the row alone.
		mirror = source is not None and source.get("idx") in (self.flags.get("tafsili_mirror_rows") or ())
		if mirror:
			carried = completion.verbatim(completion.DbDirectory(), company, stored)
			entry["_tafsili_mirror"] = 1
			entry["_skip_merge"] = 1
		else:
			# Stage B: a stored value goes to the GL row only where that row's account has the layer and accepts it
			# (an invoice item also posts inventory, cost-of-sales and discount rows).
			carried = (
				completion.carry(
					completion.DbDirectory(), company, rules.get_layers(entry.get("account")), stored
				)
				if stored
				else {}
			)
		for number, column in enumerate(settings.layer_fieldnames(), start=1):
			entry[column] = carried.get(number)
		if carried:
			entry["_skip_merge"] = 1
			bits = cint(args.get("_tafsili_auto_in")) or cint(
				source.get("tafsili_auto") if source is not None else 0
			)
			entry["_tafsili_auto"] = bits & completion.auto_bits(carried)
			# The keys the automatic cells were derived from: stage C recomputes them only if these change
			# (a cost-center allocation part, an offsetting copy).
			from rahparvaz.tafsili.stages import gl_keys

			entry["_tafsili_keys"] = gl_keys(entry)
		return entry
