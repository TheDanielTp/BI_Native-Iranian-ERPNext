"""Read-only integration checks for the Iranian financial-position report."""

import frappe
from frappe.utils import flt

from rahparvaz.localization.standard_reports import execute_balance_sheet
from rahparvaz.rah_parvaz.report.iranian_statement_of_financial_position.iranian_statement_of_financial_position import (
	_translate_total,
	_use_bar_chart_for_single_period,
)


def test_translated_total_labels():
	for root_type, balance_type, expected in (
		("Asset", "Debit", "مجموع دارایی‌ها"),
		("Liability", "Credit", "مجموع بدهی‌ها"),
		("Equity", "Credit", "مجموع حقوق مالکانه"),
	):
		row = {"account_name": "'" + frappe._("Total {0} ({1})").format(
			frappe._(root_type), frappe._(balance_type)
		) + "'"}
		_translate_total(row)
		assert row["account_name"] == expected


def test_single_period_chart_type():
	chart = {"type": "line", "data": {"labels": ["سال مالی ۱۴۰۵-۱۴۰۶"]}}
	_use_bar_chart_for_single_period(chart)
	assert chart["type"] == "bar"
	chart = {"type": "line", "data": {"labels": ["فروردین", "اردیبهشت"]}}
	_use_bar_chart_for_single_period(chart)
	assert chart["type"] == "line"


def check_live():
	company = frappe.db.get_value(
		"GL Entry", {"posting_date": [">=", "2026-03-21"], "is_cancelled": 0}, "company"
	)
	assert company, "A company with posted accounting data is required"
	base = frappe._dict(
		company=company,
		filter_based_on="Date Range",
		period_start_date="2026-03-21",
		period_end_date="2026-09-29",
		periodicity="Monthly",
		accumulated_values=1,
		include_default_book_entries=1,
		selected_view="Report",
	)
	stock = execute_balance_sheet(base.copy())
	report = frappe.get_doc("Report", "Iranian Statement of Financial Position")
	statement = report.execute_script_report(base)
	assert [c["fieldname"] for c in statement[0]][:2] == ["account_title", "account_code"]
	assert [c["fieldname"] for c in statement[0]][2:] == [
		c["fieldname"] for c in stock[0]
		if c["fieldname"] not in ("account", "acc_name", "acc_number")
	]
	assert statement[3]["data"]["labels"] == stock[3]["data"]["labels"]
	for current, original in zip(statement[4], stock[4]):
		assert flt(current["value"]) == flt(original["value"])
	assert all(row for row in statement[1]), "Blank dividers must be explicitly marked"
	expected_dividers = sum(
		not row and any(stock[1][index + 1:]) for index, row in enumerate(stock[1])
	)
	dividers = [row for row in statement[1] if row.get("statement_separator")]
	assert len(dividers) == expected_dividers
	assert all(not row.get("statement_account") and not row.get("statement_total") for row in dividers)
	assert all(row.get("account_title") == "" and row.get("account_code") == "" for row in dividers)
	memorandum_accounts = set(frappe.get_all(
		"Memorandum Account", filters={"company": company, "source_account": ["is", "set"]},
		pluck="source_account", limit_page_length=0,
	))
	stock_accounts = {
		row["account"]: row for row in stock[1]
		if row and row.get("acc_name") is not None and row.get("account") not in memorandum_accounts
	}
	statement_accounts = {
		row["account"]: row for row in statement[1] if row and row.get("statement_account")
	}
	assert stock_accounts.keys() == statement_accounts.keys()
	assert not any(str(row.get("account") or "").startswith("position::") for row in statement[1] if row)
	period_keys = [col["fieldname"] for col in statement[0] if col.get("fieldtype") == "Currency"]
	for account, row in statement_accounts.items():
		original = stock_accounts[account]
		code, title, parent = frappe.db.get_value(
			"Account", account, ["account_number", "account_name", "parent_account"]
		)
		assert row["account_code"] == str(code or "")
		assert row["account_title"] == title
		assert row["parent_account"] == (parent or "")
		assert row["indent"] == original["indent"]
		for key in period_keys:
			assert flt(row.get(key)) == flt(original.get(key))
	sections = [row for row in statement_accounts.values() if row.get("indent") == 1]
	assert sections, "The company chart has no displayed account sections"
	assert any(row.get("statement_total") for row in statement[1] if row)
	assert all(row.get("account_title") for row in statement[1] if not row.get("statement_separator"))
	breakdown = report.execute_script_report(frappe._dict(base, show_account_details="Account Breakdown"))
	assert [row.get("account") for row in breakdown[1] if row] == [
		row.get("account") for row in statement[1] if row
	]
	all_accounts = report.execute_script_report(frappe._dict(base, show_zero_values=1))
	assert not any(row.get("account") in memorandum_accounts for row in all_accounts[1] if row)
	if company == "شرکت اندیشه راه ورسک":
		visible_codes = {
			row["account_code"] for row in all_accounts[1] if row and row.get("statement_account")
		}
		# Neither a missing Account Category nor a questionable chart location may
		# silently remove an account from a report based on the original tree.
		assert {"11502", "21210", "22301", "22302"} <= visible_codes
	growth_filters = frappe._dict(base, selected_view="Growth")
	growth_stock = execute_balance_sheet(growth_filters.copy())
	growth_statement = report.execute_script_report(growth_filters)
	assert growth_statement[3]["data"]["labels"] == growth_stock[3]["data"]["labels"]
	stock_growth_rows = {
		row["account"]: row for row in growth_stock[1]
		if row and row.get("acc_name") is not None and row.get("account") not in memorandum_accounts
	}
	for row in growth_statement[1]:
		if row.get("statement_account"):
			for key in period_keys:
				assert flt(row.get(key)) == flt(stock_growth_rows[row["account"]].get(key))
	return {
		"company": company,
		"periods": statement[3]["data"]["labels"],
		"chart_accounts": len(statement_accounts),
		"growth_view_checked": True,
		"sections": [row["account_title"] for row in sections],
		"sample_account": {
			"code": sections[0]["account_code"], "title": sections[0]["account_title"]
		},
	}


