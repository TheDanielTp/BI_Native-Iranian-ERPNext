"""Checks for the shipped performance-statement layouts on synthetic postings.

Run with ``bench --site <site> execute rahparvaz.financial_reporting.test_layouts.run_all``.

A fixture of accounts, one per category and nature, is posted with known amounts inside a
savepoint that is rolled back. Every line of every layout must move by exactly the expected
amount and the hidden control row ``VAL_DIFF`` must not move, whatever data the company
already holds (the check compares against a baseline taken in the same transaction).
"""

import frappe
from frappe.utils import add_days

from rahparvaz.financial_reporting import layouts
from rahparvaz.financial_reporting.classification import (
	AMORTISATION,
	CHANGES_IN_INVENTORIES,
	DEPRECIATION,
	EMPLOYEE_BENEFITS,
	MATERIALS,
	NATURE_FIELD,
	OTHER_EXPENSES,
)
from rahparvaz.localization.standard_reports import FLOW_STATEMENT, JalaliFinancialReportEngine
from rahparvaz.localization.test_standard_reports import _company_years
from rahparvaz.tafsili.layers import get_layers

# (category, root type, nature, amount): a positive amount is a credit (income-like) and a
# negative one a debit, always against one balancing asset account.
FIXTURE = (
	("درآمدهای عملیاتی", "Income", None, 1000),
	("برگشت از فروش و تخفیفات", "Income", None, -50),
	("بهای تمام‌شده درآمدهای عملیاتی", "Expense", MATERIALS, -300),
	("بهای تمام‌شده درآمدهای عملیاتی", "Expense", CHANGES_IN_INVENTORIES, 45),
	("هزینه‌های فروش و توزیع", "Expense", EMPLOYEE_BENEFITS, -100),
	("هزینه‌های اداری و عمومی", "Expense", OTHER_EXPENSES, -80),
	("زیان کاهش ارزش دریافتنی‌ها", "Expense", OTHER_EXPENSES, -20),
	("سایر درآمدهای عملیاتی", "Income", None, 30),
	("سایر هزینه‌های عملیاتی", "Expense", AMORTISATION, -10),
	("هزینه‌های مالی", "Expense", OTHER_EXPENSES, -40),
	("سهم از سود واحدهای وابسته و مشارکت‌های خاص", "Income", None, 25),
	("سهم از زیان واحدهای وابسته و مشارکت‌های خاص", "Expense", DEPRECIATION, -5),
	("سایر درآمدهای غیرعملیاتی", "Income", None, 15),
	("سایر هزینه‌های غیرعملیاتی", "Expense", EMPLOYEE_BENEFITS, -7),
	("هزینه مالیات بر درآمد جاری", "Expense", OTHER_EXPENSES, -60),
	("هزینه (درآمد) مالیات انتقالی", "Expense", OTHER_EXPENSES, 4),
	("مازاد تجدید ارزیابی دارایی‌ها", "Equity", None, 200),
	("تفاوت تسعیر ارز عملیات خارجی", "Equity", None, -30),
	("مالیات اقلام سود و زیان جامع", "Equity", None, -50),
)

EXPECTED = {
	layouts.BY_FUNCTION: {
		"REV": 950,
		"COGS": -255,
		"GP": 695,
		"SGA": -180,
		"IMP": -20,
		"OOI": 30,
		"OOE": -10,
		"OP": 515,
		"FIN": -40,
		"ASSOC": 20,
		"NONOP": 8,
		"PBT": 503,
		"TAX": -56,
		"NP_CONT": 447,
		"NP": 447,
		"ACT_INCOME": 1020,
		"ACT_EXPENSE": -573,
		"ACT_NP": 447,
		"VAL_DIFF": 0,
	},
	# Expenses kept on their own lines (finance, associates, non-operating, tax) never enter
	# the nature lines, whatever nature they carry.
	layouts.BY_NATURE: {
		"REV": 950,
		"OI": 30,
		"INVCH": 45,
		"MAT": -300,
		"EMP": -100,
		"DEP": -10,
		"OTH": -100,
		"TOTEXP": -465,
		"OP": 515,
		"FIN": -40,
		"ASSOC": 20,
		"NONOP": 8,
		"PBT": 503,
		"TAX": -56,
		"NP_CONT": 447,
		"NP": 447,
		"ACT_INCOME": 1020,
		"ACT_EXPENSE": -573,
		"ACT_NP": 447,
		"VAL_DIFF": 0,
	},
	layouts.COMPREHENSIVE: {
		"ACT_INCOME": 1020,
		"ACT_EXPENSE": -573,
		"NP": 447,
		"OCI_REVAL": 200,
		"OCI_FX": -30,
		"OCI_TAX": -50,
		"OCI_TOT": 120,
		"CI": 567,
	},
}
SCALE = 1_000_000  # post millions, so the check also exercises large Rial amounts


def _fixture_target():
	"""A company-year to post into: groups for each root type and a plain balancing asset."""
	for year in reversed(_company_years()):
		groups = {
			root: frappe.db.get_value(
				"Account",
				{"company": year.company, "root_type": root, "is_group": 1, "is_memorandum": 0},
				"name",
			)
			for root in ("Income", "Expense", "Equity")
		}
		candidates = frappe.db.sql_list(
			"""select account.name from tabAccount account
			where account.company = %s and account.root_type = 'Asset' and account.is_group = 0
				and account.disabled = 0 and coalesce(account.is_memorandum, 0) = 0
				and coalesce(account.account_type, '') in ('', 'Temporary', 'Current Asset')""",
			year.company,
		)
		# A balancing account without Tafsili layers, through the Tafsili module's own API.
		balancing = next((name for name in candidates if not get_layers(name)), None)
		if all(groups.values()) and balancing:
			return year, groups, balancing
	raise AssertionError("No company-year has the accounts this check needs")


def _line_values(folder, year):
	"""Each line's value for the fiscal year, by reference code, from the app's engine."""
	filters = frappe._dict(
		company=year.company,
		filter_based_on="Fiscal Year",
		from_fiscal_year=year.name,
		to_fiscal_year=year.name,
		period_start_date=str(year.year_start_date),
		period_end_date=str(year.year_end_date),
		periodicity="Yearly",
		accumulated_values=0,
		include_default_book_entries=1,
		report_template=layouts.layout_name(folder),
	)
	filters[FLOW_STATEMENT] = 1
	engine = JalaliFinancialReportEngine()
	context = engine._initialize_context(filters)
	engine.collect_financial_data(context)
	engine.process_calculations(context)
	return {
		row.row.reference_code: sum(float(value or 0) for value in row.values)
		for row in context.processed_rows
		if row.row.reference_code
	}


def check_layouts_on_fixture():
	year, groups, balancing = _fixture_target()
	before = {folder: _line_values(folder, year) for folder in EXPECTED}
	frappe.db.savepoint("layout_fixture")
	try:
		_post_fixture(year, groups, balancing)
		after = {folder: _line_values(folder, year) for folder in EXPECTED}
	finally:
		frappe.db.rollback(save_point="layout_fixture")
		frappe.clear_cache()
	results = {}
	for folder, expected in EXPECTED.items():
		moved = {
			code: round((after[folder].get(code, 0) - before[folder].get(code, 0)) / SCALE, 6)
			for code in set(after[folder]) | set(before[folder])
		}
		for code, value in expected.items():
			assert moved.get(code) == value, (folder, code, moved.get(code), value)
		unexpected = {code: value for code, value in moved.items() if value and code not in expected}
		assert not unexpected, (folder, unexpected)
		results[folder] = moved
	return {"company": year.company, "fiscal_year": year.name, "lines": results}


def _post_fixture(year, groups, balancing):
	cost_center = frappe.get_cached_value("Company", year.company, "cost_center")
	rows = []
	for index, (category, root, nature, amount) in enumerate(FIXTURE):
		values = {"account_category": category}
		if nature:
			values[NATURE_FIELD] = nature
		account = frappe.get_doc(
			{
				"doctype": "Account",
				"company": year.company,
				"parent_account": groups[root],
				"account_name": f"Layout check {index:02d}",
				"is_group": 0,
				**values,
			}
		).insert(ignore_permissions=True)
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
			"posting_date": add_days(year.year_start_date, 10),
			"accounts": rows,
			"user_remark": "Layout check fixture",
		}
	)
	journal.insert(ignore_permissions=True)
	journal.submit()


def check_shipped_layouts_synced():
	"""The site's shipped layouts equal their files, row for row."""
	for folder in layouts.FOLDERS:
		data = layouts.load_layout(folder)
		doc = frappe.get_doc("Financial Report Template", data["name"])
		assert doc.report_type == data["report_type"], folder
		assert [row.reference_code or "" for row in doc.rows] == [
			row["reference_code"] for row in data["rows"]
		], folder
		assert [row.calculation_formula or "" for row in doc.rows if row.data_source != "Blank Line"] == [
			row["calculation_formula"] for row in data["rows"] if row["data_source"] != "Blank Line"
		], folder
	return {"layouts": len(layouts.FOLDERS)}


def check_terminology():
	template = frappe.get_doc("Financial Report Template", layouts.layout_name(layouts.BY_FUNCTION))
	profit = frappe._dict(
		entity_type="For-profit", labels=[], expense_analysis="By Function", pl_template=None
	)
	non_profit = frappe._dict(
		entity_type="Non-profit",
		labels=[frappe._dict(reference_code="REV", label="درآمد حق عضویت")],
		expense_analysis="By Nature",
		pl_template=None,
	)
	assert layouts.line_labels(profit, template)["NP"] == "سود (زیان) خالص"
	labels = layouts.line_labels(non_profit, template)
	assert labels["NP"] == "مازاد (کسری) درآمد بر هزینه" and labels["REV"] == "درآمد حق عضویت", labels
	assert layouts.statement_title(non_profit) == "صورت درآمد و هزینه"
	assert layouts.profile_layout(non_profit) == layouts.layout_name(layouts.BY_NATURE)
	assert layouts.profile_layout(profit) == layouts.layout_name(layouts.BY_FUNCTION)
	return {"checked": True}


def run_all():
	return {
		"synced": check_shipped_layouts_synced(),
		"terminology": check_terminology(),
		"fixture": check_layouts_on_fixture(),
	}
