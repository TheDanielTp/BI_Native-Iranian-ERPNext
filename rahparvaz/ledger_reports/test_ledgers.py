"""Read-only reconciliation of the consolidated report against posted GL."""

import json
from collections import Counter
from contextlib import contextmanager
from decimal import Decimal
from functools import wraps
from unittest.mock import patch

import frappe
from erpnext.accounts.report.general_ledger.general_ledger import (
	execute as stock_general_ledger,
)
from erpnext.accounts.report.general_ledger.general_ledger import (
	get_translated_labels_for_totals,
)

from rahparvaz.ledger_reports import columns as column_layout
from rahparvaz.ledger_reports.account import _format_consolidated_vouchers
from rahparvaz.ledger_reports.columns import TRANSACTION_FIELDS
from rahparvaz.ledger_reports.core import amount, order_postings
from rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger import (
	execute as accounting_ledger,
)
from rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger import (
	get_group_account_options,
)
from rahparvaz.tafsili.reporting import get_max_layers
from rahparvaz.tafsili.sample_data import COMPANY as SAMPLE_COMPANY


@contextmanager
def _clean_layouts():
	"""Run a check on default columns, then give the user's own saved layouts back unchanged.

	The checks run as the site's own user, whose real column choices would otherwise
	change what a "default" view is, and could be overwritten by a check.
	"""
	stored = column_layout._read_layouts()
	column_layout._write_layouts({})
	try:
		yield
	finally:
		column_layout._write_layouts(stored)


@contextmanager
def _layout(book, company, show=(), hide=(), order=None):
	"""Store a column layout for the current user for the duration of a check."""
	previous = column_layout._read_layouts().get(book)
	explicit = {**{name: True for name in show}, **{name: False for name in hide}}
	column_layout.save_column_layout(book, company, json.dumps(order or []), json.dumps(explicit))
	try:
		yield
	finally:
		layouts = column_layout._read_layouts()
		if previous:
			layouts[book] = previous
		else:
			layouts.pop(book, None)
		column_layout._write_layouts(layouts)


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
	account = frappe.db.get_value("Account", {"company": SAMPLE_COMPANY, "account_number": "110104"}, "name")
	parent = frappe.db.get_value("Account", account, "parent_account")
	leaf = frappe.db.get_value(
		"GL Entry", {"company": SAMPLE_COMPANY, "account": account, "tafsili_1": ("is", "set")}, "tafsili_1"
	)
	assert account and parent and leaf
	# Layer 1 of the sample account: its leaf, the leaf's group.
	detail = frappe._dict(
		tafsili_leaf=leaf,
		layer_number=1,
		tafsili_group=frappe.db.get_value("Tafsili Leaf", leaf, "tafsili_group"),
	)
	return account, parent, detail


def sample_review_selections():
	"""Return approved sample records for manual review on the development site."""
	account, parent, detail = _sample_selections()
	return {
		"company": SAMPLE_COMPANY,
		"kol": parent,
		"moein": account,
		"tafsili_group": detail.tafsili_group,
		"tafsili_leaf": detail.tafsili_leaf,
	}


def run_smoke_test():
	base = _sample_filters()
	account, parent, detail = _sample_selections()
	_, daybook = accounting_ledger(base)[:2]
	postings = [row for row in daybook if row.get("gl_entry")]
	direct = frappe.db.sql(
		"""select name, debit, credit from `tabGL Entry`
		where company = %s and posting_date between %s and %s and is_cancelled = 0""",
		(SAMPLE_COMPANY, base["from_date"], base["to_date"]),
		as_dict=True,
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
	_, daybook_without_totals = accounting_ledger(
		{key: value for key, value in base.items() if key != "show_voucher_totals"}
	)[:2]
	assert not any(row.get("ledger_row_type") == "voucher_total" for row in daybook_without_totals)
	assert [row.gl_entry for row in daybook_without_totals if row.get("gl_entry")] == [
		row.gl_entry for row in postings
	]
	assert [
		(row["debit"], row["credit"])
		for row in daybook_without_totals
		if row.get("ledger_row_type") == "grand_total"
	] == [(row["debit"], row["credit"]) for row in daybook if row.get("ledger_row_type") == "grand_total"]

	account_results = {}
	_, kol_rows = accounting_ledger({**base, "account": [parent]})[:2]
	_, upstream_kol = stock_general_ledger(frappe._dict({**base, "account": [parent]}))
	kol_postings = [row for row in kol_rows if row.get("ledger_row_type") == "kol_voucher"]
	assert len(kol_postings) == len(
		{(row.posting_date, row.voucher_type, row.voucher_no) for row in upstream_kol if row.get("gl_entry")}
	)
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
		**base,
		"tafsili_group": detail.tafsili_group,
		"tafsili_leaf": detail.tafsili_leaf,
		"show_tafsili_summary_rows": 1,
	}
	_, tafsili_rows = accounting_ledger(tafsili_filters)[:2]
	_, tafsili_without_summaries = accounting_ledger(
		{
			**tafsili_filters,
			"show_tafsili_summary_rows": 0,
		}
	)[:2]
	assert any(row.get("ledger_row_type") == "opening" for row in tafsili_rows)
	assert any(row.get("ledger_row_type") == "closing" for row in tafsili_rows)
	assert not any(row.get("ledger_row_type") in ("opening", "closing") for row in tafsili_without_summaries)
	assert [
		(row.gl_entry, row.balance, row.debit, row.credit) for row in tafsili_rows if row.get("gl_entry")
	] == [
		(row.gl_entry, row.balance, row.debit, row.credit)
		for row in tafsili_without_summaries
		if row.get("gl_entry")
	]
	selected = [row for row in tafsili_rows if row.get("gl_entry")]
	assert selected
	assert all(
		detail.tafsili_leaf in {row.get(f"tafsili_{layer}") for layer in range(1, 5)} for row in selected
	)
	_, intersection = accounting_ledger(
		{
			**base,
			"account": [account],
			"tafsili_leaf": detail.tafsili_leaf,
			"tafsili_group": detail.tafsili_group,
			"layer_number": detail.layer_number,
		}
	)[:2]
	intersection_postings = [row for row in intersection if row.get("gl_entry")]
	assert intersection_postings
	assert all(row.account == account for row in intersection_postings)
	assert {row.gl_entry for row in intersection_postings} <= {row.gl_entry for row in selected}
	return {
		"company": SAMPLE_COMPANY,
		"daybook_postings": len(postings),
		"kol_rows": account_results["kol"],
		"moein_rows": account_results["moein"],
		"tafsili_postings": len(selected),
		"intersection_postings": len(intersection_postings),
	}


def run_posting_order_test():
	"""Interleaved voucher types retain their own lines in posting order."""
	rows = [
		frappe._dict(row)
		for row in [
			{
				"gl_entry": "A2",
				"posting_date": "2026-01-01",
				"voucher_type": "Journal Entry",
				"voucher_no": "A",
				"creation": "2026-01-01 10:00:02",
			},
			{
				"gl_entry": "B1",
				"posting_date": "2026-01-01",
				"voucher_type": "Payment Entry",
				"voucher_no": "B",
				"creation": "2026-01-01 10:00:01",
			},
			{
				"gl_entry": "A1",
				"posting_date": "2026-01-01",
				"voucher_type": "Journal Entry",
				"voucher_no": "A",
				"creation": "2026-01-01 10:00:00",
			},
		]
	]
	assert [row.gl_entry for row in order_postings(rows)] == ["A1", "A2", "B1"]
	return {"ordered": [row.gl_entry for row in rows]}


def run_registered_smoke_test():
	from frappe.desk.query_report import generate_report_result, get_report_doc, get_script

	# No report of the app may turn into a background (prepared) report: their JSON switches the automation off.
	# (ERPNext's statements that the app adapts: localization.test_standard_reports.check_financial_statements_live.)
	reports = frappe.get_all(
		"Report",
		filters={"module": ("in", frappe.get_module_list("rahparvaz")), "report_type": "Script Report"},
		pluck="name",
	)
	assert reports
	for name in reports:
		flags = frappe.db.get_value("Report", name, ["prepared_report", "disable_prepared_report_automation"])
		assert flags == (0, 1), (name, flags)
	report = get_report_doc("Iranian Accounting Ledger")
	for obsolete in (
		"Iranian Journal Book",
		"Iranian General Ledger",
		"Iranian Moein Ledger",
		"Tafsili Ledger",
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
	tafsili_columns = [
		field
		for layer in range(1, layers + 1)
		for field in (f"tafsili_{layer}_code", f"tafsili_{layer}_title")
	]
	# Default view of each book. Moein and Kol name their one account in the filters,
	# so its columns are optional there, and the daybook's line names the Moein only;
	# party, source number and status appear only when rows have values for them.
	closing = ["remarks", "voucher_type_title"]
	defaults = {
		"daybook": [
			"posting_date",
			"voucher_no",
			"account_code",
			"account_title",
			*tafsili_columns,
			"debit",
			"credit",
			*closing,
		],
		"kol": ["posting_date", "voucher_no", "debit", "credit", "balance", "balance_side", *closing],
		"moein": [
			"posting_date",
			"voucher_no",
			*tafsili_columns,
			"debit",
			"credit",
			"balance",
			"balance_side",
			*closing,
		],
		"tafsili": [
			"posting_date",
			"voucher_no",
			"account_code",
			"account_title",
			*tafsili_columns,
			"debit",
			"credit",
			"balance",
			"balance_side",
			*closing,
		],
	}
	defaults["intersection"] = defaults["tafsili"]
	for kind, filters in cases.items():
		result = generate_report_result(report, filters)
		assert result["columns"] and result["result"], kind
		assert [column["fieldname"] for column in result["columns"]] == defaults[kind], kind
		if kind != "daybook":
			assert (
				next(column["label"] for column in result["columns"] if column["fieldname"] == "balance")
				== "مانده"
			)
		results[kind] = len(result["result"])
	consolidated = generate_report_result(
		report,
		{
			**base,
			"account": [parent],
			"categorize_by": "Categorize by Voucher (Consolidated)",
			"show_remarks": 1,
		},
	)
	assert not any(column["fieldname"].startswith("tafsili_") for column in consolidated["columns"])
	assert any(row.get("ledger_row_type") == "voucher_total" for row in consolidated["result"])
	results["consolidated"] = len(consolidated["result"])
	return results


def run_imported_company_smoke_test():
	"""Reconcile a full Jalali calendar month of imported Veresk GL."""
	company = frappe.db.get_value(
		"Accounting Import Batch",
		{"status": "Completed"},
		"target_company",
		order_by="completed_at desc",
	)
	assert company
	start, end = "2026-03-21", "2026-04-20"
	_, rows = accounting_ledger(
		{
			"company": company,
			"from_date": start,
			"to_date": end,
			"include_default_book_entries": 1,
		}
	)[:2]
	postings = [row for row in rows if row.get("gl_entry")]
	direct = frappe.db.sql(
		"""select name, debit, credit from `tabGL Entry`
		where company = %s and posting_date between %s and %s and is_cancelled = 0""",
		(company, start, end),
		as_dict=True,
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
		"Accounting Import Batch",
		{"status": "Completed"},
		"target_company",
		order_by="completed_at desc",
	)
	assert company
	start, end = "2026-03-21", "2027-03-20"
	per_layer = " union all ".join(
		f"""select leaf.tafsili_group, gle.tafsili_{layer} as tafsili_leaf from `tabGL Entry` gle
		join `tabTafsili Leaf` leaf on leaf.name = gle.tafsili_{layer}
		where gle.company = %(company)s and gle.posting_date between %(start)s and %(end)s and gle.is_cancelled = 0"""
		for layer in range(1, 5)
	)
	candidates = frappe.db.sql(
		f"""select tafsili_group, count(distinct tafsili_leaf) as leaf_count from ({per_layer}) postings
		group by tafsili_group having count(distinct tafsili_leaf) > 1
		order by leaf_count desc limit 1""",
		{"company": company, "start": start, "end": end},
		as_dict=True,
	)
	assert candidates, "No imported Tafsili group with multiple posted leaves was found."
	group = candidates[0].tafsili_group
	_, rows = accounting_ledger(
		{
			"company": company,
			"from_date": start,
			"to_date": end,
			"tafsili_group": group,
			"show_tafsili_summary_rows": 1,
			"include_default_book_entries": 1,
		}
	)[:2]
	postings = [row for row in rows if row.get("gl_entry")]
	sections = [
		row.get("selected_tafsili_leaf") for row in rows if row.get("ledger_row_type") == "tafsili_section"
	]
	assert len(sections) == len(set(sections)) >= 2
	assert all(
		row.get("remarks", "").startswith("تفصیلی:")
		for row in rows
		if row.get("ledger_row_type") == "tafsili_section"
	)
	assert {row.get("selected_tafsili_leaf") for row in postings} <= set(sections)
	in_group = " or ".join(
		f"gle.tafsili_{layer} in (select name from `tabTafsili Leaf` where tafsili_group = %(group)s)"
		for layer in range(1, 5)
	)
	direct = frappe.db.sql(
		f"""select distinct gle.name, gle.debit, gle.credit
		from `tabGL Entry` gle
		where gle.company = %(company)s and gle.posting_date between %(start)s and %(end)s
			and gle.is_cancelled = 0 and coalesce(gle.is_opening, 'No') != 'Yes'
			and ({in_group})""",
		{"company": company, "start": start, "end": end, "group": group},
		as_dict=True,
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
			segment = [
				row
				for row in rows
				if row.get("selected_tafsili_leaf") == leaf and row.get("account") == account
			]
			opening = next(row for row in segment if row.get("ledger_row_type") == "opening")
			closing = next(row for row in segment if row.get("ledger_row_type") == "closing")
			movement = sum(
				(amount(row.debit) - amount(row.credit) for row in segment if row.get("gl_entry")), Decimal(0)
			)
			assert amount(opening.get("balance")) + movement == amount(closing.get("balance"))
	return {"company": company, "group": group, "leaves": len(sections), "postings": len(postings)}


def run_source_line_diagnostic():
	"""Measure how much of the posting order can be recovered from source lines."""
	company = frappe.db.get_value(
		"Accounting Import Batch",
		{"status": "Completed"},
		"target_company",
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
		(company,),
		as_dict=True,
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
		(company, "2026-03-21", "2027-03-20"),
		as_dict=True,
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
		"Accounting Import Batch",
		{"status": "Completed"},
		"target_company",
		order_by="completed_at desc",
	)
	assert company
	start, end = "2026-03-21", "2027-03-20"
	filters = {
		"company": company,
		"from_date": start,
		"to_date": end,
		"include_default_book_entries": 1,
	}
	_, daybook = accounting_ledger(filters)[:2]
	direct = frappe.db.sql(
		"""select name, account, debit, credit, is_opening from `tabGL Entry`
		where company = %s and posting_date between %s and %s and is_cancelled = 0""",
		(company, start, end),
		as_dict=True,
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
		assert sum(
			(amount(row.get(side)) for row in kol_rows if row.get("ledger_row_type") == "kol_voucher"),
			Decimal(0),
		) == sum(
			(
				amount(row.get(side))
				for row in direct
				if row.account in descendants and row.is_opening != "Yes"
			),
			Decimal(0),
		)
	kol_opening = next(row for row in kol_rows if row.get("ledger_row_type") == "opening")
	kol_closing = next(row for row in kol_rows if row.get("ledger_row_type") == "closing")
	kol_movements = [row for row in kol_rows if row.get("ledger_row_type") == "kol_voucher"]
	assert amount(kol_opening["balance"]) + sum(
		(amount(row.get("debit")) - amount(row.get("credit")) for row in kol_movements), Decimal(0)
	) == amount(kol_closing["balance"])
	assert any(row.get("gl_entry") for row in moein_rows)
	return {
		"company": company,
		"fiscal_postings": len(postings),
		"kol_vouchers": len(kol_movements),
		"moein_postings": len([row for row in moein_rows if row.get("gl_entry")]),
	}


def run_volume_inventory():
	"""Read-only inventory for deciding whether the interactive report scales."""
	return [
		dict(row)
		for row in frappe.db.sql(
			"""select company, count(*) as postings, min(posting_date) as first_date,
			max(posting_date) as last_date
		from `tabGL Entry` where is_cancelled = 0
		group by company order by postings desc""",
			as_dict=True,
		)
	]


def run_large_company_benchmark():
	"""Exercise a full-year interactive daybook without returning its rows to CLI."""
	from time import perf_counter

	company = frappe.db.sql(
		"""select company from `tabGL Entry` where is_cancelled = 0
		group by company order by count(*) desc limit 1""",
		as_list=True,
	)[0][0]
	start, end = "2024-06-21", "2025-06-21"
	begin = perf_counter()
	_, rows = accounting_ledger(
		{
			"company": company,
			"from_date": start,
			"to_date": end,
			"include_default_book_entries": 1,
		}
	)[:2]
	elapsed = perf_counter() - begin
	postings = [row for row in rows if row.get("gl_entry")]
	direct = frappe.db.sql(
		"""select count(*) as count, sum(debit) as debit, sum(credit) as credit
		from `tabGL Entry` where company = %s and is_cancelled = 0
			and posting_date between %s and %s""",
		(company, start, end),
		as_dict=True,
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
		"",
		"Categorize by Voucher",
		"Categorize by Voucher (Consolidated)",
		"Categorize by Account",
		"Categorize by Party",
	):
		filters = {**base, "account": [parent], "categorize_by": category}
		result = accounting_ledger(filters)
		_, rows = result[:2]
		_, upstream = stock_general_ledger(frappe._dict(filters.copy()))
		if not category:
			kol_postings = [r for r in rows if r.get("ledger_row_type") == "kol_voucher"]
			assert len(kol_postings) == len(
				{(r.posting_date, r.voucher_type, r.voucher_no) for r in upstream if r.get("gl_entry")}
			)
			for side in ("debit", "credit"):
				assert sum((amount(r.get(side)) for r in kol_postings), Decimal(0)) == sum(
					(amount(r.get(side)) for r in upstream if r.get("gl_entry")), Decimal(0)
				)
		elif category == "Categorize by Voucher":
			# Only ERPNext's blank separators are removed. Posting amounts and
			# running balances are left untouched.
			assert [
				(r.get("gl_entry"), r.get("debit"), r.get("credit"), r.get("balance"))
				for r in rows
				if r.get("gl_entry")
			] == [
				(r.get("gl_entry"), r.get("debit"), r.get("credit"), r.get("balance"))
				for r in upstream
				if r.get("gl_entry")
			]
			voucher_totals = [r for r in rows if r.get("ledger_row_type") == "voucher_total"]
			assert voucher_totals
			assert all(r.remarks == "جمع ردیف‌های نمایش‌داده‌شده" and r.voucher_no for r in voucher_totals)
			upstream_totals = [
				r for r in upstream if r.get("account") == get_translated_labels_for_totals()["total"]
			][:-1]
			assert [
				tuple(r.get(field) for field in ("debit", "credit", "balance")) for r in voucher_totals
			] == [tuple(r.get(field) for field in ("debit", "credit", "balance")) for r in upstream_totals]
			assert not any(
				not any(
					r.get(field)
					for field in (
						"account",
						"posting_date",
						"voucher_no",
						"gl_entry",
						"debit",
						"credit",
					)
				)
				for r in rows
			)
		elif category == "Categorize by Voucher (Consolidated)":
			assert not any(column["fieldname"].startswith("tafsili_") for column in result[0])
			assert Counter(r.get("gl_entry") for r in rows if r.get("gl_entry")) == Counter(
				r.get("gl_entry") for r in upstream if r.get("gl_entry")
			)
			assert sorted(
				(r.get("gl_entry"), r.get("debit"), r.get("credit")) for r in rows if r.get("gl_entry")
			) == sorted(
				(r.get("gl_entry"), r.get("debit"), r.get("credit")) for r in upstream if r.get("gl_entry")
			)
			voucher_totals = [r for r in rows if r.get("ledger_row_type") == "voucher_total"]
			assert voucher_totals
			assert len(voucher_totals) == len(
				{
					(r.get("posting_date"), r.get("voucher_type"), r.get("voucher_no"))
					for r in rows
					if r.get("gl_entry")
				}
			)
			assert all(
				r.get("remarks") == "جمع ردیف‌های نمایش‌داده‌شده" and r.get("voucher_no") for r in voucher_totals
			)
			assert any(
				r.get("ledger_row_type") == "grand_total" and r.get("remarks") == "جمع کل" for r in rows
			)
			for side in ("debit", "credit"):
				assert sum((amount(r.get(side)) for r in voucher_totals), Decimal(0)) == sum(
					(amount(r.get(side)) for r in rows if r.get("gl_entry")), Decimal(0)
				)
			for index, row in enumerate(rows):
				if row.get("ledger_row_type") == "voucher_total":
					assert index and rows[index - 1].get("voucher_no") == row.get("voucher_no")
			assert [
				(r.get("debit"), r.get("credit"))
				for r in rows
				if r.get("account") == get_translated_labels_for_totals()["total"]
			] == [
				(r.get("debit"), r.get("credit"))
				for r in upstream
				if r.get("account") == get_translated_labels_for_totals()["total"]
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
	_, rows = accounting_ledger(
		{
			"company": entry.company,
			"account": [entry.account],
			"from_date": str(entry.posting_date),
			"to_date": str(entry.posting_date),
			"include_default_book_entries": 1,
			"show_remarks": 1,
		}
	)[:2]
	matching = next(row for row in rows if row.get("gl_entry") == entry.name)
	assert matching.get("remarks") and entry.remarks.startswith(matching.remarks)
	return {"gl_entry": entry.name, "description_length": len(matching.remarks)}


def run_consolidated_order_smoke_test():
	"""Interleaved vouchers stay intact and their displayed balances follow order."""
	rows = [
		{"account": "'Opening'", "balance": 5},
		{
			"gl_entry": "B1",
			"posting_date": "2026-01-02",
			"voucher_type": "Journal Entry",
			"voucher_no": "B",
			"debit": 200,
			"credit": 0,
			"presentation_currency": "IRR",
		},
		{
			"gl_entry": "A1",
			"posting_date": "2026-01-01",
			"voucher_type": "Journal Entry",
			"voucher_no": "A",
			"debit": 100,
			"credit": 0,
			"presentation_currency": "IRR",
		},
		{
			"gl_entry": "B2",
			"posting_date": "2026-01-02",
			"voucher_type": "Journal Entry",
			"voucher_no": "B",
			"debit": 0,
			"credit": 50,
			"presentation_currency": "IRR",
		},
		{"account": "'Total'", "debit": 300, "credit": 50},
	]
	result = _format_consolidated_vouchers(rows)
	assert [row.get("gl_entry") or row.get("ledger_row_type") for row in result[1:-1]] == [
		"A1",
		"voucher_total",
		"B1",
		"B2",
		"voucher_total",
	]
	assert [
		(row.get("debit"), row.get("credit"), row.get("balance"))
		for row in result
		if row.get("ledger_row_type") == "voucher_total"
	] == [(100, 0, 105), (200, 50, 255)]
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
	assert all(
		any(
			frappe.db.get_value("Tafsili Leaf", row.get(f"tafsili_{layer}"), "tafsili_group")
			== detail.tafsili_group
			for layer in range(1, 5)
			if row.get(f"tafsili_{layer}")
		)
		for row in group_postings
	)
	_, intersection = accounting_ledger({**group_filters, "account": [account]})[:2]
	assert all(row.account == account for row in intersection if row.get("gl_entry"))

	# The description column is part of every balance book and of the daybook's default.
	columns, _rows = accounting_ledger(base)[:2]
	assert "remarks" in {column["fieldname"] for column in columns}
	remarked = frappe.db.sql(
		"""select name, company, posting_date from `tabGL Entry`
		where is_cancelled = 0 and remarks is not null and remarks != '' limit 1""",
		as_dict=True,
	)[0]
	_, shown = accounting_ledger(
		{
			"company": remarked.company,
			"from_date": str(remarked.posting_date),
			"to_date": str(remarked.posting_date),
			"include_default_book_entries": 1,
		}
	)[:2]
	assert next(row for row in shown if row.get("gl_entry") == remarked.name).get("remarks")

	# Dimension and transaction-currency columns are offered, hidden until chosen.
	hidden = {column["fieldname"] for column in columns}
	assert not hidden & {"project", "cost_center", "transaction_currency"}
	with _layout("Journal", SAMPLE_COMPANY, show=("project", "cost_center", *TRANSACTION_FIELDS)):
		dimension_columns, _ = accounting_ledger({**base, "ledger_type": "Journal"})[:2]
	names = {column["fieldname"] for column in dimension_columns}
	assert {"project", "cost_center", *TRANSACTION_FIELDS} <= names
	assert "tafsili_allocation" not in names
	return {
		"group_postings": len(group_postings),
		"intersection_postings": len([row for row in intersection if row.get("gl_entry")]),
	}


def run_presentation_currency_smoke_test():
	"""Presentation currency must change both amounts and labels in custom views."""
	import erpnext.accounts.report.utils as report_utils

	base = {**_sample_filters(), "presentation_currency": "USD"}
	_account, _parent, detail = _sample_selections()
	report_utils.__exchange_rates.clear()
	try:
		with patch.object(report_utils, "get_exchange_rate", return_value=1000):
			daybook_columns, daybook = accounting_ledger(base)[:2]
			tafsili_columns, tafsili = accounting_ledger(
				{
					**base,
					"tafsili_group": detail.tafsili_group,
					"tafsili_leaf": detail.tafsili_leaf,
				}
			)[:2]
	finally:
		report_utils.__exchange_rates.clear()
	assert any(row.get("gl_entry") and row.get("debit") == 1 for row in daybook)
	assert all(row.get("presentation_currency") == "USD" for row in daybook if row.get("gl_entry"))
	assert any(row.get("gl_entry") and row.get("debit") == 1 for row in tafsili)
	assert daybook_columns[0]["fieldname"] == tafsili_columns[0]["fieldname"] == "posting_date"
	return {
		"daybook_postings": len([row for row in daybook if row.get("gl_entry")]),
		"tafsili_postings": len([row for row in tafsili if row.get("gl_entry")]),
	}


def run_cross_company_filter_test():
	"""A selected account or Tafsili identity may never cross the company boundary."""
	base = _sample_filters()
	other_account = frappe.db.get_value("Account", {"company": ("!=", SAMPLE_COMPANY), "is_group": 0}, "name")
	other_group = frappe.db.get_value("Tafsili Group", {"company": ("!=", SAMPLE_COMPANY)}, "name")
	other_leaf = frappe.db.get_value("Tafsili Leaf", {"company": ("!=", SAMPLE_COMPANY)}, "name")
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
	filters = {**_sample_filters(), "account": [parent]}
	with _layout("Kol", SAMPLE_COMPANY, show=("project", "cost_center", *TRANSACTION_FIELDS)):
		columns, rows = accounting_ledger(filters)[:2]
	assert {
		"transaction_currency",
		"debit_in_transaction_currency",
		"credit_in_transaction_currency",
		"project",
		"cost_center",
	} <= {column["fieldname"] for column in columns}
	children = frappe.get_all(
		"Account",
		filters={"company": SAMPLE_COMPANY, "parent_account": parent},
		pluck="name",
		limit_page_length=0,
	)
	for row in (item for item in rows if item.get("ledger_row_type") == "kol_voucher"):
		lines = frappe.get_all(
			"GL Entry",
			filters={
				"company": SAMPLE_COMPANY,
				"account": ("in", children),
				"voucher_type": row["voucher_type"],
				"voucher_no": row["voucher_no"],
				"posting_date": row["posting_date"],
				"is_cancelled": 0,
			},
			fields=[
				"transaction_currency",
				"debit_in_transaction_currency",
				"credit_in_transaction_currency",
				"project",
				"cost_center",
			],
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


def run_opening_period_test():
	"""A period's Moein opening must exclude opening entries dated after the period."""
	import datetime

	row = frappe.db.sql(
		"""select company, account from `tabGL Entry`
		where is_opening = 'Yes' and is_cancelled = 0
		group by company, account having count(distinct posting_date) >= 2
		order by count(*) desc limit 1""",
		as_dict=True,
	)
	if not row:
		return {"skipped": "no account has opening entries on two dates"}
	company, account = row[0].company, row[0].account
	latest = frappe.db.sql(
		"""select max(posting_date) from `tabGL Entry`
		where company = %s and account = %s and is_opening = 'Yes' and is_cancelled = 0""",
		(company, account),
	)[0][0]
	start, end = latest - datetime.timedelta(days=200), latest - datetime.timedelta(days=1)
	parent = frappe.db.get_value("Account", account, "parent_account")
	base = {
		"company": company,
		"from_date": str(start),
		"to_date": str(end),
		"include_default_book_entries": 1,
	}

	def net(accounts, operator, day):
		return amount(
			frappe.db.sql(
				f"""select coalesce(sum(debit - credit), 0) from `tabGL Entry`
			where company = %s and account in %s and is_cancelled = 0
				and (finance_book is null or finance_book = '') and posting_date {operator} %s""",
				(company, accounts, day),
			)[0][0]
		)

	children = frappe.get_all("Account", filters={"parent_account": parent}, pluck="name")
	checked = {}
	for ledger_type, selected, accounts in (
		("Moein", account, (account,)),
		("Kol", parent, tuple(children)),
	):
		in_period_openings = frappe.db.count(
			"GL Entry",
			{
				"company": company,
				"account": ("in", accounts),
				"is_opening": "Yes",
				"is_cancelled": 0,
				"posting_date": ("between", [start, end]),
			},
		)
		rows = accounting_ledger({**base, "ledger_type": ledger_type, "account": [selected]})[1]
		opening = next(r for r in rows if r.get("ledger_row_type") == "opening")
		closing = next(r for r in rows if r.get("ledger_row_type") == "closing")
		assert amount(closing["balance"]) == net(accounts, "<=", end), (ledger_type, closing["balance"])
		if not in_period_openings:
			assert amount(opening["balance"]) == net(accounts, "<", start), (ledger_type, opening["balance"])
		checked[ledger_type] = float(closing["balance"])
	return {"company": company, "account": account, "period": [str(start), str(end)], **checked}


def run_journal_branch_test():
	"""The daybook may filter by account but must refuse another book's leftovers."""
	base = _sample_filters()
	moein, _kol, detail = _sample_selections()
	assert accounting_ledger({**base, "ledger_type": "Journal"})[1]
	filtered = accounting_ledger({**base, "ledger_type": "Journal", "account": [moein]})[1]
	assert filtered and {r["account"] for r in filtered if r.get("gl_entry")} == {moein}
	for stale in (
		{"tafsili_leaf": detail.tafsili_leaf},
		{"tafsili_group": detail.tafsili_group},
		{"categorize_by": "Categorize by Voucher"},
	):
		try:
			accounting_ledger({**base, "ledger_type": "Journal", **stale})
		except frappe.ValidationError:
			continue
		raise AssertionError(f"Journal accepted a leftover filter: {list(stale)}")
	return {"rejected_filters": 3}


def run_remarks_length_test():
	"""The Accounts Settings remarks limit applies to every own-SQL view."""
	from rahparvaz.ledger_reports.core import get_postings

	company = frappe.db.get_value(
		"Accounting Import Batch",
		{"status": "Completed"},
		"target_company",
		order_by="completed_at desc",
	)
	filters = frappe._dict(
		{
			"company": company,
			"from_date": "2026-03-21",
			"to_date": "2026-04-20",
			"include_default_book_entries": 1,
		}
	)
	real = frappe.get_single_value

	def limited_setting(doctype, fieldname, *args, **kwargs):
		if (doctype, fieldname) == ("Accounts Settings", "general_ledger_remarks_length"):
			return 10
		return real(doctype, fieldname, *args, **kwargs)

	with patch("frappe.get_single_value", limited_setting):
		limited = get_postings(filters)
	assert limited and all(len(entry.remarks or "") <= 10 for entry in limited)
	assert any(len(entry.remarks or "") == 10 for entry in limited)
	return {"postings": len(limited)}


def _imported_company():
	return frappe.db.get_value(
		"Accounting Import Batch",
		{"status": "Completed"},
		"target_company",
		order_by="completed_at desc",
	)


def _journal_filters(**extra):
	return {
		"company": _imported_company(),
		"from_date": "2019-01-01",
		"to_date": "2026-12-31",
		"include_default_book_entries": 1,
		"show_voucher_totals": 1,
		"show_remarks": 1,
		"ledger_type": "Journal",
		**extra,
	}


def _journal_lines(**extra):
	return [row for row in accounting_ledger(_journal_filters(**extra))[1] if row.get("gl_entry")]


def _live_entries(where="", params=()):
	"""Names of non-cancelled GL rows in the test window, from direct SQL."""
	return {
		row[0]
		for row in frappe.db.sql(
			f"""select name from `tabGL Entry`
		where company = %s and posting_date between '2019-01-01' and '2026-12-31'
			and is_cancelled = 0 and (finance_book is null or finance_book = '') {where}""",
			(_imported_company(), *params),
		)
	}


def run_journal_kol_columns_test():
	"""The Kol is available in the daybook, before the Moein, but hidden by default."""
	company = _imported_company()
	default_fields = [c["fieldname"] for c in accounting_ledger(_journal_filters())[0]]
	assert not {"kol_code", "kol_title"} & set(default_fields)
	with _layout("Journal", company, show=("kol_code", "kol_title")):
		columns, rows = accounting_ledger(_journal_filters())[:2]
	fields = [column["fieldname"] for column in columns]
	start = fields.index("kol_code")
	assert fields[start : start + 4] == ["kol_code", "kol_title", "account_code", "account_title"]
	labels = {column["fieldname"]: column["label"] for column in columns}
	assert (labels["kol_code"], labels["kol_title"], labels["account_code"], labels["account_title"]) == (
		"کد کل",
		"عنوان کل",
		"کد معین",
		"عنوان معین",
	)
	lines = [row for row in rows if row.get("gl_entry")]
	assert lines
	parents = {}
	for line in lines:
		if line.account not in parents:
			parent = frappe.db.get_value("Account", line.account, "parent_account")
			parents[line.account] = frappe.db.get_value("Account", parent, ["account_number", "account_name"])
		assert (line.kol_code, line.kol_title) == tuple(parents[line.account]), line.account
	# Other books never offer the Kol columns.
	_moein, _kol, _detail = _sample_selections()
	for book in ("Moein", "Kol", "Tafsili"):
		assert "kol_code" not in {c["fieldname"] for c in column_layout.build_catalog(book, 1)}
	return {"accounts_checked": len(parents)}


def run_cancelled_status_test():
	"""Cancelled vouchers show their original and reversal lines, each marked."""
	from rahparvaz.ledger_reports.journal import CANCELLED_LABEL, REVERSAL_LABEL

	company = _imported_company()
	plain_columns = accounting_ledger(_journal_filters())[0]
	assert "entry_status" not in [column["fieldname"] for column in plain_columns]
	columns, rows = accounting_ledger(_journal_filters(show_cancelled_entries=1))[:2]
	rows = [frappe._dict(row) for row in rows]
	fields = [column["fieldname"] for column in columns]
	assert fields.index("entry_status") > fields.index("voucher_no")
	lines = [row for row in rows if row.get("gl_entry")]
	direct = frappe.db.sql(
		"""select count(*) total,
			sum(is_cancelled = 1 and remarks != concat('On cancellation of ', voucher_no)) originals,
			sum(is_cancelled = 1 and remarks = concat('On cancellation of ', voucher_no)) reversals
		from `tabGL Entry`
		where company = %s and posting_date between '2019-01-01' and '2026-12-31'
			and (finance_book is null or finance_book = '')""",
		company,
		as_dict=True,
	)[0]
	status = Counter(line.entry_status for line in lines)
	assert len(lines) == direct.total
	assert status[CANCELLED_LABEL] == direct.originals and status[REVERSAL_LABEL] == direct.reversals
	assert status[""] == direct.total - direct.originals - direct.reversals
	assert direct.originals and direct.reversals
	assert all(line.entry_status == "" for line in lines if not line.is_cancelled)
	# ERPNext merges similar lines when it writes the reversal, so the two kinds can
	# differ in number; every cancelled voucher has its original lines. Reversals that do
	# not balance are a property of the imported data, so they are reported, not asserted.
	per_voucher = {}
	reversal_sums = {}
	for line in lines:
		if line.is_cancelled:
			per_voucher.setdefault(line.voucher_no, Counter())[line.entry_status] += 1
			if line.entry_status == REVERSAL_LABEL:
				debit, credit = reversal_sums.get(line.voucher_no, (amount(0), amount(0)))
				reversal_sums[line.voucher_no] = (debit + amount(line.debit), credit + amount(line.credit))
	# A voucher cancelled outside ERPNext's cancel flow can have no reversal lines at all.
	assert all(c[CANCELLED_LABEL] for c in per_voucher.values())
	assert reversal_sums
	unbalanced_reversals = sum(
		1 for debit, credit in reversal_sums.values() if abs(debit - credit) >= Decimal("0.01")
	)
	cancelled_totals = [
		row for row in rows if row.get("ledger_row_type") == "voucher_total" and row.voucher_no in per_voucher
	]
	assert cancelled_totals and all(
		row.account_title == "جمع ردیف‌های نمایش‌داده‌شده" for row in cancelled_totals
	)
	grand = next(row for row in rows if row.get("ledger_row_type") == "grand_total")
	assert "ابطال‌شده" in grand.account_title
	return {
		"cancelled_vouchers": len(per_voucher),
		"originals": int(direct.originals),
		"reversals": int(direct.reversals),
		"unbalanced_reversal_vouchers": unbalanced_reversals,
	}


def run_journal_filters_test():
	"""Every added Journal filter selects exactly what direct SQL selects."""
	from rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger import (
		fiscal_year_query,
	)

	company = _imported_company()
	everything = _live_entries()
	assert Counter(line.gl_entry for line in _journal_lines()) == Counter(everything)
	checked = {}

	# Description search: substring, and % and _ are literal characters.
	sample = next(line.remarks for line in _journal_lines() if line.remarks and len(line.remarks) > 12)
	term = sample[2:9]
	expected = _live_entries("and remarks like %s", (f"%{term}%",))
	got = {line.gl_entry for line in _journal_lines(remarks_search=term)}
	assert got == expected and got and got != everything
	for literal in ("%", "_"):
		expected = _live_entries("and instr(remarks, %s) > 0", (literal,))
		assert {l.gl_entry for l in _journal_lines(remarks_search=literal)} == expected, literal
	checked["remarks"] = len(got)

	# Recorded by: GL owner.
	owner = frappe.db.get_value("GL Entry", {"company": company}, "owner")
	assert {l.gl_entry for l in _journal_lines(recorded_by=owner)} == _live_entries(
		"and owner = %s", (owner,)
	)
	assert not _journal_lines(recorded_by="nobody@example.invalid")

	# Amount range on the larger side of a line, from either bound or both.
	amounts = sorted(max(l.debit or 0, l.credit or 0) for l in _journal_lines())
	low, high = amounts[len(amounts) // 3], amounts[2 * len(amounts) // 3]
	for bounds, where, params in (
		({"min_amount": low}, "and greatest(debit, credit) >= %s", (low,)),
		({"max_amount": high}, "and greatest(debit, credit) <= %s", (high,)),
		(
			{"min_amount": low, "max_amount": high},
			"and greatest(debit, credit) between %s and %s",
			(low, high),
		),
	):
		got = {l.gl_entry for l in _journal_lines(**bounds)}
		assert got == _live_entries(where, params), bounds
	checked["amount"] = len(got)

	# Account: a Kol includes its Moein children; only those lines are listed.
	kol = frappe.db.get_value("Account", _journal_lines()[0].account, "parent_account")
	children = frappe.get_all("Account", filters={"parent_account": kol}, pluck="name")
	rows = [frappe._dict(row) for row in accounting_ledger(_journal_filters(account=[kol]))[1]]
	got = {r.gl_entry for r in rows if r.get("gl_entry")}
	assert got == _live_entries("and account in %s", (tuple(children),))
	totals = [r for r in rows if r.get("ledger_row_type") == "voucher_total"]
	assert totals and all(r.account_title == "جمع ردیف‌های نمایش‌داده‌شده" for r in totals)
	unfiltered = [
		frappe._dict(r)
		for r in accounting_ledger(_journal_filters())[1]
		if r.get("ledger_row_type") == "voucher_total"
	]
	assert all(r.account_title == "جمع سند" for r in unfiltered)
	checked["account"] = len(got)

	# Filters combine by intersection.
	both = {l.gl_entry for l in _journal_lines(remarks_search=term, min_amount=low, account=[kol])}
	assert both == (
		{l.gl_entry for l in _journal_lines(remarks_search=term)}
		& {l.gl_entry for l in _journal_lines(min_amount=low)}
		& got
	)

	# The other books refuse these filters instead of ignoring them.
	moein, parent, _detail = _sample_selections()
	for ledger_type, extra in (("Moein", {"account": [moein]}), ("Kol", {"account": [parent]})):
		for name, value in (
			("remarks_search", "x"),
			("recorded_by", "Administrator"),
			("min_amount", 1),
			("max_amount", 9),
		):
			try:
				accounting_ledger({**_sample_filters(), "ledger_type": ledger_type, **extra, name: value})
			except frappe.ValidationError:
				continue
			raise AssertionError(f"{ledger_type} accepted {name}")

	# Fiscal year picker: global years plus those listing the company; none disabled.
	options = {row[0] for row in fiscal_year_query("Fiscal Year", "", "name", 0, 100, {"company": company})}
	assert "1404-1405" in options and "1403-1404 صندوق" not in options
	assert not (options & set(frappe.get_all("Fiscal Year", filters={"disabled": 1}, pluck="name")))
	assert fiscal_year_query("Fiscal Year", "", "name", 0, 100, {}) == []
	fund = {
		row[0]
		for row in fiscal_year_query(
			"Fiscal Year", "", "name", 0, 100, {"company": "موسسه صندوق پس انداز کارکنان راه آهن"}
		)
	}
	assert "1403-1404 صندوق" in fund
	checked["fiscal_years"] = len(options)
	return checked


def run_extra_columns_test():
	"""Dr/Cr indicator, party and source-document columns appear only when meaningful."""
	from rahparvaz.ledger_reports.columns import apply_layout, build_catalog
	from rahparvaz.ledger_reports.extras import balance_side

	assert (balance_side(5), balance_side(-5), balance_side(0), balance_side(0.001)) == (
		"بد",
		"بس",
		"--",
		"--",
	)
	catalog = build_catalog("Moein", 0)
	plain, rows = apply_layout("Moein", catalog, [{"balance": -3, "ledger_row_type": "closing"}])
	names = [c["fieldname"] for c in plain]
	assert names.index("balance_side") == names.index("balance") + 1
	assert rows[0]["balance_side"] == "بس"
	assert "party" not in names and "source_document_number" not in names
	with_party, _rows = apply_layout(
		"Moein", catalog, [{"party_type": "Customer", "party": "C1", "balance": 1}]
	)
	names = [c["fieldname"] for c in with_party]
	assert names.index("party_type") + 1 == names.index("party") < names.index("debit")
	assert "balance_side" in names

	moein, kol, detail = _sample_selections()
	for filters in (
		{"account": [moein]},
		{"account": [kol]},
		{"tafsili_leaf": detail.tafsili_leaf, "tafsili_group": detail.tafsili_group},
	):
		columns, rows = accounting_ledger({**_sample_filters(), **filters})[:2]
		fields = [c["fieldname"] for c in columns]
		assert fields.index("balance_side") == fields.index("balance") + 1
		for row in rows:
			if row.get("balance") is not None:
				assert row.get("balance_side") in ("بد", "بس", "--"), row
	columns, rows = accounting_ledger(_journal_filters(from_date="2026-03-21", to_date="2026-04-20"))[:2]
	assert "source_document_number" in [c["fieldname"] for c in columns]
	assert any(r.get("source_document_number") for r in rows if r.get("gl_entry"))
	return {"checked": True}


def run_voucher_difference_test():
	"""The voucher difference is computed always and shown only when chosen."""
	from itertools import groupby

	company = _imported_company()
	default_columns, _rows = accounting_ledger(_journal_filters())[:2]
	assert "voucher_difference" not in [c["fieldname"] for c in default_columns]
	with _layout("Journal", company, show=("voucher_difference",)):
		columns, rows = accounting_ledger(_journal_filters())[:2]
	rows = [frappe._dict(row) for row in rows]
	fields = [c["fieldname"] for c in columns]
	assert fields.index("voucher_difference") == fields.index("credit") + 1
	totals = {
		row.voucher_no: row.voucher_difference
		for row in rows
		if row.get("ledger_row_type") == "voucher_total"
	}
	for voucher, lines in groupby(
		[row for row in rows if row.get("gl_entry")], key=lambda row: row.voucher_no
	):
		lines = list(lines)
		assert lines[-1].voucher_difference == totals[voucher]
	grand = next(row for row in rows if row.get("ledger_row_type") == "grand_total")
	assert amount(grand.voucher_difference) == amount(grand.debit) - amount(grand.credit)
	return {"vouchers": len(totals)}


def run_column_catalog_test():
	"""Mandatory, default and label rules of every book's catalog."""
	from rahparvaz.ledger_reports.columns import BOOKS, MANDATORY, build_catalog, resolve

	checked = {}
	for book in BOOKS:
		catalog = build_catalog(book, 2)
		names = [column["fieldname"] for column in catalog]
		assert len(names) == len(set(names)), book
		assert set(MANDATORY[book]) <= set(names), book
		assert {c["fieldname"] for c in catalog if c["mandatory"]} == set(MANDATORY[book])
		assert all(
			column["label"] and column["group"] and column["default"] in ("always", "never", "auto")
			for column in catalog
		)
		# Mandatory columns are never hidden by default rules or by a stored layout.
		_order, state = resolve(book, catalog)
		assert all(state[name] is True for name in MANDATORY[book])
		checked[book] = len(names)
	# The label host of total, opening and closing rows cannot be hidden.
	assert "account_title" in MANDATORY["Journal"]
	assert all("remarks" in MANDATORY[book] for book in ("Moein", "Kol", "Tafsili"))
	# One-account books have no Tafsili or party columns where they cannot apply.
	assert not [c for c in build_catalog("Kol", 2) if c["fieldname"].startswith("tafsili_")]
	assert [c for c in build_catalog("Moein", 2) if c["fieldname"].startswith("tafsili_")]
	assert "tafsili_allocation" not in {c["fieldname"] for c in build_catalog("Journal", 2)}
	return checked


def run_column_layout_test():
	"""Saved layouts reorder and hide columns on the server, per user and per book."""
	company = _imported_company()
	filters = _journal_filters(from_date="2025-03-21", to_date="2026-03-20")

	def fields(book_filters=None, **extra):
		return [c["fieldname"] for c in accounting_ledger({**(book_filters or filters), **extra})[0]]

	default = fields()
	assert "remarks" in default and not {"kol_code", "voucher_difference"} & set(default)
	mandatory = set(column_layout.MANDATORY["Journal"])

	# Hide optional columns, show a hidden one, and try to hide mandatory ones.
	with _layout(
		"Journal",
		company,
		show=("voucher_difference", "kol_code"),
		hide=("remarks", "debit", "account_title"),
	):
		custom = fields()
		assert "kol_code" in custom and "kol_title" not in custom and "remarks" not in custom
		assert "voucher_difference" in custom
		assert mandatory <= set(custom)  # the attempt to hide debit/account_title is ignored
		# Hidden descriptions are not shipped either.
		rows = accounting_ledger(filters)[1]
		assert not any("remarks" in row for row in rows)

	# Reordering: the stored order is followed, new catalog columns find their place.
	reversed_order = list(reversed(default))
	with _layout("Journal", company, order=reversed_order):
		assert fields() == reversed_order
	every = [c["fieldname"] for c in column_layout.get_column_layout("Journal", company)["columns"]]
	with _layout("Journal", company, order=[name for name in every if name != "remarks"]):
		order = fields()
		# A column the stored order never saw lands after its default predecessor.
		assert order.index("remarks") == order.index("credit") + 1
	with _layout("Journal", company, order=["no_such_column", *default]):
		assert fields() == default  # unknown names are ignored

	# The layout is per book: saving one for the Journal leaves Kol alone.
	_moein, kol, _detail = _sample_selections()
	kol_filters = {**_sample_filters(), "account": [kol], "ledger_type": "Kol"}
	kol_default = fields(kol_filters)
	with _layout("Journal", SAMPLE_COMPANY, hide=("remarks",)):
		assert fields(kol_filters) == kol_default

	# Reset forgets it; a stored layout is also in the database, not only the cache.
	column_layout.save_column_layout("Journal", company, json.dumps(default), json.dumps({"kol_code": True}))
	stored = frappe.db.sql(
		"select data from `__UserSettings` where user = %s and doctype = %s",
		(frappe.session.user, column_layout.SETTINGS_KEY),
	)[0][0]
	assert "kol_code" in stored
	assert "kol_code" in fields()
	response = column_layout.reset_column_layout("Journal", company)
	assert not response["customized"] and fields() == default

	# The editor's data: all allowed columns in order, with mandatory and group info.
	layout = column_layout.get_column_layout("Journal", company)
	assert [c["fieldname"] for c in layout["columns"]][:2] == ["posting_date", "voucher_no"]
	assert {c["fieldname"] for c in layout["columns"] if c["mandatory"]} == mandatory
	assert all(c["group"] for c in layout["columns"])
	automatic = {c["fieldname"] for c in layout["columns"] if c["automatic"]}
	assert {"party", "party_type"} <= automatic
	for bad in ("Nonsense",):
		try:
			column_layout.get_column_layout(bad, company)
		except frappe.ValidationError:
			continue
		raise AssertionError("An unknown book was accepted")

	# Export and print re-run the report: they must see the same columns as the table.
	from frappe.desk.query_report import run

	with _layout("Journal", company, hide=("voucher_type_title",), show=("voucher_difference",)):
		exported = run("Iranian Accounting Ledger", json.dumps(filters))
		assert [c["fieldname"] for c in exported["columns"]] == fields()
		assert "voucher_type_title" not in [c["fieldname"] for c in exported["columns"]]
	return {"default_columns": len(default)}


def run_row_labels_test():
	"""Opening, total and section labels sit in a column the user cannot hide."""
	moein, kol, detail = _sample_selections()
	base = _sample_filters()
	for book, filters in (
		("Moein", {"account": [moein]}),
		("Kol", {"account": [kol]}),
		("Tafsili", {"tafsili_leaf": detail.tafsili_leaf, "show_tafsili_summary_rows": 1}),
	):
		columns, rows = accounting_ledger({**base, **filters, "ledger_type": book})[:2]
		assert "remarks" in [c["fieldname"] for c in columns], book
		summary_types = {
			"opening",
			"closing",
			"account_total",
			"voucher_total",
			"grand_total",
			"tafsili_section",
		}
		labelled = [r for r in rows if r.get("ledger_row_type") in summary_types]
		assert labelled and all(r.get("remarks") for r in labelled), book
		if book == "Moein":
			assert all(not r.get("account_title") for r in labelled)
			assert {r["remarks"] for r in labelled if r["ledger_row_type"] in ("opening", "closing")} <= {
				"مانده اول دوره",
				"مانده پایان دوره",
			}
			assert not any("اختتامیه" in r["remarks"] for r in labelled)
	company = _imported_company()
	rows = accounting_ledger(_journal_filters(from_date="2025-03-21", to_date="2026-03-20"))[1]
	assert all(
		r.get("account_title") for r in rows if r.get("ledger_row_type") in ("voucher_total", "grand_total")
	)
	# Tafsili group sections: the heading is in the description column.
	_, group_rows = accounting_ledger(
		{**base, "ledger_type": "Tafsili", "tafsili_group": detail.tafsili_group}
	)[:2]
	sections = [r for r in group_rows if r.get("ledger_row_type") == "tafsili_section"]
	assert sections and all(r["remarks"].startswith("تفصیلی:") for r in sections)
	return {"labelled": True, "company": company}


def run_moein_transaction_columns_test():
	"""Asking for transaction-currency columns must work through ERPNext's own totals."""
	company = _imported_company()
	account = frappe.db.get_value("GL Entry", {"company": company, "is_cancelled": 0}, "account")
	filters = {
		"company": company,
		"from_date": "2025-03-21",
		"to_date": "2026-03-20",
		"include_default_book_entries": 1,
		"account": [account],
		"ledger_type": "Moein",
	}
	plain = accounting_ledger(filters)[0]
	assert not set(TRANSACTION_FIELDS) & {c["fieldname"] for c in plain}
	for category in ("", "Categorize by Voucher (Consolidated)"):
		with _layout("Moein", company, show=TRANSACTION_FIELDS):
			columns, rows = accounting_ledger({**filters, "categorize_by": category})[:2]
		assert set(TRANSACTION_FIELDS) <= {c["fieldname"] for c in columns}
		assert any(row.get("gl_entry") for row in rows)
	return {"account": account}


def run_group_ledger_test():
	"""The Kol ledger accepts any group account: every level, roots included."""
	company = _imported_company()
	start, end = "2025-03-21", "2026-03-20"
	base = {
		"company": company,
		"from_date": start,
		"to_date": end,
		"include_default_book_entries": 1,
		"ledger_type": "Kol",
	}
	# Memorandum (انتظامی) groups belong to their own ledger and are never offered.
	groups = frappe.get_all(
		"Account",
		filters={"company": company, "is_group": 1, "is_memorandum": 0},
		fields=["name", "lft", "rgt", "parent_account"],
		order_by="lft",
		limit_page_length=0,
	)
	assert groups and any(not group.parent_account for group in groups)  # a root is among them
	assert any(frappe.db.exists("Account", {"parent_account": g.name, "is_group": 1}) for g in groups)

	def sums(group, where, params=()):
		row = frappe.db.sql(
			f"""select coalesce(sum(debit), 0), coalesce(sum(credit), 0) from `tabGL Entry`
			where company = %s and is_cancelled = 0 and (finance_book is null or finance_book = '')
				and account in (select name from `tabAccount` where company = %s and lft >= %s and rgt <= %s)
				{where}""",
			(company, company, group.lft, group.rgt, *params),
		)[0]
		return amount(row[0]), amount(row[1])

	report = {}
	for group in groups:
		rows = accounting_ledger({**base, "account": [group.name]})[1]
		total = next(r for r in rows if r.get("ledger_row_type") == "account_total")
		closing = next(r for r in rows if r.get("ledger_row_type") == "closing")
		debit, credit = sums(
			group, "and posting_date between %s and %s and is_opening != 'Yes'", (start, end)
		)
		up_debit, up_credit = sums(group, "and posting_date <= %s", (end,))
		assert (amount(total["debit"]), amount(total["credit"])) == (debit, credit), group.name
		assert amount(closing["balance"]) == up_debit - up_credit, group.name
		# One row per voucher: the sum of everything beneath the group.
		vouchers = [r for r in rows if r.get("ledger_row_type") == "kol_voucher"]
		assert len({(r["posting_date"], r["voucher_type"], r["voucher_no"]) for r in vouchers}) == len(
			vouchers
		)
		report[group.name] = (amount(total["debit"]), amount(total["credit"]))

	# Additivity: a group's movement is the sum of its direct children's.
	for group in groups:
		children = frappe.get_all(
			"Account",
			filters={"parent_account": group.name},
			fields=["name", "lft", "rgt", "is_group"],
			limit_page_length=0,
		)
		debit = credit = amount(0)
		for child in children:
			if child.is_group:
				child_debit, child_credit = report[child.name]
			else:
				child_debit, child_credit = sums(
					child, "and posting_date between %s and %s and is_opening != 'Yes'", (start, end)
				)
			debit, credit = debit + child_debit, credit + child_credit
		assert (debit, credit) == report[group.name], group.name

	# Only a single group account is accepted.
	leaf = frappe.db.get_value("Account", {"company": company, "is_group": 0}, "name")
	other_company_group = frappe.db.get_value("Account", {"company": ("!=", company), "is_group": 1}, "name")
	for bad in ([leaf], [groups[0].name, groups[1].name], [other_company_group]):
		try:
			accounting_ledger({**base, "account": bad})
		except frappe.ValidationError:
			continue
		raise AssertionError(f"The Kol ledger accepted {bad}")

	# The picker offers every group (any level) and never a posting account.
	options = {o["value"] for o in get_group_account_options(company, "")}
	assert options <= {g.name for g in groups} and groups[0].name in options  # first in chart order
	for group in groups:
		number = frappe.db.get_value("Account", group.name, "account_number")
		if number:
			assert group.name in {o["value"] for o in get_group_account_options(company, number)}
	assert leaf not in {
		o["value"]
		for o in get_group_account_options(
			company, frappe.db.get_value("Account", leaf, "account_number") or leaf
		)
	}

	# Old links: a lone group opens the Kol ledger at every level; several accounts stay analytic.
	upper = next(g for g in groups if frappe.db.exists("Account", {"parent_account": g.name, "is_group": 1}))
	legacy = accounting_ledger(
		{key: value for key, value in base.items() if key != "ledger_type"} | {"account": [upper.name]}
	)[1]
	assert any(r.get("ledger_row_type") == "kol_voucher" for r in legacy)
	several = accounting_ledger(
		{key: value for key, value in base.items() if key != "ledger_type"}
		| {"account": [groups[0].name, groups[1].name]}
	)[1]
	assert not any(r.get("ledger_row_type") == "kol_voucher" for r in several)
	return {"groups": len(groups), "roots": len([g for g in groups if not g.parent_account])}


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
		"opening_period": run_opening_period_test(),
		"journal_branch": run_journal_branch_test(),
		"extra_columns": run_extra_columns_test(),
		"remarks_length": run_remarks_length_test(),
		"journal_kol_columns": run_journal_kol_columns_test(),
		"cancelled_status": run_cancelled_status_test(),
		"journal_filters": run_journal_filters_test(),
		"voucher_difference": run_voucher_difference_test(),
		"column_catalog": run_column_catalog_test(),
		"column_layout": run_column_layout_test(),
		"row_labels": run_row_labels_test(),
		"moein_transaction_columns": run_moein_transaction_columns_test(),
		"group_ledger": run_group_ledger_test(),
	}


def run_ledger_mode_test():
	"""Explicit mode selection must match the established four ledger results."""
	base = _sample_filters()
	moein, kol, detail = _sample_selections()
	cases = {
		"Journal": base,
		"Kol": {**base, "account": [kol]},
		"Moein": {**base, "account": [moein]},
		"Tafsili": {
			**base,
			"tafsili_group": detail.tafsili_group,
			"tafsili_leaf": detail.tafsili_leaf,
			"show_tafsili_summary_rows": 1,
		},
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
	assert kol in {option["value"] for option in get_group_account_options(SAMPLE_COMPANY, kol_number)}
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
		"get_group_account_options",
		'fieldname: "fiscal_year"',
		'fieldname: "remarks_search"',
		'fieldname: "recorded_by"',
		'fieldname: "min_amount"',
		'fieldname: "max_amount"',
		"rahparvazLedgerColumns",
	):
		assert marker in script, marker
	check = subprocess.run(
		["node", "--check", "-"], input=script, text=True, capture_output=True, check=False
	)
	assert check.returncode == 0, check.stderr
	# Load the script with stubbed Frappe globals and read the filters it defines.
	harness = (
		"global.__ = (x) => x; global.window = {}; global.document = {};"
		"global.frappe = {query_reports: {}, boot: {party_account_types: {}, sysdefaults: {}},"
		" defaults: {get_user_default: () => null}, datetime: {add_months: () => 'x', get_today: () => 't'},"
		" call: () => {}, utils: {}, db: {}, query_report: {get_filter_value: () => null}};"
		"global.erpnext = {get_presentation_currency_list: () => [''], utils: {add_dimensions: () => {}}};"
		"const src = require('fs').readFileSync(0, 'utf8'); eval(src);"
		"const report = frappe.query_reports['Iranian Accounting Ledger'];"
		"console.log(JSON.stringify({filters: report.filters.map((f) => f.fieldname),"
		" collapsible: report.collapsible_filters}));"
	)
	loaded = subprocess.run(
		["node", "-e", harness], input=script, text=True, capture_output=True, check=False
	)
	assert loaded.returncode == 0, loaded.stderr
	report = json.loads(loaded.stdout)
	removed = {
		"show_remarks",
		"add_values_in_transaction_currency",
		"include_dimensions",
		"show_voucher_difference",
	}
	assert not removed & set(report["filters"]), removed & set(report["filters"])
	assert report["collapsible"] is False
	assert {"show_voucher_totals", "show_tafsili_summary_rows", "show_cancelled_entries"} <= set(
		report["filters"]
	)
	return {"compiled_syntax": True, "four_ledger_options": True}


def _isolated(check):
	@wraps(check)
	def wrapper(*args, **kwargs):
		with _clean_layouts():
			return check(*args, **kwargs)

	return wrapper


# Every check starts from default columns and leaves the user's saved layouts untouched.
for _name, _check in list(globals().items()):
	if _name.startswith("run_") and callable(_check):
		globals()[_name] = _isolated(_check)
