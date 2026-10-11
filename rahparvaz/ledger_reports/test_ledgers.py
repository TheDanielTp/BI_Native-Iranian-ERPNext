"""Read-only reconciliation of the consolidated report against posted GL."""

from collections import Counter
from decimal import Decimal
from unittest.mock import patch

import frappe
from erpnext.accounts.report.general_ledger.general_ledger import (
	execute as stock_general_ledger,
	get_translated_labels_for_totals,
)

from rahparvaz.ledger_reports.account import _format_consolidated_vouchers
from rahparvaz.ledger_reports.core import amount, order_postings
from rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger import (
	execute as accounting_ledger,
	get_kol_account_options,
)
from rahparvaz.tafsili.reporting import get_max_layers
from rahparvaz.tafsili.sample_data import COMPANY as SAMPLE_COMPANY


def _sample_filters():
	return {
		"company": SAMPLE_COMPANY,
		"from_date": "2026-01-01",
		"to_date": "2027-01-01",
		"include_default_book_entries": 1,
		"show_remarks": 1,
		"show_voucher_totals": 1,
	}


def _sample_selections():
	account = frappe.db.get_value(
		"Account", {"company": SAMPLE_COMPANY, "account_number": "110104"}, "name"
	)
	parent = frappe.db.get_value("Account", account, "parent_account")
	allocation = frappe.db.get_value(
		"GL Entry", {"company": SAMPLE_COMPANY, "account": account,
			"tafsili_allocation": ("is", "set")}, "tafsili_allocation"
	)
	detail = frappe.db.get_value(
		"Tafsili Allocation Detail", {"parent": allocation},
		["tafsili_leaf", "tafsili_group", "layer_number"], as_dict=True,
	)
	assert account and parent and allocation and detail
	return account, parent, detail


def sample_review_selections():
	"""Return approved sample records for manual review on the development site."""
	account, parent, detail = _sample_selections()
	return {"company": SAMPLE_COMPANY, "kol": parent, "moein": account,
		"tafsili_group": detail.tafsili_group, "tafsili_leaf": detail.tafsili_leaf}


def run_smoke_test():
	base = _sample_filters()
	account, parent, detail = _sample_selections()
	_, daybook = accounting_ledger(base)[:2]
	postings = [row for row in daybook if row.get("gl_entry")]
	direct = frappe.db.sql(
		"""select name, debit, credit from `tabGL Entry`
		where company = %s and posting_date between %s and %s and is_cancelled = 0""",
		(SAMPLE_COMPANY, base["from_date"], base["to_date"]), as_dict=True,
	)
	assert Counter(row.gl_entry for row in postings) == Counter(row.name for row in direct)
	for side in ("debit", "credit"):
		assert sum((amount(row[side]) for row in postings), Decimal(0)) == sum(
			(amount(row[side]) for row in direct), Decimal(0)
		)
	assert len([row for row in daybook if row.get("ledger_row_type") == "voucher_total"]) == len(
		{(row.posting_date, row.voucher_type, row.voucher_no) for row in postings}
	)
	from itertools import groupby
	for _voucher, lines in groupby(
		postings, key=lambda row: (row.posting_date, row.voucher_type, row.voucher_no)
	):
		running_difference = Decimal(0)
		for line in lines:
			running_difference += amount(line.debit) - amount(line.credit)
			assert amount(line.voucher_difference) == running_difference
	_, daybook_without_totals = accounting_ledger({
		key: value for key, value in base.items() if key != "show_voucher_totals"
	})[:2]
	assert not any(row.get("ledger_row_type") == "voucher_total" for row in daybook_without_totals)
	assert [row.gl_entry for row in daybook_without_totals if row.get("gl_entry")] == [
		row.gl_entry for row in postings
	]
	assert [
		(row["debit"], row["credit"]) for row in daybook_without_totals
		if row.get("ledger_row_type") == "grand_total"
	] == [
		(row["debit"], row["credit"]) for row in daybook
		if row.get("ledger_row_type") == "grand_total"
	]

	account_results = {}
	_, kol_rows = accounting_ledger({**base, "account": [parent]})[:2]
	_, upstream_kol = stock_general_ledger(frappe._dict({**base, "account": [parent]}))
	kol_postings = [row for row in kol_rows if row.get("ledger_row_type") == "kol_voucher"]
	assert len(kol_postings) == len({
		(row.posting_date, row.voucher_type, row.voucher_no)
		for row in upstream_kol if row.get("gl_entry")
	})
	for side in ("debit", "credit"):
		assert sum((amount(row.get(side)) for row in kol_postings), Decimal(0)) == sum(
			(amount(row.get(side)) for row in upstream_kol if row.get("gl_entry")), Decimal(0)
		)
	account_results["kol"] = len(kol_rows)
	_, moein_rows = accounting_ledger({**base, "account": [account]})[:2]
	_, upstream_moein = stock_general_ledger(frappe._dict({**base, "account": [account]}))
	assert [(r.get("gl_entry"), r.get("debit"), r.get("credit"), r.get("balance")) for r in moein_rows] == [
		(r.get("gl_entry"), r.get("debit"), r.get("credit"), r.get("balance")) for r in upstream_moein
	]
	account_results["moein"] = len(moein_rows)

	tafsili_filters = {
		**base, "tafsili_group": detail.tafsili_group,
		"tafsili_leaf": detail.tafsili_leaf, "show_tafsili_summary_rows": 1,
	}
	_, tafsili_rows = accounting_ledger(tafsili_filters)[:2]
	_, tafsili_without_summaries = accounting_ledger({
		**tafsili_filters, "show_tafsili_summary_rows": 0,
	})[:2]
	assert any(row.get("ledger_row_type") == "opening" for row in tafsili_rows)
	assert any(row.get("ledger_row_type") == "closing" for row in tafsili_rows)
	assert not any(row.get("ledger_row_type") in ("opening", "closing") for row in tafsili_without_summaries)
	assert [
		(row.gl_entry, row.balance, row.debit, row.credit)
		for row in tafsili_rows if row.get("gl_entry")
	] == [
		(row.gl_entry, row.balance, row.debit, row.credit)
		for row in tafsili_without_summaries if row.get("gl_entry")
	]
	selected = [row for row in tafsili_rows if row.get("gl_entry")]
	assert selected
	assert all(frappe.db.exists("Tafsili Allocation Detail", {
		"parent": row.tafsili_allocation, "tafsili_leaf": detail.tafsili_leaf,
	}) for row in selected)
	_, intersection = accounting_ledger({
		**base, "account": [account], "tafsili_leaf": detail.tafsili_leaf,
		"tafsili_group": detail.tafsili_group, "layer_number": detail.layer_number,
	})[:2]
	intersection_postings = [row for row in intersection if row.get("gl_entry")]
	assert intersection_postings
	assert all(row.account == account for row in intersection_postings)
	assert {row.gl_entry for row in intersection_postings} <= {row.gl_entry for row in selected}
	return {
		"company": SAMPLE_COMPANY, "daybook_postings": len(postings),
		"kol_rows": account_results["kol"], "moein_rows": account_results["moein"],
		"tafsili_postings": len(selected), "intersection_postings": len(intersection_postings),
	}


def run_posting_order_test():
	"""Interleaved voucher types retain their own lines in posting order."""
	rows = [frappe._dict(row) for row in [
		{"gl_entry": "A2", "posting_date": "2026-01-01", "voucher_type": "Journal Entry",
			"voucher_no": "A", "creation": "2026-01-01 10:00:02"},
		{"gl_entry": "B1", "posting_date": "2026-01-01", "voucher_type": "Payment Entry",
			"voucher_no": "B", "creation": "2026-01-01 10:00:01"},
		{"gl_entry": "A1", "posting_date": "2026-01-01", "voucher_type": "Journal Entry",
			"voucher_no": "A", "creation": "2026-01-01 10:00:00"},
	]]
	assert [row.gl_entry for row in order_postings(rows)] == ["A1", "A2", "B1"]
	return {"ordered": [row.gl_entry for row in rows]}


def run_registered_smoke_test():
	from frappe.desk.query_report import generate_report_result, get_report_doc, get_script

	report = get_report_doc("Iranian Accounting Ledger")
	assert not report.prepared_report and report.disable_prepared_report_automation
	for obsolete in (
		"Iranian Journal Book", "Iranian General Ledger",
		"Iranian Moein Ledger", "Tafsili Ledger",
	):
		assert not frappe.db.exists("Report", obsolete), obsolete
	script = get_script(report.name)["script"]
	assert "{% include" not in script
	assert 'frappe.query_reports["Iranian Accounting Ledger"]' in script
	assert 'fieldname: "show_voucher_totals"' in script
	assert 'fieldname: "show_tafsili_summary_rows"' in script
	assert 'fieldname: "ledger_type"' in script
	assert "rahparvaz-tafsili-summary-marker" in script
	assert "get_datatable_options(options)" in script
	assert "__rahparvazFitRefresh" in script
	assert "against_account_code" not in script
	assert "against_account_title" not in script
	base = _sample_filters()
	account, parent, detail = _sample_selections()
	cases = {
		"daybook": base,
		"kol": {**base, "account": [parent]},
		"moein": {**base, "account": [account]},
		"tafsili": {**base, "tafsili_leaf": detail.tafsili_leaf},
		"intersection": {**base, "account": [account], "tafsili_leaf": detail.tafsili_leaf},
	}
	results = {}
	layers = get_max_layers(SAMPLE_COMPANY)
	common_columns = [
		"posting_date", "voucher_no", "account_code", "account_title",
		*(field for layer in range(1, layers + 1) for field in (
			f"tafsili_{layer}_code", f"tafsili_{layer}_title"
		)),
		"debit", "credit",
	]
	closing_columns = ["remarks", "voucher_type_title"]
	for kind, filters in cases.items():
		result = generate_report_result(report, filters)
		assert result["columns"] and result["result"], kind
		balance_field = "voucher_difference" if kind == "daybook" else "balance"
		expected_columns = common_columns if kind != "kol" else [
			"posting_date", "voucher_no", "account_code", "account_title", "debit", "credit",
		]
		assert [column["fieldname"] for column in result["columns"]] == [
			*expected_columns, balance_field, *closing_columns,
		], kind
		expected_balance_label = "اختلاف سند" if kind == "daybook" else "مانده"
		assert next(column["label"] for column in result["columns"] if column["fieldname"] == balance_field) == expected_balance_label
		results[kind] = len(result["result"])
	consolidated = generate_report_result(report, {
		**base, "account": [parent], "categorize_by": "Categorize by Voucher (Consolidated)",
		"show_remarks": 1,
	})
	assert not any(column["fieldname"].startswith("tafsili_") for column in consolidated["columns"])
	assert any(row.get("ledger_row_type") == "voucher_total" for row in consolidated["result"])
	results["consolidated"] = len(consolidated["result"])
	return results


def run_imported_company_smoke_test():
	"""Reconcile a full Jalali calendar month of imported Veresk GL."""
	company = frappe.db.get_value(
		"Accounting Import Batch", {"status": "Completed"}, "target_company",
		order_by="completed_at desc",
	)
	assert company
	start, end = "2026-03-21", "2026-04-20"
	_, rows = accounting_ledger({
		"company": company, "from_date": start, "to_date": end,
		"include_default_book_entries": 1,
	})[:2]
	postings = [row for row in rows if row.get("gl_entry")]
	direct = frappe.db.sql(
		"""select name, debit, credit from `tabGL Entry`
		where company = %s and posting_date between %s and %s and is_cancelled = 0""",
		(company, start, end), as_dict=True,
	)
	assert Counter(row.gl_entry for row in postings) == Counter(row.name for row in direct)
	for side in ("debit", "credit"):
		assert sum((amount(row[side]) for row in postings), Decimal(0)) == sum(
			(amount(row[side]) for row in direct), Decimal(0)
		)
	return {"company": company, "month_postings": len(postings)}


def run_group_leaf_reconciliation():
	"""A group with several leaves must never pool their running balances."""
	company = frappe.db.get_value(
		"Accounting Import Batch", {"status": "Completed"}, "target_company",
		order_by="completed_at desc",
	)
	assert company
	start, end = "2026-03-21", "2027-03-20"
	candidates = frappe.db.sql(
		"""select detail.tafsili_group, count(distinct detail.tafsili_leaf) as leaf_count
		from `tabGL Entry` gle
		join `tabTafsili Allocation Detail` detail on detail.parent = gle.tafsili_allocation
		where gle.company = %s and gle.posting_date between %s and %s
			and gle.is_cancelled = 0
		group by detail.tafsili_group
		having count(distinct detail.tafsili_leaf) > 1
		order by leaf_count desc limit 1""",
		(company, start, end), as_dict=True,
	)
	assert candidates, "No imported Tafsili group with multiple posted leaves was found."
	group = candidates[0].tafsili_group
	_, rows = accounting_ledger({
		"company": company, "from_date": start, "to_date": end,
		"tafsili_group": group, "show_tafsili_summary_rows": 1,
		"include_default_book_entries": 1,
	})[:2]
	postings = [row for row in rows if row.get("gl_entry")]
	sections = [row.get("selected_tafsili_leaf") for row in rows if row.get("ledger_row_type") == "tafsili_section"]
	assert len(sections) == len(set(sections)) >= 2
	assert all(row.get("account_title", "").startswith("تفصیلی:") for row in rows
		if row.get("ledger_row_type") == "tafsili_section")
	assert {row.get("selected_tafsili_leaf") for row in postings} <= set(sections)
	direct = frappe.db.sql(
		"""select distinct gle.name, gle.debit, gle.credit
		from `tabGL Entry` gle
		join `tabTafsili Allocation Detail` detail on detail.parent = gle.tafsili_allocation
		where gle.company = %s and gle.posting_date between %s and %s
			and gle.is_cancelled = 0 and coalesce(gle.is_opening, 'No') != 'Yes'
			and detail.tafsili_group = %s""",
		(company, start, end, group), as_dict=True,
	)
	actual_ids = Counter(row.gl_entry for row in postings)
	expected_ids = Counter(row.name for row in direct)
	assert actual_ids == expected_ids, {
		"unexpected": list((actual_ids - expected_ids).elements())[:10],
		"missing": list((expected_ids - actual_ids).elements())[:10],
	}
	for side in ("debit", "credit"):
		assert sum((amount(row.get(side)) for row in postings), Decimal(0)) == sum(
			(amount(row.get(side)) for row in direct), Decimal(0)
		)
	for leaf in sections:
		for account in {row.get("account") for row in postings if row.get("selected_tafsili_leaf") == leaf}:
			segment = [row for row in rows if row.get("selected_tafsili_leaf") == leaf
				and row.get("account") == account]
			opening = next(row for row in segment if row.get("ledger_row_type") == "opening")
			closing = next(row for row in segment if row.get("ledger_row_type") == "closing")
			movement = sum((amount(row.debit) - amount(row.credit)
				for row in segment if row.get("gl_entry")), Decimal(0))
			assert amount(opening.get("balance")) + movement == amount(closing.get("balance"))
	return {"company": company, "group": group, "leaves": len(sections), "postings": len(postings)}


def run_source_line_diagnostic():
	"""Measure how much of the posting order can be recovered from source lines."""
	company = frappe.db.get_value(
		"Accounting Import Batch", {"status": "Completed"}, "target_company",
		order_by="completed_at desc",
	)
	assert company
	coverage = frappe.db.sql(
		"""select voucher_type, count(*) as postings,
			sum(case when voucher_detail_no is not null and voucher_detail_no != '' then 1 else 0 end)
				as source_lines
		from `tabGL Entry`
		where company = %s and is_cancelled = 0
		group by voucher_type order by postings desc""",
		(company,), as_dict=True,
	)
	journal = frappe.db.sql(
		"""select gle.voucher_no, gle.voucher_detail_no, gle.creation, gle.name,
			account.idx as source_idx
		from `tabGL Entry` gle
		left join `tabJournal Entry Account` account
			on account.name = gle.voucher_detail_no
		where gle.company = %s and gle.voucher_type = 'Journal Entry'
			and gle.is_cancelled = 0 and gle.posting_date between %s and %s
		order by gle.posting_date, gle.voucher_no, gle.creation, gle.name""",
		(company, "2026-03-21", "2027-03-20"), as_dict=True,
	)
	from collections import defaultdict
	by_voucher = defaultdict(list)
	for row in journal:
		by_voucher[row.voucher_no].append(row)
	mismatches = 0
	for lines in by_voucher.values():
		if len(lines) > 1 and all(line.source_idx is not None for line in lines):
			mismatches += [line.name for line in lines] != [
				line.name for line in sorted(lines, key=lambda line: (line.source_idx, line.name))
			]
	return {
		"coverage": [dict(row) for row in coverage],
		"journal_postings": len(journal),
		"journal_with_source_idx": sum(row.source_idx is not None for row in journal),
		"vouchers_with_order_mismatch": mismatches,
	}


def run_full_period_reconciliation():
	"""Check a full imported fiscal year and the busiest Kol/Moein against raw GL."""
	company = frappe.db.get_value(
		"Accounting Import Batch", {"status": "Completed"}, "target_company",
		order_by="completed_at desc",
	)
	assert company
	start, end = "2026-03-21", "2027-03-20"
	filters = {
		"company": company, "from_date": start, "to_date": end,
		"include_default_book_entries": 1,
	}
	_, daybook = accounting_ledger(filters)[:2]
	direct = frappe.db.sql(
		"""select name, account, debit, credit, is_opening from `tabGL Entry`
		where company = %s and posting_date between %s and %s and is_cancelled = 0""",
		(company, start, end), as_dict=True,
	)
	postings = [row for row in daybook if row.get("gl_entry")]
	assert Counter(row.gl_entry for row in postings) == Counter(row.name for row in direct)
	for side in ("debit", "credit"):
		assert sum((amount(row.get(side)) for row in postings), Decimal(0)) == sum(
			(amount(row.get(side)) for row in direct), Decimal(0)
		)
	most_used = Counter(row.account for row in direct).most_common(1)
	assert most_used
	moein = most_used[0][0]
	kol = frappe.db.get_value("Account", moein, "parent_account")
	assert kol
	_, kol_rows = accounting_ledger({**filters, "account": [kol]})[:2]
	_, moein_rows = accounting_ledger({**filters, "account": [moein]})[:2]
	from erpnext.accounts.report.general_ledger.general_ledger import get_accounts_with_children
	descendants = get_accounts_with_children([kol])
	for side in ("debit", "credit"):
		assert sum((amount(row.get(side)) for row in kol_rows
			if row.get("ledger_row_type") == "kol_voucher"), Decimal(0)) == sum(
			(amount(row.get(side)) for row in direct if row.account in descendants
				and row.is_opening != "Yes"), Decimal(0)
		)
	kol_opening = next(row for row in kol_rows if row.get("ledger_row_type") == "opening")
	kol_closing = next(row for row in kol_rows if row.get("ledger_row_type") == "closing")
	kol_movements = [row for row in kol_rows if row.get("ledger_row_type") == "kol_voucher"]
	assert amount(kol_opening["balance"]) + sum((
		amount(row.get("debit")) - amount(row.get("credit")) for row in kol_movements
	), Decimal(0)) == amount(kol_closing["balance"])
	assert any(row.get("gl_entry") for row in moein_rows)
	return {"company": company, "fiscal_postings": len(postings),
		"kol_vouchers": len(kol_movements), "moein_postings": len([
			row for row in moein_rows if row.get("gl_entry")
		])}


def run_volume_inventory():
	"""Read-only inventory for deciding whether the interactive report scales."""
	return [dict(row) for row in frappe.db.sql(
		"""select company, count(*) as postings, min(posting_date) as first_date,
			max(posting_date) as last_date
		from `tabGL Entry` where is_cancelled = 0
		group by company order by postings desc""", as_dict=True,
	)]


def run_large_company_benchmark():
	"""Exercise a full-year interactive daybook without returning its rows to CLI."""
	from time import perf_counter

	company = frappe.db.sql(
		"""select company from `tabGL Entry` where is_cancelled = 0
		group by company order by count(*) desc limit 1""", as_list=True,
	)[0][0]
	start, end = "2024-06-21", "2025-06-21"
	begin = perf_counter()
	_, rows = accounting_ledger({
		"company": company, "from_date": start, "to_date": end,
		"include_default_book_entries": 1,
	})[:2]
	elapsed = perf_counter() - begin
	postings = [row for row in rows if row.get("gl_entry")]
	direct = frappe.db.sql(
		"""select count(*) as count, sum(debit) as debit, sum(credit) as credit
		from `tabGL Entry` where company = %s and is_cancelled = 0
			and posting_date between %s and %s""",
		(company, start, end), as_dict=True,
	)[0]
	assert len(postings) == direct.count
	for side in ("debit", "credit"):
		assert sum((amount(row.get(side)) for row in postings), Decimal(0)) == amount(direct[side])
	return {"company": company, "postings": len(postings), "seconds": round(elapsed, 2)}


def run_upstream_modes_smoke_test():
	"""Account modes preserve postings while tailoring voucher presentation."""
	base = {**_sample_filters(), "show_remarks": 1}
	account, parent, _detail = _sample_selections()
	checked = []
	for category in (
		"", "Categorize by Voucher", "Categorize by Voucher (Consolidated)",
		"Categorize by Account", "Categorize by Party",
	):
		filters = {**base, "account": [parent], "categorize_by": category}
		result = accounting_ledger(filters)
		_, rows = result[:2]
		_, upstream = stock_general_ledger(frappe._dict(filters.copy()))
		if not category:
			kol_postings = [r for r in rows if r.get("ledger_row_type") == "kol_voucher"]
			assert len(kol_postings) == len({
				(r.posting_date, r.voucher_type, r.voucher_no)
				for r in upstream if r.get("gl_entry")
			})
			for side in ("debit", "credit"):
				assert sum((amount(r.get(side)) for r in kol_postings), Decimal(0)) == sum(
					(amount(r.get(side)) for r in upstream if r.get("gl_entry")), Decimal(0)
				)
		elif category == "Categorize by Voucher":
			# Only ERPNext's blank separators are removed. Posting amounts and
			# running balances are left untouched.
			assert [
				(r.get("gl_entry"), r.get("debit"), r.get("credit"), r.get("balance"))
				for r in rows if r.get("gl_entry")
			] == [
				(r.get("gl_entry"), r.get("debit"), r.get("credit"), r.get("balance"))
				for r in upstream if r.get("gl_entry")
			]
			voucher_totals = [r for r in rows if r.get("ledger_row_type") == "voucher_total"]
			assert voucher_totals
			assert all(r.account_title == "جمع ردیف‌های نمایش‌داده‌شده" and r.voucher_no for r in voucher_totals)
			upstream_totals = [
				r for r in upstream if r.get("account") == get_translated_labels_for_totals()["total"]
			][:-1]
			assert [tuple(r.get(field) for field in ("debit", "credit", "balance")) for r in voucher_totals] == [
				tuple(r.get(field) for field in ("debit", "credit", "balance")) for r in upstream_totals
			]
			assert not any(not any(r.get(field) for field in (
				"account", "posting_date", "voucher_no", "gl_entry", "debit", "credit",
			)) for r in rows)
		elif category == "Categorize by Voucher (Consolidated)":
			assert not any(column["fieldname"].startswith("tafsili_") for column in result[0])
			assert Counter(r.get("gl_entry") for r in rows if r.get("gl_entry")) == Counter(
				r.get("gl_entry") for r in upstream if r.get("gl_entry")
			)
			assert sorted(
				(r.get("gl_entry"), r.get("debit"), r.get("credit"))
				for r in rows if r.get("gl_entry")
			) == sorted(
				(r.get("gl_entry"), r.get("debit"), r.get("credit"))
				for r in upstream if r.get("gl_entry")
			)
			voucher_totals = [r for r in rows if r.get("ledger_row_type") == "voucher_total"]
			assert voucher_totals
			assert len(voucher_totals) == len({
				(r.get("posting_date"), r.get("voucher_type"), r.get("voucher_no"))
				for r in rows if r.get("gl_entry")
			})
			assert all(r.get("account_title") == "جمع ردیف‌های نمایش‌داده‌شده" and r.get("voucher_no") for r in voucher_totals)
			assert any(r.get("ledger_row_type") == "grand_total" and r.get("account_title") == "جمع کل" for r in rows)
			for side in ("debit", "credit"):
				assert sum((amount(r.get(side)) for r in voucher_totals), Decimal(0)) == sum(
					(amount(r.get(side)) for r in rows if r.get("gl_entry")), Decimal(0)
				)
			for index, row in enumerate(rows):
				if row.get("ledger_row_type") == "voucher_total":
					assert index and rows[index - 1].get("voucher_no") == row.get("voucher_no")
			assert [
				(r.get("debit"), r.get("credit"))
				for r in rows if r.get("account") == get_translated_labels_for_totals()["total"]
			] == [
				(r.get("debit"), r.get("credit"))
				for r in upstream if r.get("account") == get_translated_labels_for_totals()["total"]
			]
		else:
			assert [(r.get("gl_entry"), r.get("debit"), r.get("credit"), r.get("balance")) for r in rows] == [
				(r.get("gl_entry"), r.get("debit"), r.get("credit"), r.get("balance")) for r in upstream
			], category
		checked.append(category or "Detailed")
	return {"modes": checked, "sample_account": account}


def run_account_remarks_smoke_test():
	"""A populated GL remark must survive the account-selected query path."""
	entry = frappe.db.sql(
		"""select name, company, account, posting_date, remarks from `tabGL Entry`
		where is_cancelled = 0 and remarks is not null and remarks != '' limit 1""",
		as_dict=True,
	)
	assert entry, "No GL Entry with a description is available for this check."
	entry = entry[0]
	_, rows = accounting_ledger({
		"company": entry.company, "account": [entry.account],
		"from_date": str(entry.posting_date), "to_date": str(entry.posting_date),
		"include_default_book_entries": 1, "show_remarks": 1,
	})[:2]
	matching = next(row for row in rows if row.get("gl_entry") == entry.name)
	assert matching.get("remarks") and entry.remarks.startswith(matching.remarks)
	return {"gl_entry": entry.name, "description_length": len(matching.remarks)}


def run_consolidated_order_smoke_test():
	"""Interleaved vouchers stay intact and their displayed balances follow order."""
	rows = [
		{"account": "'Opening'", "balance": 5},
		{"gl_entry": "B1", "posting_date": "2026-01-02", "voucher_type": "Journal Entry",
			"voucher_no": "B", "debit": 200, "credit": 0, "presentation_currency": "IRR"},
		{"gl_entry": "A1", "posting_date": "2026-01-01", "voucher_type": "Journal Entry",
			"voucher_no": "A", "debit": 100, "credit": 0, "presentation_currency": "IRR"},
		{"gl_entry": "B2", "posting_date": "2026-01-02", "voucher_type": "Journal Entry",
			"voucher_no": "B", "debit": 0, "credit": 50, "presentation_currency": "IRR"},
		{"account": "'Total'", "debit": 300, "credit": 50},
	]
	result = _format_consolidated_vouchers(rows)
	assert [row.get("gl_entry") or row.get("ledger_row_type") for row in result[1:-1]] == [
		"A1", "voucher_total", "B1", "B2", "voucher_total",
	]
	assert [(row.get("debit"), row.get("credit"), row.get("balance")) for row in result
		if row.get("ledger_row_type") == "voucher_total"] == [(100, 0, 105), (200, 50, 255)]
	assert result[-1]["debit"] == 300 and result[-1]["credit"] == 50
	return {"voucher_totals": 2, "closing_balance": 255}


def run_filter_consistency_smoke_test():
	"""Check that visible cross-mode controls have corresponding data effects."""
	base = _sample_filters()
	account, _parent, detail = _sample_selections()
	group_filters = {**base, "tafsili_group": detail.tafsili_group}
	_, group_rows = accounting_ledger(group_filters)[:2]
	group_postings = [row for row in group_rows if row.get("gl_entry")]
	assert group_postings
	assert all(frappe.db.exists("Tafsili Allocation Detail", {
		"parent": row.tafsili_allocation, "tafsili_group": detail.tafsili_group,
	}) for row in group_postings)
	_, intersection = accounting_ledger({**group_filters, "account": [account]})[:2]
	assert all(row.account == account for row in intersection if row.get("gl_entry"))

	without_remarks_columns, without_remarks = accounting_ledger({
		**base, "show_remarks": 0,
	})[:2]
	with_remarks_columns, with_remarks = accounting_ledger(base)[:2]
	assert "remarks" in {column["fieldname"] for column in without_remarks_columns}
	assert "remarks" in {column["fieldname"] for column in with_remarks_columns}
	assert [row.gl_entry for row in without_remarks if row.get("gl_entry")] == [
		row.gl_entry for row in with_remarks if row.get("gl_entry")
	]
	assert all(not row.get("remarks") for row in without_remarks if row.get("gl_entry"))
	remarked = frappe.db.sql(
		"""select name, company, posting_date from `tabGL Entry`
		where is_cancelled = 0 and remarks is not null and remarks != '' limit 1""",
		as_dict=True,
	)[0]
	remark_filters = {
		"company": remarked.company, "from_date": str(remarked.posting_date),
		"to_date": str(remarked.posting_date), "include_default_book_entries": 1,
	}
	_, hidden = accounting_ledger({**remark_filters, "show_remarks": 0})[:2]
	_, shown = accounting_ledger({**remark_filters, "show_remarks": 1})[:2]
	assert not next(row for row in hidden if row.get("gl_entry") == remarked.name).get("remarks")
	assert next(row for row in shown if row.get("gl_entry") == remarked.name).get("remarks")

	dimension_columns, _ = accounting_ledger({**base, "include_dimensions": 1})[:2]
	assert {"project", "cost_center"} <= {column["fieldname"] for column in dimension_columns}
	assert "tafsili_allocation" not in {column["fieldname"] for column in dimension_columns}
	transaction_columns, _ = accounting_ledger({**base, "add_values_in_transaction_currency": 1})[:2]
	assert {"debit_in_transaction_currency", "credit_in_transaction_currency", "transaction_currency"} <= {
		column["fieldname"] for column in transaction_columns
	}
	return {"group_postings": len(group_postings), "intersection_postings": len([
		row for row in intersection if row.get("gl_entry")
	])}


def run_presentation_currency_smoke_test():
	"""Presentation currency must change both amounts and labels in custom views."""
	import erpnext.accounts.report.utils as report_utils

	base = {**_sample_filters(), "presentation_currency": "USD"}
	_account, _parent, detail = _sample_selections()
	report_utils.__exchange_rates.clear()
	try:
		with patch.object(report_utils, "get_exchange_rate", return_value=1000):
			daybook_columns, daybook = accounting_ledger(base)[:2]
			tafsili_columns, tafsili = accounting_ledger({
				**base, "tafsili_group": detail.tafsili_group,
				"tafsili_leaf": detail.tafsili_leaf,
			})[:2]
	finally:
		report_utils.__exchange_rates.clear()
	assert any(row.get("gl_entry") and row.get("debit") == 1 for row in daybook)
	assert all(row.get("presentation_currency") == "USD" for row in daybook if row.get("gl_entry"))
	assert any(row.get("gl_entry") and row.get("debit") == 1 for row in tafsili)
	assert daybook_columns[0]["fieldname"] == tafsili_columns[0]["fieldname"] == "posting_date"
	return {"daybook_postings": len([row for row in daybook if row.get("gl_entry")]),
		"tafsili_postings": len([row for row in tafsili if row.get("gl_entry")])}


def run_cross_company_filter_test():
	"""A selected account or Tafsili identity may never cross the company boundary."""
	base = _sample_filters()
	other_account = frappe.db.get_value(
		"Account", {"company": ("!=", SAMPLE_COMPANY), "is_group": 0}, "name"
	)
	other_group = frappe.db.get_value(
		"Tafsili Group", {"company": ("!=", SAMPLE_COMPANY)}, "name"
	)
	other_leaf = frappe.db.get_value(
		"Tafsili Leaf", {"company": ("!=", SAMPLE_COMPANY)}, "name"
	)
	assert other_account and other_group and other_leaf
	for fieldname, value in (
		("account", [other_account]),
		("tafsili_group", other_group),
		("tafsili_leaf", other_leaf),
	):
		try:
			accounting_ledger({**base, fieldname: value})
		except frappe.ValidationError:
			continue
		raise AssertionError(f"Cross-company {fieldname} filter was accepted")
	return {"rejected_filters": 3}


def run_kol_extra_columns_test():
	"""Kol's optional fields must describe the aggregate, not an arbitrary line."""
	_account, parent, _detail = _sample_selections()
	filters = {**_sample_filters(), "account": [parent],
		"add_values_in_transaction_currency": 1, "include_dimensions": 1}
	columns, rows = accounting_ledger(filters)[:2]
	assert {"transaction_currency", "debit_in_transaction_currency",
		"credit_in_transaction_currency", "project", "cost_center"} <= {
		column["fieldname"] for column in columns
	}
	children = frappe.get_all(
		"Account", filters={"company": SAMPLE_COMPANY, "parent_account": parent},
		pluck="name", limit_page_length=0,
	)
	for row in (item for item in rows if item.get("ledger_row_type") == "kol_voucher"):
		lines = frappe.get_all(
			"GL Entry", filters={"company": SAMPLE_COMPANY, "account": ("in", children),
				"voucher_type": row["voucher_type"], "voucher_no": row["voucher_no"],
				"posting_date": row["posting_date"], "is_cancelled": 0},
			fields=["transaction_currency", "debit_in_transaction_currency",
				"credit_in_transaction_currency", "project", "cost_center"],
			limit_page_length=0,
		)
		assert lines
		for fieldname in ("project", "cost_center"):
			values = {line.get(fieldname) for line in lines}
			assert row.get(fieldname) == (next(iter(values)) if len(values) == 1 else None)
		currencies = {line.transaction_currency for line in lines}
		if len(currencies) == 1 and next(iter(currencies)):
			assert row["transaction_currency"] == next(iter(currencies))
			for side in ("debit", "credit"):
				assert amount(row.get(f"{side}_in_transaction_currency")) == sum(
					(amount(line.get(f"{side}_in_transaction_currency")) for line in lines),
					Decimal(0),
				)
		else:
			assert not row.get("transaction_currency")
	return {"voucher_rows": len([row for row in rows if row.get("ledger_row_type") == "kol_voucher"])}


def run_complete_reconciliation_suite():
	"""Read-only acceptance checks for the four views and shared filters."""
	return {
		"sample": run_smoke_test(),
		"installed": run_registered_smoke_test(),
		"imported_month": run_imported_company_smoke_test(),
		"tafsili_group": run_group_leaf_reconciliation(),
		"account_categories": run_upstream_modes_smoke_test(),
		"account_remarks": run_account_remarks_smoke_test(),
		"posting_order": run_posting_order_test(),
		"consolidated_order": run_consolidated_order_smoke_test(),
		"filters": run_filter_consistency_smoke_test(),
		"presentation_currency": run_presentation_currency_smoke_test(),
		"company_boundary": run_cross_company_filter_test(),
		"kol_extra_columns": run_kol_extra_columns_test(),
		"ledger_modes": run_ledger_mode_test(),
		"filter_script": run_ledger_filter_script_test(),
	}


def run_ledger_mode_test():
	"""Explicit mode selection must match the established four ledger results."""
	base = _sample_filters()
	moein, kol, detail = _sample_selections()
	cases = {
		"Journal": base,
		"Kol": {**base, "account": [kol]},
		"Moein": {**base, "account": [moein]},
		"Tafsili": {**base, "tafsili_group": detail.tafsili_group,
			"tafsili_leaf": detail.tafsili_leaf, "show_tafsili_summary_rows": 1},
	}
	result = {}
	for ledger_type, filters in cases.items():
		implicit = accounting_ledger(filters)
		explicit = accounting_ledger({**filters, "ledger_type": ledger_type})
		assert [column.get("fieldname") for column in implicit[0]] == [
			column.get("fieldname") for column in explicit[0]
		]
		assert implicit[1] == explicit[1], ledger_type
		result[ledger_type] = len(explicit[1])

	kol_number = frappe.db.get_value("Account", kol, "account_number")
	assert kol in {option["value"] for option in get_kol_account_options(SAMPLE_COMPANY, kol_number)}
	for ledger_type in ("Kol", "Moein", "Tafsili"):
		columns, rows, message = accounting_ledger({**base, "ledger_type": ledger_type})
		assert not columns and not rows and message
	for invalid in (
		{**base, "ledger_type": "Kol", "account": [moein]},
		{**base, "ledger_type": "Moein", "account": [kol]},
		{**base, "ledger_type": "Unknown"},
	):
		try:
			accounting_ledger(invalid)
		except Exception:
			pass
		else:
			raise AssertionError(f"Invalid ledger selection was accepted: {invalid['ledger_type']}")
	return result


def run_ledger_filter_script_test():
	"""Compile the inherited report script and check the mode-aware controls."""
	import subprocess

	from frappe.desk.query_report import get_script

	script = get_script("Iranian Accounting Ledger")["script"]
	assert "{% include" not in script
	for marker in (
		'fieldname: "ledger_type"',
		'ledger_type === "Kol"',
		'ledger_type === "Moein"',
		'ledger_type === "Tafsili"',
		'get_kol_account_options',
	):
		assert marker in script, marker
	check = subprocess.run(["node", "--check", "-"], input=script,
		text=True, capture_output=True, check=False)
	assert check.returncode == 0, check.stderr
	return {"compiled_syntax": True, "four_ledger_options": True}
