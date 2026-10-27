"""Checks for discontinued operations (Iranian Accounting Standard 31).

Run with ``bench --site <site> execute rahparvaz.financial_reporting.test_discontinued.run_all``.
Everything is posted inside a savepoint that is rolled back.
"""

import frappe
from frappe.utils import add_days

from rahparvaz.financial_reporting.statements import run_statement, statement_years
from rahparvaz.financial_reporting.test_layouts import SCALE, _fixture_target, _post_fixture
from rahparvaz.localization.standard_reports import DISCONTINUED_FIELD, discontinued_cost_centers
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement.test_iranian_profit_and_loss_statement import (
	_classify_everything,
	_with_profile,
)


def _post(company, posting_date, balancing, cost_center, lines):
	rows = [
		{
			"account": account,
			"credit_in_account_currency": max(amount, 0) * SCALE,
			"debit_in_account_currency": max(-amount, 0) * SCALE,
			"cost_center": cost_center,
		}
		for account, amount in lines
	]
	total = sum(amount for _account, amount in lines) * SCALE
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
			"company": company,
			"voucher_type": "Journal Entry",
			"posting_date": posting_date,
			"accounts": rows,
			"user_remark": "Discontinued check",
		}
	)
	journal.insert(ignore_permissions=True)
	journal.submit()


def check_discontinued_operations():
	year, groups, balancing = _fixture_target()
	years = statement_years(year.company, year.name)
	assert len(years) == 2, "the check needs a fiscal year with a previous year"
	prior = years[1]
	frappe.db.savepoint("discontinued")
	try:
		_classify_everything(year.company)
		_with_profile(year.company, reporting_unit="Rial")
		filters = {"company": year.company, "fiscal_year": year.name}
		before = run_statement(filters).exact
		before_prior = run_statement(
			{"company": year.company, "fiscal_year": prior.name, "comparative": 0}
		).exact

		_post_fixture(year, groups, balancing)
		revenue = frappe.db.get_value(
			"Account", {"company": year.company, "account_name": "Layout check 00"}, "name"
		)
		admin = frappe.db.get_value(
			"Account", {"company": year.company, "account_name": "Layout check 05"}, "name"
		)
		root = frappe.db.get_value(
			"Cost Center",
			{"company": year.company, "is_group": 1, "parent_cost_center": ("in", ("", None))},
			"name",
		)
		component = frappe.get_doc(
			{
				"doctype": "Cost Center",
				"company": year.company,
				"parent_cost_center": root,
				"cost_center_name": "Discontinued check",
				"is_group": 0,
			}
		).insert(ignore_permissions=True)
		_post(
			year.company,
			add_days(year.year_start_date, 20),
			balancing,
			component.name,
			[(revenue, 100), (admin, -30)],
		)
		_post(year.company, add_days(prior.year_start_date, 20), balancing, component.name, [(revenue, 40)])

		# Before classification, the component is continuing in both years.
		run = run_statement(filters)

		def moved(code, column, base=before):
			return round((run.exact[code][column] - base.get(code, [0, 0])[column]) / SCALE, 6)

		assert moved("REV", 0) == 1050 and moved("DISC", 0) == 0 and moved("NP", 0) == 517, (
			moved("REV", 0),
			moved("DISC", 0),
		)

		component.db_set(DISCONTINUED_FIELD, year.year_start_date)
		assert component.name in discontinued_cost_centers(year.company, year.year_end_date)
		run = run_statement(filters)
		result = {
			code: (moved(code, 0), moved(code, 1))
			for code in ("REV", "SGA", "NP_CONT", "DISC", "NP", "VAL_DIFF")
		}
		assert result["REV"] == (950, 0), result
		assert result["SGA"] == (-180, 0), result
		assert result["NP_CONT"] == (447, 0), result
		# The comparative year is re-presented: its 40 from the component is discontinued too.
		assert result["DISC"] == (70, 40), result
		assert result["NP"] == (517, 40), result
		assert result["VAL_DIFF"] == (0, 0), result
		assert not run.issues, run.issues
		codes = [line.reference_code for line in run.lines]
		assert codes.index("H_DISC") < codes.index("DISC") < codes.index("NP"), codes

		# A statement for the earlier year, issued before the classification, is unchanged.
		earlier = run_statement({"company": year.company, "fiscal_year": prior.name, "comparative": 0})
		assert round((earlier.exact["REV"][0] - before_prior["REV"][0]) / SCALE, 6) == 40
		assert round((earlier.exact["DISC"][0] - before_prior.get("DISC", [0])[0]) / SCALE, 6) == 0
		assert "H_DISC" not in [line.reference_code for line in earlier.lines]
	finally:
		frappe.db.rollback(save_point="discontinued")
		frappe.clear_cache()
	return {"company": year.company, "years": [year.name, prior.name], "moved": result}


def run_all():
	return {"discontinued": check_discontinued_operations()}
