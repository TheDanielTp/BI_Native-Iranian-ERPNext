"""Checks for the Iranian Profit and Loss Statement report.

Run with ``bench --site <site> execute
rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement.test_iranian_profit_and_loss_statement.run_all``.
Profiles, classifications and fixture postings are made inside savepoints that are rolled back.
"""

import frappe
from frappe.utils import flt

from rahparvaz.financial_reporting import layouts
from rahparvaz.financial_reporting.classification import NATURE_FIELD, OTHER_EXPENSES
from rahparvaz.financial_reporting.statements import UNITS, gl_result, period_heading, run_statement
from rahparvaz.financial_reporting.test_layouts import EXPECTED, SCALE, _fixture_target, _post_fixture
from rahparvaz.localization.test_standard_reports import _company_years
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement import (
	iranian_profit_and_loss_statement as report,
)

REPORT = "Iranian Profit and Loss Statement"


def _with_profile(company, **values):
	if frappe.db.exists("Financial Reporting Profile", company):
		frappe.delete_doc("Financial Reporting Profile", company, force=True, ignore_permissions=True)
	frappe.get_doc({"doctype": "Financial Reporting Profile", "company": company, **values}).insert(
		ignore_permissions=True
	)
	frappe.clear_document_cache("Financial Reporting Profile", company)


def _classify_everything(company):
	"""Give every income and expense ledger account a category and a nature (test only)."""
	for name, root in frappe.get_all(
		"Account",
		filters={"company": company, "is_group": 0, "root_type": ("in", ("Income", "Expense"))},
		fields=["name", "root_type"],
		as_list=True,
	):
		values = {"account_category": "درآمدهای عملیاتی" if root == "Income" else "هزینه‌های اداری و عمومی"}
		if root == "Expense":
			values[NATURE_FIELD] = OTHER_EXPENSES
		frappe.db.set_value("Account", name, values, update_modified=False)


def _years_by_company():
	years = {}
	for year in _company_years():
		years.setdefault(year.company, []).append(year)
	return years


def check_unclassified_is_reported():
	"""Accounts that are not classified are shown on their own line, so the statement still
	equals the ledger, and the statement says they need classifying; it never hides them."""
	checked = []
	for company, years in _years_by_company().items():
		year = years[-1]
		expected = gl_result(company, year.year_start_date, year.year_end_date)
		if not expected:
			continue
		frappe.db.savepoint("pl_unclassified")
		try:
			frappe.db.set_value(
				"Account", {"company": company}, "account_category", None, update_modified=False
			)
			_with_profile(company)
			run = run_statement({"company": company, "fiscal_year": year.name, "comparative": 0})
			assert not run.issues, (company, year.name, run.issues)
			assert abs(run.exact["NP"][0] - expected) < 0.5, (run.exact["NP"][0], expected)
			assert abs(run.exact["UNCL"][0] + run.exact.get("DISC", [0])[0] - expected) < 0.5, run.exact[
				"UNCL"
			]
			assert run.warnings and "UNCL" in [line.reference_code for line in run.lines], run.warnings
			message = report.get_message(run)
			assert "alert-warning" in message and "alert-danger" not in message
			checked.append((company, year.name, len(run.warnings)))
		finally:
			frappe.db.rollback(save_point="pl_unclassified")
			frappe.clear_cache()
	assert checked, "no company-year with a result to check"
	return {"checked": checked}


def check_classified_companies():
	"""Every company-year: result equals the ledger, the statement foots, columns are in order."""
	checked = []
	for company, years in _years_by_company().items():
		frappe.db.savepoint("pl_classified")
		try:
			_classify_everything(company)
			for analysis in ("By Function", "By Nature"):
				_with_profile(company, expense_analysis=analysis, reporting_unit="Million Rial")
				for index, year in enumerate(years):
					filters = {"company": company, "fiscal_year": year.name}
					run = run_statement(filters)
					assert not run.issues, (company, year.name, analysis, run.issues)
					expected = gl_result(company, year.year_start_date, year.year_end_date)
					assert abs(run.exact["NP"][0] - expected) < 0.5, (
						company,
						year.name,
						run.exact["NP"][0],
						expected,
					)
					assert abs(run.exact["VAL_DIFF"][0]) < 0.5
					_assert_foots(run)
					columns, _data, message, *_rest = report.execute(filters)
					periods = [column for column in columns if column["fieldname"].startswith("period_")]
					assert periods[0]["label"] == period_heading(year), periods[0]["label"]
					assert len(periods) == (2 if index else 1), (index, len(periods))
					if index:
						assert periods[1]["label"] == period_heading(years[index - 1])
						assert (
							abs(
								run.exact["NP"][1]
								- gl_result(
									company, years[index - 1].year_start_date, years[index - 1].year_end_date
								)
							)
							< 0.5
						)
					else:
						assert "comparative column is not shown" in message or "ستون مقایسه‌ای" in message
					result_line = next(line for line in run.lines if line.reference_code == "NP")
					assert result_line.amounts[0] == round(expected / UNITS["Million Rial"]) or abs(
						result_line.amounts[0] - expected / UNITS["Million Rial"]
					) < len(run.lines), result_line
					checked.append((company, year.name, analysis, expected))
				# Asking for the account-closing documents shows the ledger with them.
				closing = run_statement(
					{"company": company, "fiscal_year": years[0].name, "include_account_closing_documents": 1}
				)
				with_closing = gl_result(
					company,
					years[0].year_start_date,
					years[0].year_end_date,
					{"include_account_closing_documents": 1},
				)
				assert abs(closing.exact["NP"][0] - with_closing) < 0.5
		finally:
			frappe.db.rollback(save_point="pl_classified")
			frappe.clear_cache()
	return {"checked": checked}


def _assert_foots(run):
	"""Each printed sub-total equals its formula over the printed lines."""
	shown = {
		line.reference_code: line.amounts for line in run.lines if line.reference_code and not line.heading
	}
	for row in run.template.rows:
		if (
			row.data_source != "Calculated Amount"
			or row.reference_code not in shown
			or row.reference_code in layouts.CHECK_ROWS
		):
			continue
		for index in range(len(run.periods)):
			context = {code: values[index] for code, values in shown.items()}
			# Lines hidden because they are empty are zero.
			for code in [r.reference_code for r in run.template.rows if r.reference_code]:
				context.setdefault(code, 0)
			assert (
				abs(
					flt(frappe.safe_eval(row.calculation_formula, context)) - shown[row.reference_code][index]
				)
				< 1e-6
			), (row.reference_code, index)


def check_fixture_statement():
	"""The fixture's figures, titles, notes and account details as the report shows them."""
	year, groups, balancing = _fixture_target()
	frappe.db.savepoint("pl_fixture")
	try:
		frappe.db.set_value(
			"Account", {"company": year.company}, "account_category", None, update_modified=False
		)
		before = {}
		for analysis in ("By Function", "By Nature"):
			_with_profile(year.company, expense_analysis=analysis, reporting_unit="Rial")
			before[analysis] = run_statement(
				{"company": year.company, "fiscal_year": year.name, "comparative": 0}
			).exact
		_post_fixture(year, groups, balancing)
		results = {}
		for analysis, folder in (("By Function", layouts.BY_FUNCTION), ("By Nature", layouts.BY_NATURE)):
			_with_profile(
				year.company,
				expense_analysis=analysis,
				reporting_unit="Rial",
				notes=[{"fiscal_year": year.name, "reference_code": "REV", "note_number": "17"}],
			)
			run = run_statement({"company": year.company, "fiscal_year": year.name, "comparative": 0})
			moved = {
				code: round((run.exact.get(code, [0])[0] - before[analysis].get(code, [0])[0]) / SCALE, 6)
				for code in EXPECTED[folder]
			}
			assert moved == EXPECTED[folder], (analysis, moved)
			rev = next(line for line in run.lines if line.reference_code == "REV")
			assert rev.note == "17" and rev.label == "درآمدهای عملیاتی", rev
			for line in run.lines:
				if line.accounts:
					assert abs(sum(detail.amounts[0] for detail in line.accounts) - line.amounts[0]) < 0.01, (
						line.reference_code
					)
			data = report.get_data(run, {"show_account_details": 1})
			assert any(row.get("is_account") for row in data)
			results[analysis] = moved
		# Non-profit wording on the same figures.
		_with_profile(
			year.company, entity_type="Non-profit", expense_analysis="By Function", reporting_unit="Rial"
		)
		run = run_statement({"company": year.company, "fiscal_year": year.name, "comparative": 0})
		assert run.title == "صورت درآمد و هزینه"
		assert (
			next(line for line in run.lines if line.reference_code == "NP").label
			== "مازاد (کسری) درآمد بر هزینه"
		)
		assert "صورت درآمد و هزینه" in report.get_message(run)
	finally:
		frappe.db.rollback(save_point="pl_fixture")
		frappe.clear_cache()
	return {"company": year.company, "fiscal_year": year.name, "moved": results}


def check_report_registered():
	doc = frappe.get_doc("Report", REPORT)
	assert (doc.prepared_report, doc.disable_prepared_report_automation) == (0, 1)
	assert doc.report_type == "Script Report" and doc.is_standard == "Yes"
	return {"report": REPORT}


def check_defaults_without_profile():
	"""A company without a profile is reported with the model statement's defaults."""
	checked = []
	for company, years in _years_by_company().items():
		frappe.db.savepoint("pl_defaults")
		try:
			if frappe.db.exists("Financial Reporting Profile", company):
				frappe.delete_doc("Financial Reporting Profile", company, force=True, ignore_permissions=True)
			filters = {"company": company, "fiscal_year": years[-1].name}
			run = run_statement(filters)
			profile = run.profile
			assert profile.is_default, profile
			meta = frappe.get_meta("Financial Reporting Profile")
			for fieldname in ("entity_type", "expense_analysis", "statement_scope", "reporting_unit"):
				assert profile[fieldname] == meta.get_field(fieldname).default, (
					fieldname,
					profile[fieldname],
				)
			assert not profile.present_eps and profile.labels == [] and profile.notes == []
			assert run.template.name == layouts.layout_name(layouts.BY_FUNCTION)
			assert run.title == "صورت سود و زیان" and run.unit == "Million Rial"
			message = report.get_message(run)
			assert "financial-reporting-profile/new" in message, message
			# Without a profile the account validation stays off: classifying is not forced.
			assert not frappe.db.exists("Financial Reporting Profile", company)

			# With a profile, its settings apply and the note is gone.
			_with_profile(company, entity_type="Non-profit")
			run = run_statement(filters)
			assert not run.profile.get("is_default") and run.title == "صورت درآمد و هزینه"
			assert "financial-reporting-profile/new" not in report.get_message(run)
			checked.append(company)
		finally:
			frappe.db.rollback(save_point="pl_defaults")
			frappe.clear_cache()
	return {"checked": checked}


def run_all():
	return {
		"registered": check_report_registered(),
		"defaults_without_profile": check_defaults_without_profile(),
		"unclassified": check_unclassified_is_reported(),
		"fixture": check_fixture_statement(),
		"classified": check_classified_companies(),
	}
