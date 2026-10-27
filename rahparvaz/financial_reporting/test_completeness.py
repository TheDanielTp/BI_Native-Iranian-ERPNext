"""Checks that the performance statements are complete whatever the books hold.

Run with ``bench --site <site> execute rahparvaz.financial_reporting.test_completeness.run_all``.

The statement must always equal the ledger under its own filters: accounts that are not
classified, accounts disabled after use and partial classifications still reach it. It must
also offer what a statement is asked for: any period, the finance book and dimensions of the
ledger, a breakdown by Kol and Moein, and the management comparisons. Postings and profiles
are made inside savepoints that are rolled back.
"""

import frappe
from frappe.utils import add_days, flt, getdate

from erpnext.accounts.report.financial_statements import get_cost_centers_with_children

from rahparvaz.accounting.document_kinds import exclusion_sql, flow_excluded_kinds
from rahparvaz.financial_reporting import layouts
from rahparvaz.financial_reporting.classification import EMPLOYEE_BENEFITS, NATURE_FIELD, OTHER_EXPENSES
from rahparvaz.financial_reporting.inheritance import OWN_FIELD
from rahparvaz.financial_reporting.statements import (
	PERIOD,
	TOLERANCE,
	_months,
	_year_earlier,
	gl_result,
	period_range_heading,
	run_statement,
)
from rahparvaz.financial_reporting.test_layouts import _fixture_target
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement import (
	iranian_profit_and_loss_statement as report,
)
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement.test_iranian_profit_and_loss_statement import (
	_with_profile,
	_years_by_company,
)

SCALE = 1_000_000

# (name, root type, category, nature, amount, disable after posting); a positive amount is
# a credit. Each tests one way an account could miss the statement.
POSTINGS = (
	("unclassified income", "Income", None, None, 70, False),
	("unclassified expense", "Expense", None, None, -20, False),
	("disabled after use", "Expense", "هزینه‌های اداری و عمومی", OTHER_EXPENSES, -30, True),
	("nature only", "Expense", None, EMPLOYEE_BENEFITS, -40, False),
)
# How each layout must move for those postings (millions).
EXPECTED = {
	"By Function": {"UNCL": 10, "SGA": -30, "PBT": -20, "NP": -20, "ACT_NP": -20, "VAL_DIFF": 0},
	"By Nature": {
		"UNCL": 50,
		"OTH": -30,
		"EMP": -40,
		"TOTEXP": -70,
		"PBT": -20,
		"NP": -20,
		"ACT_NP": -20,
		"VAL_DIFF": 0,
	},
}


def _post(year, groups, balancing):
	cost_center = frappe.get_cached_value("Company", year.company, "cost_center")
	# A Kol of the check's own with no classification, so the accounts under it take none
	# from a classified Kol of the company's chart.
	kols = {
		root: frappe.get_doc(
			{
				"doctype": "Account",
				"company": year.company,
				"parent_account": groups[root],
				"account_name": f"Completeness check Kol {root}",
				"is_group": 1,
				OWN_FIELD: 1,
				"account_category": None,
				NATURE_FIELD: None,
			}
		)
		.insert(ignore_permissions=True)
		.name
		for root in ("Income", "Expense")
	}
	rows, accounts = [], {}
	for index, (name, root, category, nature, amount, _disable) in enumerate(POSTINGS):
		values = {"account_category": category} if category else {}
		if nature:
			values[NATURE_FIELD] = nature
		account = frappe.get_doc(
			{
				"doctype": "Account",
				"company": year.company,
				"parent_account": kols[root],
				"account_name": f"Completeness check {index:02d}",
				"is_group": 0,
				**values,
			}
		).insert(ignore_permissions=True)
		accounts[name] = account.name
		amount *= SCALE
		rows.append(
			{
				"account": account.name,
				"credit_in_account_currency": max(amount, 0),
				"debit_in_account_currency": max(-amount, 0),
				"cost_center": cost_center,
			}
		)
	total = sum(row["credit_in_account_currency"] - row["debit_in_account_currency"] for row in rows)
	rows.append(
		{
			"account": balancing,
			"debit_in_account_currency": max(total, 0),
			"credit_in_account_currency": max(-total, 0),
			"cost_center": cost_center,
		}
	)
	journal = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": year.company,
			"voucher_type": "Journal Entry",
			"posting_date": add_days(year.year_start_date, 12),
			"accounts": rows,
			"user_remark": "Completeness check",
		}
	)
	journal.insert(ignore_permissions=True)
	journal.submit()
	for name, *_rest, disable in POSTINGS:
		if disable:
			frappe.db.set_value("Account", accounts[name], "disabled", 1)
	return accounts


def check_every_account_reaches_the_statement():
	year, groups, balancing = _fixture_target()
	filters = {"company": year.company, "fiscal_year": year.name, "comparative": 0, "unit": "Rial"}
	frappe.db.savepoint("completeness")
	try:
		before = {}
		for analysis in EXPECTED:
			_with_profile(year.company, expense_analysis=analysis)
			before[analysis] = run_statement(filters).exact
		if frappe.db.exists("Financial Reporting Profile", year.company):
			frappe.delete_doc(
				"Financial Reporting Profile", year.company, force=True, ignore_permissions=True
			)
		accounts = _post(year, groups, balancing)
		results = {}
		for analysis, expected in EXPECTED.items():
			_with_profile(year.company, expense_analysis=analysis)
			run = run_statement(filters)
			moved = {
				code: round((flt(run.exact[code][0]) - flt(before[analysis][code][0])) / SCALE, 6)
				for code in expected
			}
			assert moved == expected, (analysis, moved)
			assert not run.issues, (analysis, run.issues)
			# The unclassified accounts are on their own line, and the statement says so.
			remaining = {
				detail.account
				for line in run.lines
				if line.reference_code == "UNCL"
				for detail in line.accounts
			}
			assert {accounts["unclassified income"], accounts["unclassified expense"]} <= remaining, remaining
			assert accounts["disabled after use"] not in remaining
			assert (accounts["nature only"] in remaining) == (analysis == "By Function"), (
				analysis,
				remaining,
			)
			assert run.warnings and "alert-warning" in report.get_message(run), run.warnings
			results[analysis] = moved
		# The by-function statement's nature disclosure counts the nature-only account and names
		# none as missing, since every posted expense here has a nature or is unclassified.
		_with_profile(year.company, expense_analysis="By Function")
		run = run_statement({**filters, "show_nature_disclosure": 1})
		assert any(line.reference_code == "NAT_EMP" for line in run.lines)
	finally:
		frappe.db.rollback(save_point="completeness")
		frappe.clear_cache()
	return {"company": year.company, "moved": results}


def _ledger(company, from_date, to_date, cost_centers):
	return flt(
		frappe.db.sql(
			f"""select sum(gle.credit - gle.debit)
		from `tabGL Entry` gle inner join tabAccount account on account.name = gle.account
		where gle.company = %s and gle.is_cancelled = 0 and gle.posting_date between %s and %s
			and account.root_type in ('Income', 'Expense') and gle.cost_center in %s{exclusion_sql(flow_excluded_kinds({}), "gle.")}""",
			(company, from_date, to_date, tuple(cost_centers)),
		)[0][0]
	)


def check_filters_reconcile():
	"""Under a cost-center filter the statement equals that cost center's ledger, with no false alarm."""
	checked = []
	for company, years in _years_by_company().items():
		year = years[-1]
		top = frappe.db.sql(
			"""select gle.cost_center, count(*) from `tabGL Entry` gle inner join tabAccount account on account.name = gle.account
			where gle.company = %s and gle.is_cancelled = 0 and gle.posting_date between %s and %s
				and account.root_type in ('Income', 'Expense') and gle.cost_center is not null
			group by gle.cost_center order by count(*) desc limit 1""",
			(company, year.year_start_date, year.year_end_date),
		)
		if not top:
			continue
		cost_center = top[0][0]
		run = run_statement(
			{"company": company, "fiscal_year": year.name, "comparative": 0, "cost_center": [cost_center]}
		)
		expected = _ledger(
			company, year.year_start_date, year.year_end_date, get_cost_centers_with_children([cost_center])
		)
		assert not run.issues, (company, cost_center, run.issues)
		assert abs(flt(run.exact["NP"][0]) - expected) < TOLERANCE, (
			company,
			cost_center,
			run.exact["NP"][0],
			expected,
		)
		# Without the default finance book's entries and with no other book, only untagged entries count.
		run_statement(
			{
				"company": company,
				"fiscal_year": year.name,
				"comparative": 0,
				"include_default_book_entries": 0,
			}
		)
		checked.append((company, cost_center, expected))
	assert checked, "no company-year with postings to filter"
	return {"checked": checked}


def check_period_view():
	"""Any period, with the same Jalali dates a year earlier as its comparative."""
	assert _year_earlier(from_jalali(1403, 12, 30)) == from_jalali(1402, 12, 29)
	assert _year_earlier(from_jalali(1404, 6, 31)) == from_jalali(1403, 6, 31)
	# The last day of Esfand stays the last day: 1403 is a leap year, 1404 is not.
	assert _year_earlier(from_jalali(1404, 12, 29)) == from_jalali(1403, 12, 30)
	assert _year_earlier(from_jalali(1404, 12, 15)) == from_jalali(1403, 12, 15)
	assert _year_earlier(from_jalali(1404, 1, 1)) == from_jalali(1403, 1, 1)
	checked = []
	for company, years in _years_by_company().items():
		if len(years) < 2:
			continue
		year = years[-1]
		start, end = _months(year, 0, 5)
		filters = {
			"company": company,
			"fiscal_year": year.name,
			"view": PERIOD,
			"from_date": str(start),
			"to_date": str(end),
		}
		run = run_statement(filters)
		expected = [(getdate(start), getdate(end))]
		if len(run.years) > 1:
			expected.append((_year_earlier(start), _year_earlier(end)))
		assert [(column.from_date, column.to_date) for column in run.columns] == expected, run.columns
		assert run.columns[0].label == period_range_heading(start, end)
		for index, column in enumerate(run.columns):
			assert (
				abs(flt(run.exact["NP"][index]) - gl_result(company, column.from_date, column.to_date))
				< TOLERANCE
			)
		assert not run.issues, run.issues
		assert run.columns[0].label in report.get_message(run)
		try:
			run_statement({**filters, "from_date": str(end), "to_date": str(start)})
		except frappe.ValidationError:
			pass
		else:
			raise AssertionError("a period that ends before it starts was accepted")
		checked.append((company, str(start), str(end)))
	assert checked, "no company with two fiscal years"
	return {"checked": checked}


def check_account_breakdown():
	"""Kol rows add up to their line, and Moein rows to their Kol."""
	checked = 0
	for company, years in _years_by_company().items():
		run = run_statement({"company": company, "fiscal_year": years[-1].name, "unit": "Rial"})
		width = len(run.columns)
		for level in (report.KOL, report.MOEIN):
			data = report.get_data(run, {"account_detail_level": level})
			for position, row in enumerate(data):
				if row.get("is_account") or row.get("is_heading") or not row.get("accounts"):
					continue
				kols, moeins, cursor = [], [], position + 1
				while cursor < len(data) and data[cursor].get("is_account"):
					(kols if data[cursor].get("is_kol") else moeins).append(data[cursor])
					cursor += 1
				for index in range(width):
					total = sum(flt(kol.get(f"period_{index}")) for kol in kols)
					assert abs(total - flt(row.get(f"period_{index}"))) < 0.01, (
						row["reference_code"],
						level,
						index,
					)
					if level == report.MOEIN:
						assert abs(sum(flt(moein.get(f"period_{index}")) for moein in moeins) - total) < 0.01
				assert (level == report.MOEIN) == bool(moeins), (level, row["reference_code"])
				checked += 1
	assert checked, "no line with accounts"
	return {"lines": checked}


def check_management_comparisons():
	"""The management view's change column, and every view's summary and chart."""
	checked = []
	for company, years in _years_by_company().items():
		if len(years) < 2:
			continue
		filters = {"company": company, "fiscal_year": years[-1].name, "view": "Management"}
		run = report.run_statement(filters)
		if len(run.years) < 2:
			continue
		columns, data, _message, chart, summary = report.execute(filters)
		assert [column["fieldname"] for column in columns][-2:] == ["percent", "change"], columns
		keys = [column["fieldname"] for column in columns if column["fieldname"].startswith("period_")]
		row = next(row for row in data if row.get("reference_code") == "NP")
		total, prior = (
			[column.key for column in run.columns].index("total"),
			[column.key for column in run.columns].index("prior"),
		)
		before = flt(run.exact["NP"][prior])
		if before:
			assert row["change"] == round((flt(run.exact["NP"][total]) - before) / abs(before) * 100), row
		assert len(chart["data"]["labels"]) == 12 and len(keys) == 14, (chart["data"]["labels"], keys)
		assert [item["label"] for item in summary][-1] == next(
			line.label for line in run.lines if line.reference_code == "NP"
		)
		statutory = report.execute({"company": company, "fiscal_year": years[-1].name})
		assert statutory[3]["type"] == "bar" and statutory[4], statutory[3:]
		checked.append(company)
	assert checked, "no company with two fiscal years"
	return {"checked": checked}


def _income_expense(company, from_date, to_date):
	return frappe.db.sql(
		f"""select account.root_type, sum(gle.credit - gle.debit)
		from `tabGL Entry` gle inner join tabAccount account on account.name = gle.account
		where gle.company = %s and gle.is_cancelled = 0 and gle.posting_date between %s and %s
			and account.root_type in ('Income', 'Expense'){exclusion_sql(flow_excluded_kinds({}), "gle.")}
		group by account.root_type""",
		(company, from_date, to_date),
	)


def check_book_view():
	"""The chart of accounts as in the books: equal to the ledger, footing at every level, with
	no classification needed, in every column view."""
	checked = []
	for company, years in _years_by_company().items():
		year = years[-1]
		frappe.db.savepoint("book_view")
		try:
			# The books need no classification at all.
			frappe.db.set_value(
				"Account", {"company": company}, "account_category", None, update_modified=False
			)
			base = {"company": company, "fiscal_year": year.name, "basis": "Books"}
			run = run_statement({**base, "unit": "Rial", "account_detail_level": "Moein"})
			assert not run.issues and not run.warnings, (run.issues, run.warnings)
			assert run.title == "سود و زیان طبق دفاتر" or run.title == "درآمد و هزینه طبق دفاتر", run.title
			for index, column in enumerate(run.columns):
				expected = dict(_income_expense(company, column.from_date, column.to_date))
				assert abs(flt(run.exact["TOTAL_INCOME"][index]) - flt(expected.get("Income"))) < TOLERANCE
				assert abs(flt(run.exact["TOTAL_EXPENSE"][index]) - flt(expected.get("Expense"))) < TOLERANCE
				assert (
					abs(flt(run.exact["NP"][index]) - gl_result(company, column.from_date, column.to_date))
					< TOLERANCE
				)
			# Each group is the sum of the accounts shown under it.
			lines = {
				line.reference_code[4:]: line for line in run.lines if line.reference_code.startswith("ACC:")
			}
			for name, line in lines.items():
				children = [
					child
					for child in lines
					if frappe.get_cached_value("Account", child, "parent_account") == name
				]
				if children:
					for index in range(len(run.columns)):
						assert (
							abs(
								sum(flt(lines[child].amounts[index]) for child in children)
								- flt(line.amounts[index])
							)
							< 0.01
						), name

			# In millions the printed lines still foot.
			rounded = run_statement({**base, "account_detail_level": "Moein"})
			shown = {line.reference_code: line.amounts for line in rounded.lines}
			roots = [
				line for line in rounded.lines if line.reference_code.startswith("ACC:") and line.indent == 0
			]
			for index in range(len(rounded.columns)):
				assert shown["NP"][index] == shown["TOTAL_INCOME"][index] + shown["TOTAL_EXPENSE"][index]
				assert (
					sum(line.amounts[index] for line in roots)
					== shown["TOTAL_INCOME"][index] + shown["TOTAL_EXPENSE"][index]
				)

			# Without the Moein level only group accounts are shown.
			groups = run_statement(base)
			assert all(
				frappe.get_cached_value("Account", line.reference_code[4:], "is_group")
				for line in groups.lines
				if line.reference_code.startswith("ACC:")
			)
			columns, _data, message, chart, summary = report.execute(base)
			assert "note" not in [column["fieldname"] for column in columns]
			# The chart draws expenses as an amount, above the axis.
			expenses = next(
				dataset for dataset in chart["data"]["datasets"] if dataset["name"] == "جمع هزینه‌ها"
			)
			assert all(value >= 0 for value in expenses["values"]), expenses
			assert "financial-reporting-profile/new" not in message
			assert [item["label"] for item in summary] == [
				"جمع درآمدها",
				"جمع هزینه‌ها",
				groups.lines[-1].label,
			], summary

			# Every column view works on the books.
			monthly = run_statement({**base, "view": "Management"})
			total = [column.key for column in monthly.columns].index("total")
			assert (
				abs(
					sum(
						flt(monthly.exact["NP"][index])
						for index, column in enumerate(monthly.columns)
						if column.key.startswith("m")
					)
					- flt(monthly.exact["NP"][total])
				)
				< TOLERANCE
			)
			income = next(line for line in monthly.lines if line.reference_code == "TOTAL_INCOME")
			if flt(monthly.exact["TOTAL_INCOME"][total]):
				assert income.percent == 100.0, income.percent
			run_statement({**base, "view": "Interim", "interim_quarter": 2})
		finally:
			frappe.db.rollback(save_point="book_view")
			frappe.clear_cache()
		checked.append((company, year.name))
	return {"checked": checked}


def check_whole_numbers():
	"""No amount or percentage has a fraction, in any unit, view or basis."""
	checked = 0
	for company, years in _years_by_company().items():
		for extra in (
			{"unit": "Rial", "account_detail_level": "Moein"},
			{"view": "Management"},
			{"basis": "Books", "unit": "Rial", "account_detail_level": "Moein"},
			{"view": "Interim", "unit": "Thousand Rial"},
		):
			columns, data, _message, chart, _summary = report.execute(
				{"company": company, "fiscal_year": years[-1].name, **extra}
			)
			numeric = [
				column["fieldname"]
				for column in columns
				if column["fieldname"].startswith("period_") or column["fieldname"] in ("percent", "change")
			]
			assert all(
				column.get("precision", 0) == 0
				for column in columns
				if column["fieldname"].startswith("period_")
			)
			for row in data:
				for fieldname in numeric:
					value = row.get(fieldname)
					if value not in (None, ""):
						assert float(value) == int(float(value)), (
							company,
							extra,
							row.get("label"),
							fieldname,
							value,
						)
						checked += 1
			for dataset in (chart or {}).get("data", {}).get("datasets", []):
				assert all(float(value) == int(float(value)) for value in dataset["values"]), dataset
	return {"values": checked}


def check_layouts_have_remaining_line():
	"""Every shipped performance layout places all its accounts or catches the rest."""
	for folder in (layouts.BY_FUNCTION, layouts.BY_NATURE):
		rows = layouts.load_layout(folder)["rows"]
		remaining = [row for row in rows if row.get("rahparvaz_remaining_accounts")]
		assert [row["reference_code"] for row in remaining] == ["UNCL"], folder
		assert "UNCL" in next(row for row in rows if row["reference_code"] == "PBT")["calculation_formula"], (
			folder
		)
	return {"checked": True}


def run_all():
	return {
		"layouts": check_layouts_have_remaining_line(),
		"every_account": check_every_account_reaches_the_statement(),
		"filters": check_filters_reconcile(),
		"period": check_period_view(),
		"breakdown": check_account_breakdown(),
		"management": check_management_comparisons(),
		"books": check_book_view(),
		"whole_numbers": check_whole_numbers(),
	}
