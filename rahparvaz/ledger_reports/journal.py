"""Voucher-chronological view of all posted accounting transaction types."""

from itertools import groupby

import frappe
from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import get_accounting_dimensions
from frappe import _
from frappe.utils import cint

from rahparvaz.ledger_reports.columns import build_catalog
from rahparvaz.ledger_reports.core import (
	add_display_values,
	amount,
	get_postings,
	validate_common_filters,
)
from rahparvaz.tafsili.reporting import get_max_layers

CANCELLED_LABEL = "ابطال‌شده"
REVERSAL_LABEL = "برگشت ابطال"
# Filters that select lines, so a voucher may be only partly displayed.
LINE_FILTERS = (
	"account",
	"party_type",
	"party",
	"cost_center",
	"project",
	"against_voucher_no",
	"remarks_search",
	"recorded_by",
	"min_amount",
	"max_amount",
)


def entry_status(entry):
	"""Mark lines of a cancelled voucher: the original line or its reversal."""
	if entry.get("is_reversal"):
		return REVERSAL_LABEL
	return CANCELLED_LABEL if entry.get("is_cancelled") else ""


def execute(filters):
	filters = validate_common_filters(filters)
	# Frappe omits unchecked Check filters entirely from report requests.
	show_voucher_totals = cint(filters.get("show_voucher_totals", 0))
	show_cancelled = cint(filters.get("show_cancelled_entries", 0))
	partial_vouchers = any(filters.get(fieldname) for fieldname in LINE_FILTERS)
	partial_vouchers = partial_vouchers or any(
		filters.get(dimension.fieldname)
		for dimension in get_accounting_dimensions(as_list=False)
		if not dimension.disabled and dimension.document_type != "Finance Book"
	)
	entries = get_postings(filters)
	add_display_values(entries, filters.company)
	currency = filters.get("presentation_currency") or frappe.db.get_value(
		"Company", filters.company, "default_currency"
	)
	rows = []
	grand_debit = grand_credit = amount(0)
	any_cancelled = False
	for _voucher_key, grouped in groupby(
		entries, key=lambda row: (row.posting_date, row.voucher_type, row.voucher_no)
	):
		lines = list(grouped)
		voucher_debit = voucher_credit = amount(0)
		for line in lines:
			line["company_currency"] = currency
			line["voucher_type_title"] = _(line.voucher_type)
			voucher_debit += amount(line.debit)
			voucher_credit += amount(line.credit)
			line["voucher_difference"] = float(voucher_debit - voucher_credit)
			if show_cancelled:
				line["entry_status"] = entry_status(line)
			rows.append(line)
		has_cancelled = show_cancelled and any(line.get("is_cancelled") for line in lines)
		any_cancelled = any_cancelled or has_cancelled
		if show_voucher_totals:
			total = {
				"ledger_row_type": "voucher_total",
				"posting_date": lines[0].posting_date,
				"voucher_type": lines[0].voucher_type,
				"voucher_type_title": _(lines[0].voucher_type),
				"voucher_no": lines[0].voucher_no,
				# A cancelled voucher lists its original and reversal lines together, so
				# its sum is not the amount of one document.
				"account_title": "جمع ردیف‌های نمایش‌داده‌شده"
				if partial_vouchers or has_cancelled
				else "جمع سند",
				"debit": float(voucher_debit),
				"credit": float(voucher_credit),
				"company_currency": currency,
				"presentation_currency": currency,
				"voucher_difference": float(voucher_debit - voucher_credit),
			}
			rows.append(total)
		grand_debit += voucher_debit
		grand_credit += voucher_credit
	if entries:
		grand = {
			"ledger_row_type": "grand_total",
			"account_title": "جمع کل (شامل ردیف‌های ابطال‌شده)" if any_cancelled else "جمع کل",
			"debit": float(grand_debit),
			"credit": float(grand_credit),
			"company_currency": currency,
			"presentation_currency": currency,
			"voucher_difference": float(grand_debit - grand_credit),
		}
		rows.append(grand)
	return build_catalog("Journal", get_max_layers(filters.company)), rows
