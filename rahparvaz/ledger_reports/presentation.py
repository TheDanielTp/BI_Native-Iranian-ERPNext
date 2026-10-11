"""Shared account labels and split Tafsili columns for ledger views."""

import re

import frappe
from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import get_accounting_dimensions
from frappe import _

from rahparvaz.tafsili.reporting import get_layer_columns


def get_visible_dimensions():
	"""Do not expose the internal Tafsili allocation ID as an accounting dimension."""
	return [
		dimension for dimension in get_accounting_dimensions(as_list=False)
		if not dimension.disabled
		and dimension.document_type != "Finance Book"
		and dimension.fieldname not in {"tafsili_allocation", "project", "cost_center"}
		and re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", dimension.fieldname)
		and frappe.get_meta("GL Entry").has_field(dimension.fieldname)
	]


def get_ledger_columns(max_layers, *, currency_field, balance_field="balance", balance_label="مانده", filters=None):
	"""Use one display order for daybook, account, and Tafsili views."""
	columns = [
		{"fieldname": "posting_date", "label": "تاریخ سند", "fieldtype": "Date", "width": 115},
		{"fieldname": "voucher_no", "label": "شماره سند", "fieldtype": "Dynamic Link", "options": "voucher_type", "width": 185},
		{"fieldname": "account_code", "label": "کد حساب", "fieldtype": "Data", "width": 120},
		{"fieldname": "account_title", "label": "عنوان حساب", "fieldtype": "Data", "width": 220},
		*get_layer_columns(max_layers, split_code_and_title=True),
		{"fieldname": "debit", "label": "بدهکار", "fieldtype": "Currency", "options": currency_field, "width": 150},
		{"fieldname": "credit", "label": "بستانکار", "fieldtype": "Currency", "options": currency_field, "width": 150},
		{"fieldname": balance_field, "label": balance_label, "fieldtype": "Currency", "options": currency_field, "width": 150},
	]
	# Keep this column for summary labels even when posting descriptions are off.
	columns.append({"fieldname": "remarks", "label": "شرح سند", "fieldtype": "Data", "width": 300})
	columns.append({"fieldname": "voucher_type_title", "label": "نوع سند", "fieldtype": "Data", "width": 140})
	if filters and filters.get("add_values_in_transaction_currency"):
		columns.extend([
			{"fieldname": "debit_in_transaction_currency", "label": _("Debit in Transaction Currency"),
				"fieldtype": "Currency", "options": "transaction_currency", "width": 150},
			{"fieldname": "credit_in_transaction_currency", "label": _("Credit in Transaction Currency"),
				"fieldtype": "Currency", "options": "transaction_currency", "width": 150},
			{"fieldname": "transaction_currency", "label": _("Transaction Currency"),
				"fieldtype": "Link", "options": "Currency", "width": 100},
		])
	if filters and filters.get("include_dimensions"):
		columns.extend([
			{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 140},
			{"fieldname": "cost_center", "label": _("Cost Center"), "fieldtype": "Link", "options": "Cost Center", "width": 140},
		])
		for dimension in get_visible_dimensions():
			columns.append({
				"fieldname": dimension.fieldname, "label": _(dimension.label),
				"fieldtype": "Link", "options": dimension.document_type, "width": 140,
			})
	return columns


def load_allocations(rows, company):
	by_entry = {}
	for row in rows:
		if row.get("gl_entry"):
			by_entry.setdefault(row["gl_entry"], []).append(row)
	entries = list(by_entry)
	for start in range(0, len(entries), 500):
		for entry in frappe.get_all(
			"GL Entry",
			filters={"name": ("in", entries[start : start + 500]), "company": company},
			fields=["name", "tafsili_allocation"],
		):
			for row in by_entry[entry.name]:
				row["tafsili_allocation"] = entry.tafsili_allocation


def add_account_values(rows, company):
	accounts = {
		account.name: account
		for account in frappe.get_all(
			"Account", filters={"company": company},
			fields=["name", "account_number", "account_name"], limit_page_length=0,
		)
	}
	for row in rows:
		if row.get("voucher_type"):
			row["voucher_type_title"] = _(row.voucher_type)
		account = accounts.get(row.get("account"))
		row["account_code"] = (account.account_number or "") if account else ""
		row["account_title"] = (
			(account.account_name or "") if account
			else (row.get("account_title") or (row.get("account") or "").strip("'"))
		)
