"""Voucher-level Kol ledger, derived from posted Moein GL entries."""

from itertools import groupby

import frappe
from frappe import _
from frappe.utils import getdate

from rahparvaz.ledger_reports.core import amount, get_postings, is_kol_account, validate_common_filters
from rahparvaz.ledger_reports.presentation import get_ledger_columns
from rahparvaz.ledger_reports.presentation import get_visible_dimensions


def execute(filters):
	filters = validate_common_filters(filters)
	accounts = filters.get("account") or []
	if len(accounts) != 1 or not is_kol_account(accounts[0], filters.company):
		frappe.throw(_("Select exactly one Kol account."))
	account = accounts[0]
	account_info = frappe.db.get_value(
		"Account", account, ["account_number", "account_name"], as_dict=True
	)
	start = filters.from_date if filters.get("disable_opening_balance_calculation") else "1900-01-01"
	entries = get_postings(filters, from_date=start)
	from_date = getdate(filters.from_date)
	currency = (
		filters.get("presentation_currency")
		or frappe.db.get_value("Company", filters.company, "default_currency")
	)
	opening = amount(0)
	current = []
	for entry in entries:
		if entry.posting_date < from_date or (
			entry.is_opening == "Yes"
			and not filters.get("show_opening_entries")
			and not filters.get("disable_opening_balance_calculation")
		):
			opening += amount(entry.debit) - amount(entry.credit)
		else:
			current.append(entry)

	def kol_row(**values):
		return {
			"account": account,
			"account_code": account_info.account_number or "",
			"account_title": account_info.account_name or "",
			"company_currency": currency,
			"presentation_currency": currency,
			**values,
		}

	rows = [kol_row(ledger_row_type="opening", remarks="مانده اول دوره", balance=float(opening))]
	running = opening
	total_debit = total_credit = amount(0)
	common_fields = ("project", "cost_center")
	if filters.get("include_dimensions"):
		common_fields += tuple(d.fieldname for d in get_visible_dimensions())
	for key, grouped in groupby(
		current, key=lambda entry: (entry.posting_date, entry.voucher_type, entry.voucher_no)
	):
		lines = list(grouped)
		debit = sum((amount(line.debit) for line in lines), amount(0))
		credit = sum((amount(line.credit) for line in lines), amount(0))
		running += debit - credit
		total_debit += debit
		total_credit += credit
		descriptions = list(dict.fromkeys(
			str(line.remarks).strip() for line in lines if line.remarks
		))
		# An aggregated Kol movement must never claim one dimension or currency
		# when its underlying Moein lines actually contain different values.
		common_values = {}
		for fieldname in common_fields:
			values = {line.get(fieldname) for line in lines}
			common_values[fieldname] = next(iter(values)) if len(values) == 1 else None
		transaction_currency = None
		transaction_debit = transaction_credit = None
		if filters.get("add_values_in_transaction_currency"):
			currencies = {line.transaction_currency for line in lines}
			if len(currencies) == 1 and (transaction_currency := next(iter(currencies))):
				transaction_debit = float(sum(
					(amount(line.debit_in_transaction_currency) for line in lines), amount(0)
				))
				transaction_credit = float(sum(
					(amount(line.credit_in_transaction_currency) for line in lines), amount(0)
				))
		rows.append(kol_row(
			ledger_row_type="kol_voucher",
			posting_date=key[0], voucher_type=key[1], voucher_type_title=_(key[1]),
			voucher_no=key[2], debit=float(debit), credit=float(credit),
			balance=float(running),
			transaction_currency=transaction_currency,
			debit_in_transaction_currency=transaction_debit,
			credit_in_transaction_currency=transaction_credit,
			**common_values,
			remarks=(descriptions[0] if len(descriptions) == 1 else "؛ ".join(descriptions))
			if filters.get("show_remarks") else None,
		))
	rows.extend([
		kol_row(ledger_row_type="account_total", remarks="جمع گردش دوره",
			debit=float(total_debit), credit=float(total_credit),
			balance=float(total_debit - total_credit)),
		kol_row(ledger_row_type="closing", remarks="مانده پایان دوره", balance=float(running)),
	])
	return get_ledger_columns(0, currency_field="presentation_currency", filters=filters), rows
