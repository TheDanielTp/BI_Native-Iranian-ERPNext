"""Voucher-chronological view of all posted accounting transaction types."""

from itertools import groupby

import frappe
from frappe import _
from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import get_accounting_dimensions
from frappe.utils import cint

from rahparvaz.ledger_reports.core import (
	add_display_values,
	amount,
	get_postings,
	validate_common_filters,
)
from rahparvaz.ledger_reports.presentation import get_ledger_columns
from rahparvaz.tafsili.reporting import get_max_layers


def execute(filters):
	filters = validate_common_filters(filters)
	# Frappe omits unchecked Check filters entirely from report requests.
	show_voucher_totals = cint(filters.get("show_voucher_totals", 0))
	partial_vouchers = any(filters.get(fieldname) for fieldname in (
		"account", "party_type", "party", "cost_center", "project", "against_voucher_no",
	))
	partial_vouchers = partial_vouchers or any(
		filters.get(dimension.fieldname)
		for dimension in get_accounting_dimensions(as_list=False)
		if not dimension.disabled and dimension.document_type != "Finance Book"
	)
	entries = get_postings(filters)
	add_display_values(entries, filters.company)
	if not filters.get("show_remarks"):
		for entry in entries:
			entry["remarks"] = None
	currency = filters.get("presentation_currency") or frappe.db.get_value("Company", filters.company, "default_currency")
	rows = []
	grand_debit = grand_credit = amount(0)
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
			rows.append(line)
		if show_voucher_totals:
			rows.append({
				"ledger_row_type": "voucher_total",
				"posting_date": lines[0].posting_date,
				"voucher_type": lines[0].voucher_type,
				"voucher_type_title": _(lines[0].voucher_type),
				"voucher_no": lines[0].voucher_no,
				"account_title": "جمع ردیف‌های نمایش‌داده‌شده" if partial_vouchers else "جمع سند",
				"debit": float(voucher_debit),
				"credit": float(voucher_credit),
				"voucher_difference": float(voucher_debit - voucher_credit),
				"company_currency": currency,
				"presentation_currency": currency,
			})
		grand_debit += voucher_debit
		grand_credit += voucher_credit
	if entries:
		rows.append({
			"ledger_row_type": "grand_total", "account_title": "جمع کل",
			"debit": float(grand_debit), "credit": float(grand_credit),
			"voucher_difference": float(grand_debit - grand_credit),
			"company_currency": currency,
			"presentation_currency": currency,
		})
	return get_columns(get_max_layers(filters.company), filters), rows


def get_columns(max_layers, filters=None):
	return get_ledger_columns(
		max_layers, currency_field="presentation_currency", balance_field="voucher_difference",
		balance_label="اختلاف سند", filters=filters,
	)
