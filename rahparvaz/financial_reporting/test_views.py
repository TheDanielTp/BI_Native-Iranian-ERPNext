"""Checks for the interim (Iranian Accounting Standard 22) and management views, and the
expense-by-nature disclosure (Standard 1, para 98).

Run with ``bench --site <site> execute rahparvaz.financial_reporting.test_views.run_all``.
Everything happens inside savepoints that are rolled back.
"""

import frappe
from frappe.utils import add_days

from rahparvaz.financial_reporting.statements import run_statement
from rahparvaz.financial_reporting.test_layouts import SCALE, _fixture_target, _post_fixture
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement import (
	iranian_profit_and_loss_statement as report,
)
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement.test_iranian_profit_and_loss_statement import (
	_classify_everything,
	_with_profile,
	_years_by_company,
)

TOLERANCE = 0.5


def _numeric(run):
	return {code: values for code, values in run.exact.items() if values and not isinstance(values[0], str)}


def check_views_reconcile():
	"""Months add up to the year; quarters and year-to-date add up from the months."""
	checked = []
	for company, years in _years_by_company().items():
		frappe.db.savepoint("views")
		try:
			_classify_everything(company)
			_with_profile(company, reporting_unit="Rial")
			for year in years:
				base = {"company": company, "fiscal_year": year.name}
				statutory = run_statement(base)
				monthly = run_statement({**base, "view": "Management"})
				quarterly = run_statement(
					{**base, "view": "Management", "management_periodicity": "Quarterly"}
				)
				for run in (statutory, monthly, quarterly):
					assert not run.issues, (company, year.name, run.view, run.issues)
				keys = [column.key for column in monthly.columns]
				month_keys = [key for key in keys if key.startswith("m")]
				assert len(month_keys) == 12, keys
				total = keys.index("total")
				for code, values in _numeric(monthly).items():
					assert (
						abs(sum(values[keys.index(key)] for key in month_keys) - values[total]) < TOLERANCE
					), (company, year.name, code)
					assert abs(values[total] - statutory.exact[code][0]) < TOLERANCE, (
						company,
						year.name,
						code,
					)
					if "prior" in keys:
						assert abs(values[keys.index("prior")] - statutory.exact[code][1]) < TOLERANCE, (
							company,
							year.name,
							code,
						)
					quarter_values = quarterly.exact[code]
					assert abs(sum(quarter_values[:4]) - values[total]) < TOLERANCE, (
						company,
						year.name,
						code,
					)
				revenue = next((line for line in monthly.lines if line.reference_code == "REV"), None)
				if revenue and monthly.exact["REV"][total]:
					assert revenue.percent == 100.0, revenue.percent
				columns, _data, *_rest = report.execute({**base, "view": "Management"})
				trailing = ["percent", "change"] if "prior" in keys else ["percent"]
				assert [column["fieldname"] for column in columns][-len(trailing) :] == trailing, columns
				assert not any(column["fieldname"] == "note" for column in columns)

				prior_months = None
				if len(years) > 1 and year != years[0]:
					prior_year = next(
						other for other in years if other.year_end_date == add_days(year.year_start_date, -1)
					)
					prior_months = run_statement(
						{
							"company": company,
							"fiscal_year": prior_year.name,
							"view": "Management",
							"comparative": 0,
						}
					)
				for quarter in (1, 2, 3, 4):
					interim = run_statement({**base, "view": "Interim", "interim_quarter": quarter})
					assert not interim.issues, (company, year.name, quarter, interim.issues)
					columns = {column.key: index for index, column in enumerate(interim.columns)}
					assert ("ytd" in columns) == (quarter > 1), columns
					for code, values in _numeric(interim).items():
						months = monthly.exact[code]
						expected = sum(
							months[keys.index(f"m{index}")] for index in range(3 * (quarter - 1), 3 * quarter)
						)
						assert abs(values[columns["q"]] - expected) < TOLERANCE, (
							company,
							year.name,
							quarter,
							code,
						)
						if quarter > 1:
							to_date = sum(months[keys.index(f"m{index}")] for index in range(3 * quarter))
							assert abs(values[columns["ytd"]] - to_date) < TOLERANCE, (
								company,
								year.name,
								quarter,
								code,
							)
						if quarter == 4:
							assert abs(values[columns["ytd"]] - statutory.exact[code][0]) < TOLERANCE
						if prior_months and "qp" in columns:
							prior_keys = [column.key for column in prior_months.columns]
							expected = sum(
								prior_months.exact[code][prior_keys.index(f"m{index}")]
								for index in range(3 * (quarter - 1), 3 * quarter)
							)
							assert abs(values[columns["qp"]] - expected) < TOLERANCE, (
								company,
								year.name,
								quarter,
								code,
							)
				checked.append((company, year.name))
		finally:
			frappe.db.rollback(save_point="views")
			frappe.clear_cache()
	assert checked
	return {"checked": checked}


def check_nature_disclosure_and_interim_eps():
	year, groups, balancing = _fixture_target()
	frappe.db.savepoint("nature")
	try:
		_classify_everything(year.company)
		frappe.db.delete("Share Capital Movement", {"company": year.company})
		frappe.get_doc(
			{
				"doctype": "Share Capital Movement",
				"company": year.company,
				"movement_date": add_days(year.year_start_date, -400),
				"movement_type": "Opening Balance",
				"number_of_shares": 1000,
			}
		).insert(ignore_permissions=True)
		_with_profile(year.company, reporting_unit="Rial", present_eps=1)
		filters = {
			"company": year.company,
			"fiscal_year": year.name,
			"comparative": 0,
			"show_nature_disclosure": 1,
		}
		before = {
			line.reference_code: line.amounts[0]
			for line in run_statement(filters).lines
			if line.reference_code.startswith("NAT_")
		}
		_post_fixture(year, groups, balancing)
		run = run_statement(filters)
		after = {
			line.reference_code: line.amounts[0]
			for line in run.lines
			if line.reference_code.startswith("NAT_")
		}
		moved = {code: round((after[code] - before[code]) / SCALE, 6) for code in after}
		# Employee benefits: selling (−100) and a non-operating expense (−7); depreciation:
		# the share of an associate's loss posted with that nature (−5); amortisation: −10.
		assert moved == {"NAT_EMP": -107, "NAT_DEP": -5, "NAT_AMORT": -10}, moved
		data = report.get_data(run, {"show_account_details": 1})
		assert any(row.get("reference_code") == "H_NATURE" for row in data)
		# Disclosure lines drill down to their accounts but are not expanded into detail rows.
		position = next(index for index, row in enumerate(data) if row.get("reference_code") == "NAT_EMP")
		assert not data[position + 1].get("is_account"), data[position + 1]

		# By nature the statement shows these on its face: no separate disclosure.
		_with_profile(year.company, reporting_unit="Rial", present_eps=1, expense_analysis="By Nature")
		assert not any(line.reference_code.startswith("NAT_") for line in run_statement(filters).lines)

		# Interim EPS: one value per column.
		_with_profile(year.company, reporting_unit="Rial", present_eps=1)
		interim = run_statement(
			{"company": year.company, "fiscal_year": year.name, "view": "Interim", "interim_quarter": 2}
		)
		eps = next(line for line in interim.lines if line.reference_code == "EPS")
		assert len(eps.amounts) == len(interim.columns), (eps.amounts, interim.columns)
	finally:
		frappe.db.rollback(save_point="nature")
		frappe.clear_cache()
	return {"company": year.company, "moved": moved, "interim_eps": eps.amounts}


def run_all():
	return {"views": check_views_reconcile(), "nature_and_eps": check_nature_disclosure_and_interim_eps()}
