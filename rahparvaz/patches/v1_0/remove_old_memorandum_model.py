"""Remove what the old memorandum (انتظامی) model left behind.

Frappe's orphan clean-up removes the old DocType records once their files are gone but
leaves their tables. This patch removes the rows other doctypes kept about them and drops
the tables, and refuses to run while old data exists that has not been moved to the
memorandum ledger.
"""

import frappe


def execute():
	if frappe.db.table_exists("Memorandum Voucher"):
		pending = frappe.db.count("Memorandum Voucher")
		if pending and not (
			frappe.db.count("Memorandum Ledger Entry") or frappe.db.count("Journal Entry Memorandum Account")
		):
			frappe.throw("Memorandum vouchers exist but were not migrated; run the migration patch first.")

	# Allocations made for memorandum lines are replaced by the lines' own Tafsili columns.
	if frappe.db.has_column("Tafsili Allocation", "memorandum_account"):
		allocations = frappe.get_all(
			"Tafsili Allocation",
			filters={"memorandum_account": ["is", "set"]},
			pluck="name",
			limit_page_length=0,
		)
		for start in range(0, len(allocations), 500):
			chunk = allocations[start : start + 500]
			frappe.db.delete(
				"Tafsili Allocation Detail", {"parenttype": "Tafsili Allocation", "parent": ["in", chunk]}
			)
			frappe.db.delete("Tafsili Allocation", {"name": ["in", chunk]})
	frappe.db.delete("Tafsili Layer Rule", {"parenttype": "Memorandum Account"})
	for doctype in ("Memorandum Voucher Line", "Memorandum Voucher", "Memorandum Account"):
		frappe.db.sql_ddl(f"drop table if exists `tab{doctype}`")
