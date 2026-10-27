"""Row values that only some columns of the Iranian ledgers need.

Which columns are shown is decided in ``columns.py``; these helpers only fill
the row fields behind them, and are skipped when the user has hidden the column.
"""

import frappe

BALANCE_SIDE_LABELS = {"debit": "بد", "credit": "بس", "zero": "--"}


def balance_side(balance):
	"""Iranian ledgers mark a balance as debit (بد), credit (بس) or zero (--)."""
	net = round(float(balance or 0), 2)
	if net > 0:
		return BALANCE_SIDE_LABELS["debit"]
	if net < 0:
		return BALANCE_SIDE_LABELS["credit"]
	return BALANCE_SIDE_LABELS["zero"]


def add_balance_side(rows):
	for row in rows:
		if row.get("balance") is not None and row.get("ledger_row_type") != "tafsili_section":
			row["balance_side"] = balance_side(row["balance"])


def add_source_document_number(rows):
	"""The original accounting-system voucher number of imported Journal Entries."""
	if not frappe.get_meta("Journal Entry").has_field("accounting_import_voucher_number"):
		return
	names = sorted(
		{
			row["voucher_no"]
			for row in rows
			if row.get("voucher_type") == "Journal Entry" and row.get("voucher_no")
		}
	)
	numbers = {}
	for start in range(0, len(names), 500):
		for entry in frappe.get_all(
			"Journal Entry",
			filters={"name": ("in", names[start : start + 500])},
			fields=["name", "accounting_import_voucher_number"],
			limit_page_length=0,
		):
			if entry.accounting_import_voucher_number:
				numbers[entry.name] = entry.accounting_import_voucher_number
	for row in rows:
		if row.get("voucher_type") == "Journal Entry" and numbers:
			row["source_document_number"] = numbers.get(row.get("voucher_no"))
