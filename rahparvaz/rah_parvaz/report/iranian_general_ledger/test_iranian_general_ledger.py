import frappe
from frappe.utils import nowdate

from erpnext.accounts.report.general_ledger.general_ledger import execute as erpnext_execute

from rahparvaz.rah_parvaz.report.iranian_general_ledger.iranian_general_ledger import (
	_split_against,
	execute,
)
from rahparvaz.rah_parvaz.report.tafsili_ledger.tafsili_ledger import execute as tafsili_execute
from rahparvaz.tafsili.api import get_or_create_allocation
from rahparvaz.tafsili.reporting import get_max_layers
from rahparvaz.tafsili.sample_data import COMPANY as SAMPLE_COMPANY

DEMO_MARKER = "Layered Tafsili report review fixture"


def create_demo_voucher():
	"""Create one idempotent, balanced voucher in the approved test company only."""
	existing = frappe.db.get_value(
		"Journal Entry", {"company": SAMPLE_COMPANY, "user_remark": DEMO_MARKER, "docstatus": 1}, "name"
	)
	if existing:
		return existing

	accounts = {
		key: frappe.db.get_value(
			"Account", {"company": SAMPLE_COMPANY, "account_number": number}, "name"
		)
		for key, number in {"none": "110101", "mandatory": "110104", "mixed": "110105"}.items()
	}
	if not all(accounts.values()):
		frappe.throw("The approved Tafsili sample accounts must exist before creating the report fixture.")

	mandatory = get_or_create_allocation(
		SAMPLE_COMPANY,
		accounts["mandatory"],
		{"1": f"{SAMPLE_COMPANY}::1010", "2": f"{SAMPLE_COMPANY}::2010", "3": f"{SAMPLE_COMPANY}::3001"},
	)["name"]
	mixed = get_or_create_allocation(
		SAMPLE_COMPANY,
		accounts["mixed"],
		{"1": f"{SAMPLE_COMPANY}::1011", "3": f"{SAMPLE_COMPANY}::3002"},
	)["name"]
	journal_entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": SAMPLE_COMPANY,
			"posting_date": nowdate(),
			"user_remark": DEMO_MARKER,
			"accounts": [
				{"account": accounts["mandatory"], "debit_in_account_currency": 1000, "tafsili_allocation": mandatory},
				{"account": accounts["mixed"], "debit_in_account_currency": 2000, "tafsili_allocation": mixed},
				{"account": accounts["none"], "credit_in_account_currency": 3000},
			],
		}
	).insert(ignore_permissions=True)
	journal_entry.submit()
	frappe.db.commit()
	return journal_entry.name


def run_registered_smoke_test():
	from frappe.desk.query_report import generate_report_result, get_report_doc

	report = get_report_doc("Iranian General Ledger")
	result = generate_report_result(
		report,
		{"company": SAMPLE_COMPANY, "from_date": "2026-09-01", "to_date": "2026-10-31"},
	)
	columns = result["columns"]
	rows = result["result"]
	assert not any(column["fieldname"] == "tafsili_allocation" for column in columns)
	assert [column["fieldname"] for column in columns if column["fieldname"].startswith("account_")] == [
		"account_code", "account_title"
	]
	assert [column["fieldname"] for column in columns if column["fieldname"].startswith("tafsili_")] == [
		"tafsili_1_code", "tafsili_1_title",
		"tafsili_2_code", "tafsili_2_title",
		"tafsili_3_code", "tafsili_3_title",
	]
	assert any(
		row.get("tafsili_1_code") and not row.get("tafsili_2_code") and row.get("tafsili_3_code")
		for row in rows
	)
	return {"report": report.name, "rows": len(rows), "layer_columns": 3, "allocation_id_hidden": True}


def run_smoke_test():
	company = frappe.db.get_value(
		"Accounting Import Batch", {"status": "Completed"}, "target_company", order_by="completed_at desc"
	)
	if not company:
		frappe.throw("No completed accounting import was found.")
	filters = {
		"company": company,
		"from_date": "2026-03-21",
		"to_date": "2027-03-20",
		"include_default_book_entries": 1,
	}
	columns, rows = execute(filters)
	max_layers = get_max_layers(company)
	layer_columns = [column for column in columns if column["fieldname"].startswith("tafsili_")]
	assert len(layer_columns) == max_layers * 2
	assert not any(column["fieldname"] == "tafsili_allocation" for column in columns)
	assert not any(column["fieldname"] in {"account", "against"} for column in columns)
	assert [column["fieldname"] for column in columns if column["fieldname"].startswith("account_")] == [
		"account_code", "account_title"
	]
	assert [column["fieldname"] for column in columns if column["fieldname"].startswith("against_account_")] == [
		"against_account_code", "against_account_title"
	]

	_, original_rows = erpnext_execute(frappe._dict({**filters, "include_dimensions": 1}))
	assert len(rows) == len(original_rows)
	assert [row.get("gl_entry") for row in rows] == [row.get("gl_entry") for row in original_rows]
	assert any(row.get("gl_entry") and row.get("tafsili_1_code") and row.get("tafsili_1_title") for row in rows)
	assert any(row.get("gl_entry") and not row.get("tafsili_allocation") for row in rows)
	layer_row = next(row for row in rows if row.get("gl_entry") and row.get("tafsili_1_code"))
	detail = frappe.db.get_value(
		"Tafsili Allocation Detail",
		{"parent": layer_row["tafsili_allocation"], "layer_number": 1},
		["full_code", "leaf_title"],
		as_dict=True,
	)
	assert layer_row["tafsili_1_code"] == detail.full_code
	assert layer_row["tafsili_1_title"] == detail.leaf_title
	account_row = next(row for row in rows if row.get("gl_entry"))
	account = frappe.db.get_value(
		"Account", account_row["account"], ["account_number", "account_name"], as_dict=True
	)
	assert account_row["account_code"] == (account.account_number or "")
	assert account_row["account_title"] == account.account_name
	assert any(row.get("against_account_title") for row in rows if row.get("gl_entry"))
	_split_against_test()

	tafsili_columns, tafsili_rows = tafsili_execute(filters)
	assert len([column for column in tafsili_columns if column["fieldname"].startswith("tafsili_")]) == max_layers
	assert tafsili_rows
	assert all(row.get("tafsili_allocation") for row in tafsili_rows)
	assert any(row.get("tafsili_1") and " - " in row["tafsili_1"] for row in tafsili_rows)
	assert get_max_layers(SAMPLE_COMPANY) == 3
	sample_filters = {
		"company": SAMPLE_COMPANY,
		"from_date": "2026-01-01",
		"to_date": "2027-01-01",
	}
	sample_columns, sample_rows = execute(sample_filters)
	assert [column["fieldname"] for column in sample_columns if column["fieldname"].startswith("tafsili_")] == [
		"tafsili_1_code", "tafsili_1_title",
		"tafsili_2_code", "tafsili_2_title",
		"tafsili_3_code", "tafsili_3_title",
	]
	assert any(row.get("tafsili_3_title") for row in sample_rows)
	assert any(
		row.get("tafsili_1_code") and not row.get("tafsili_2_code") and row.get("tafsili_3_code")
		for row in sample_rows
	)
	assert any(row.get("gl_entry") and not row.get("tafsili_1_code") for row in sample_rows)
	sample_tafsili_columns, sample_tafsili_rows = tafsili_execute(sample_filters)
	assert len([column for column in sample_tafsili_columns if column["fieldname"].startswith("tafsili_")]) == 3
	assert any(
		row.get("tafsili_1") and not row.get("tafsili_2") and row.get("tafsili_3")
		for row in sample_tafsili_rows
	)

	return {
		"company": company,
		"maximum_layers": max_layers,
		"general_ledger_rows": len(rows),
		"tafsili_ledger_rows": len(tafsili_rows),
		"matches_erpnext_ledger": True,
		"allocation_id_column_hidden": True,
		"three_layer_sample_rows": len(sample_rows),
	}


def _split_against_test():
	accounts = {
		"Cash": frappe._dict(account_number="101", account_name="Cash"),
		"Sales, Domestic": frappe._dict(account_number="401", account_name="Domestic Sales"),
	}
	assert _split_against("Cash", accounts) == ("101", "Cash")
	assert _split_against("Cash, Sales, Domestic", accounts) == ("101, 401", "Cash, Domestic Sales")
	assert _split_against("Cash, Supplier X", accounts) == ("101", "Cash, Supplier X")
	assert _split_against("Supplier X", accounts) == ("", "Supplier X")
