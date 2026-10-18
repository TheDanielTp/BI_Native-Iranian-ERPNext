"""Document hooks that enforce the layered Tafsili rules.

The authoritative check is on GL Entry insert, so it covers every voucher type. The voucher's
own validation gives the friendly row-level message first (Journal Entry today; other
vouchers when they get a Tafsili screen).

Tightening a rule never invalidates history: cancellation reversals and accounting-ledger
reposts are not re-checked.
"""

import frappe
from frappe import _

from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili import settings


def validate_journal_entry(doc, method=None):
	for row in doc.get("accounts") or []:
		if row.account:
			rules.validate_row(doc.company, row.account, row, label=_("Row {0}").format(row.idx))
	for row in doc.get("memorandum_accounts") or []:
		if row.account:
			rules.validate_row(doc.company, row.account, row, label=_("Memorandum row {0}").format(row.idx))


def validate_gl_entry(doc, method=None):
	if doc.is_cancelled or doc.flags.get("skip_tafsili_validation") or frappe.flags.get("through_repost_accounting_ledger"):
		return
	layers = rules.get_layers(doc.account)
	values = rules.row_values(doc)
	if not layers and not values:
		return
	problem = rules.check_values(doc.company, doc.account, values, layers)
	if problem:
		frappe.throw(_("{0} {1}: {2}").format(_(doc.voucher_type or ""), doc.voucher_no or "", problem))


def validate_purchase_invoice(doc, method=None):
	from rahparvaz.tafsili.purchase_invoice import posting_rows

	for label, account, row in posting_rows(doc):
		if account:
			rules.validate_row(doc.company, account, row, label=label)


def validate_sales_invoice(doc, method=None):
	from rahparvaz.tafsili.sales_invoice import posting_rows

	for label, account, row in posting_rows(doc):
		if account:
			rules.validate_row(doc.company, account, row, label=label)
