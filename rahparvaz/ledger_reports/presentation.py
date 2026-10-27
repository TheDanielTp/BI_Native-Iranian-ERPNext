"""Shared account labels and split Tafsili columns for ledger views."""

import re

import frappe
from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import get_accounting_dimensions
from frappe import _


def get_visible_dimensions():
	"""Do not expose the internal Tafsili allocation ID as an accounting dimension."""
	return [
		dimension
		for dimension in get_accounting_dimensions(as_list=False)
		if not dimension.disabled
		and dimension.document_type != "Finance Book"
		and dimension.fieldname not in {"project", "cost_center"}
		and re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", dimension.fieldname)
		and frappe.get_meta("GL Entry").has_field(dimension.fieldname)
	]


def load_tafsili_columns(rows, company):
	"""Add the ``tafsili_<n>`` columns of the GL entries behind stock report rows."""
	from rahparvaz.tafsili.settings import layer_fieldnames

	columns = layer_fieldnames()
	by_entry = {}
	for row in rows:
		if row.get("gl_entry"):
			by_entry.setdefault(row["gl_entry"], []).append(row)
	entries = list(by_entry)
	for start in range(0, len(entries), 500):
		for entry in frappe.get_all(
			"GL Entry",
			filters={"name": ("in", entries[start : start + 500]), "company": company},
			fields=["name", *columns],
		):
			for row in by_entry[entry.name]:
				for column in columns:
					row[column] = entry.get(column)


def add_account_values(rows, company):
	accounts = {
		account.name: account
		for account in frappe.get_all(
			"Account",
			filters={"company": company},
			fields=["name", "account_number", "account_name", "parent_account"],
			limit_page_length=0,
		)
	}
	for row in rows:
		if row.get("voucher_type"):
			row["voucher_type_title"] = _(row.voucher_type)
		account = accounts.get(row.get("account"))
		row["account_code"] = (account.account_number or "") if account else ""
		row["account_title"] = (
			(account.account_name or "")
			if account
			else (row.get("account_title") or (row.get("account") or "").strip("'"))
		)
		# A Moein's parent is its Kol; summary rows and unknown accounts have none.
		kol = accounts.get(account.parent_account) if account else None
		row["kol_code"] = (kol.account_number or "") if kol else ""
		row["kol_title"] = (kol.account_name or "") if kol else ""
