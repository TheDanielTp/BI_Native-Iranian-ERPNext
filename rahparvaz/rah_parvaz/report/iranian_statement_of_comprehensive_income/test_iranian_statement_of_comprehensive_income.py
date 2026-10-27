"""Checks for the Iranian Statement of Comprehensive Income.

Run with ``bench --site <site> execute
rahparvaz.rah_parvaz.report.iranian_statement_of_comprehensive_income.test_iranian_statement_of_comprehensive_income.run_all``.
Everything happens inside savepoints that are rolled back.
"""

import frappe

from rahparvaz.financial_reporting.statements import run_statement
from rahparvaz.financial_reporting.test_layouts import SCALE, _fixture_target, _post_fixture
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement.test_iranian_profit_and_loss_statement import (
	_with_profile,
)
from rahparvaz.rah_parvaz.report.iranian_statement_of_comprehensive_income import (
	iranian_statement_of_comprehensive_income as report,
)

REPORT = "Iranian Statement of Comprehensive Income"


def check_registered():
	doc = frappe.get_doc("Report", REPORT)
	assert (doc.prepared_report, doc.disable_prepared_report_automation) == (0, 1)
	return {"report": REPORT}


def check_fixture():
	year, groups, balancing = _fixture_target()
	frappe.db.savepoint("ci_fixture")
	try:
		frappe.db.set_value(
			"Account", {"company": year.company}, "account_category", None, update_modified=False
		)
		_with_profile(year.company, reporting_unit="Rial")
		filters = {"company": year.company, "fiscal_year": year.name, "comparative": 0}
		before = run_statement(filters, "comprehensive_income").exact
		_columns, data, message = report.execute(filters)
		if not report.has_other_comprehensive_income(run_statement(filters, "comprehensive_income")):
			# Without any other item the standard does not ask for the statement.
			assert data == [] and "ارائه آن مورد ندارد" in message, message

		_post_fixture(year, groups, balancing)
		run = run_statement(filters, "comprehensive_income")
		moved = {
			code: round((run.exact[code][0] - before.get(code, [0])[0]) / SCALE, 6)
			for code in run.exact
			if run.exact[code] and not isinstance(run.exact[code][0], str)
		}
		expected = {"NP": 447, "OCI_REVAL": 200, "OCI_FX": -30, "OCI_TAX": -50, "OCI_TOT": 120, "CI": 567}
		for code, value in expected.items():
			assert moved[code] == value, (code, moved[code], value)
		_columns, data, message = report.execute(filters)
		order = [row["reference_code"] for row in data]
		# Empty optional items are not shown; both OCI groups keep their headings.
		assert order == ["NP", "H_OCI", "H_NR", "OCI_REVAL", "H_R", "OCI_FX", "OCI_TAX", "OCI_TOT", "CI"], (
			order
		)
		assert [row["indent"] for row in data if row["reference_code"] in ("H_NR", "OCI_REVAL")] == [1, 2]

		_with_profile(year.company, entity_type="Non-profit", reporting_unit="Rial")
		run = run_statement(filters, "comprehensive_income")
		assert run.title == "صورت درآمد و هزینه جامع"
		labels = {line.reference_code: line.label for line in run.lines}
		assert labels["NP"] == "مازاد (کسری) درآمد بر هزینه" and labels["CI"] == "مازاد (کسری) جامع دوره", (
			labels
		)
	finally:
		frappe.db.rollback(save_point="ci_fixture")
		frappe.clear_cache()
	return {"company": year.company, "moved": {code: moved[code] for code in expected}}


def check_real_data_omission():
	"""On the site's data (no comprehensive-income accounts) the statement is not presented."""
	checked = []
	for company in frappe.get_all("Company", pluck="name"):
		frappe.db.savepoint("ci_real")
		try:
			_with_profile(company)
			try:
				run = run_statement({"company": company}, "comprehensive_income")
			except frappe.ValidationError:
				frappe.clear_messages()
				continue  # no fiscal year for today's date
			if not report.has_other_comprehensive_income(run):
				_columns, data, message = report.execute({"company": company})
				assert data == [] and "ارائه آن مورد ندارد" in message
			checked.append(company)
		finally:
			frappe.db.rollback(save_point="ci_real")
			frappe.clear_cache()
	return {"checked": checked}


def run_all():
	return {
		"registered": check_registered(),
		"fixture": check_fixture(),
		"real_data": check_real_data_omission(),
	}
