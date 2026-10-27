"""Checks for restated comparatives (Iranian Accounting Standard 34) and earnings per share (Standard 30).

Run with ``bench --site <site> execute rahparvaz.financial_reporting.test_restatement_and_eps.run_all``.
Everything happens inside savepoints that are rolled back.
"""

import frappe
from frappe.utils import add_days, date_diff

from rahparvaz.financial_reporting.eps import weighted_shares
from rahparvaz.financial_reporting.statements import run_statement, statement_years
from rahparvaz.financial_reporting.test_foundations import _expect_error
from rahparvaz.financial_reporting.test_layouts import SCALE, _fixture_target, _post_fixture
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement import (
	iranian_profit_and_loss_statement as report,
)
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement.test_iranian_profit_and_loss_statement import (
	_classify_everything,
	_with_profile,
)


def _setup():
	year, groups, balancing = _fixture_target()
	years = statement_years(year.company, year.name)
	assert len(years) == 2, "the check needs a fiscal year with a previous year"
	_classify_everything(year.company)
	_post_fixture(year, groups, balancing)
	fixture = {
		name: frappe.db.get_value("Account", {"company": year.company, "account_name": name}, "name")
		for name in ("Layout check 00", "Layout check 05")
	}
	return year, years[1], groups, balancing, fixture


def check_restatement():
	frappe.db.savepoint("restatement")
	try:
		year, prior, _groups, _balancing, fixture = _setup()
		_with_profile(year.company, reporting_unit="Rial")
		filters = {"company": year.company, "fiscal_year": year.name}
		before = run_statement(filters)
		assert not before.restated

		def restatement(lines, **values):
			return frappe.get_doc(
				{
					"doctype": "Comparative Restatement",
					"company": year.company,
					"fiscal_year": prior.name,
					"reason": "Correction of an Error",
					"lines": lines,
					**values,
				}
			)

		# Lines must be income or expense ledger accounts of the company, with an effect.
		balance_sheet = frappe.db.get_value(
			"Account", {"company": year.company, "root_type": "Asset", "is_group": 0}, "name"
		)
		_expect_error(
			lambda: restatement([{"account": balance_sheet, "amount": 1}]).insert(ignore_permissions=True)
		)
		_expect_error(
			lambda: restatement([{"account": fixture["Layout check 00"], "amount": 0}]).insert(
				ignore_permissions=True
			)
		)

		doc = restatement(
			[
				{
					"account": fixture["Layout check 00"],
					"amount": 10 * SCALE,
					"description": "Revenue cut-off",
				},
				{
					"account": fixture["Layout check 05"],
					"amount": -25 * SCALE,
					"description": "Unrecorded expense",
				},
			]
		).insert(ignore_permissions=True)
		draft = run_statement(filters)
		assert not draft.restated, "a draft restatement must not be applied"
		doc.submit()

		run = run_statement(filters)
		moved = {
			code: tuple(round((run.exact[code][i] - before.exact[code][i]) / SCALE, 6) for i in (0, 1))
			for code in ("REV", "SGA", "OP", "NP", "VAL_DIFF")
		}
		assert moved == {
			"REV": (0, 10),
			"SGA": (0, -25),
			"OP": (0, -15),
			"NP": (0, -15),
			"VAL_DIFF": (0, 0),
		}, moved
		assert not run.issues, run.issues
		columns = report.get_columns(run)
		assert (
			"(تجدید ارائه شده)" in columns[3]["label"] and "(تجدید ارائه شده)" not in columns[2]["label"]
		), columns
		rev = next(line for line in run.lines if line.reference_code == "REV")
		detail = next(item for item in rev.accounts if item.account == fixture["Layout check 00"])
		assert round(detail.amounts[1] / SCALE, 6) == 10, detail

		doc.cancel()
		after = run_statement(filters)
		assert not after.restated and after.exact["NP"] == before.exact["NP"]
	finally:
		frappe.db.rollback(save_point="restatement")
		frappe.clear_cache()
	return {"company": year.company, "restated": prior.name, "moved": moved}


def check_weighted_shares():
	year, _groups, _balancing = _fixture_target()
	prior = statement_years(year.company, year.name)[1]
	frappe.db.savepoint("shares")
	try:
		frappe.db.delete("Share Capital Movement", {"company": year.company})
		issue_date = add_days(year.year_start_date, 100)
		for movement_type, date, shares in (
			("Opening Balance", add_days(prior.year_start_date, -1), 1000),
			("Issue", issue_date, 500),
			("Bonus Issue", add_days(year.year_start_date, 200), 300),
			("Treasury Purchase", add_days(prior.year_start_date, 0), 100),
		):
			frappe.get_doc(
				{
					"doctype": "Share Capital Movement",
					"company": year.company,
					"movement_date": date,
					"movement_type": movement_type,
					"number_of_shares": shares,
				}
			).insert(ignore_permissions=True)
		_expect_error(
			lambda: frappe.get_doc(
				{
					"doctype": "Share Capital Movement",
					"company": year.company,
					"movement_date": year.year_start_date,
					"movement_type": "Issue",
					"number_of_shares": 0,
				}
			).insert(ignore_permissions=True)
		)
		days = date_diff(year.year_end_date, year.year_start_date) + 1
		expected_current = 1000 - 100 + 300 + 500 * (date_diff(year.year_end_date, issue_date) + 1) / days
		current = weighted_shares(year.company, year.year_start_date, year.year_end_date, year.year_end_date)
		assert abs(current - expected_current) < 1e-6, (current, expected_current)
		# The bonus issue is retrospective: the prior year has it too. The treasury purchase on
		# its first day is outstanding-reducing for the whole year.
		comparative = weighted_shares(
			year.company, prior.year_start_date, prior.year_end_date, year.year_end_date
		)
		assert abs(comparative - 1200) < 1e-6, comparative
		# A statement issued before the bonus issue does not include it.
		earlier = weighted_shares(
			year.company, prior.year_start_date, prior.year_end_date, prior.year_end_date
		)
		assert abs(earlier - 900) < 1e-6, earlier
	finally:
		frappe.db.rollback(save_point="shares")
	return {"current": current, "comparative": comparative}


def check_eps_lines():
	frappe.db.savepoint("eps")
	try:
		year, prior, _groups, _balancing, _fixture = _setup()
		frappe.db.delete("Share Capital Movement", {"company": year.company})
		frappe.get_doc(
			{
				"doctype": "Share Capital Movement",
				"company": year.company,
				"movement_date": add_days(prior.year_start_date, -1),
				"movement_type": "Opening Balance",
				"number_of_shares": 1_000_000,
			}
		).insert(ignore_permissions=True)
		_with_profile(year.company, reporting_unit="Million Rial", present_eps=1)
		run = run_statement({"company": year.company, "fiscal_year": year.name})
		eps = {
			line.reference_code: line.amounts
			for line in run.lines
			if line.get("per_share") and not line.heading
		}
		exact = {code: run.exact[code][0] for code in ("OP", "PBT", "TAX", "NP_CONT", "DISC", "NP")}
		operating_tax = exact["TAX"] * exact["OP"] / exact["PBT"]
		assert eps["EPS_OP"][0] == round((exact["OP"] + operating_tax) / 1_000_000), eps
		assert eps["EPS_NONOP"][0] == round(
			(exact["PBT"] - exact["OP"] + exact["TAX"] - operating_tax) / 1_000_000
		), eps
		assert eps["EPS_CONT"][0] == round(exact["NP_CONT"] / 1_000_000) and eps["EPS"][0] == round(
			exact["NP"] / 1_000_000
		)
		assert abs(eps["EPS_OP"][0] + eps["EPS_NONOP"][0] - eps["EPS_CONT"][0]) <= 1, eps
		assert "EPS_DIL" not in eps and "EPS_DISC" not in eps, eps
		assert not run.issues, run.issues

		# Dilution shows diluted lines.
		_with_profile(
			year.company,
			reporting_unit="Million Rial",
			present_eps=1,
			dilution=[
				{"fiscal_year": year.name, "potential_shares": 250_000, "profit_adjustment": 5 * SCALE}
			],
		)
		diluted = run_statement({"company": year.company, "fiscal_year": year.name})
		eps = {
			line.reference_code: line.amounts
			for line in diluted.lines
			if line.get("per_share") and not line.heading
		}
		assert eps["EPS_DIL"][0] == round((exact["NP"] + 5 * SCALE) / 1_250_000), eps
		data = report.get_data(diluted)
		assert all(row["per_share"] for row in data if row["reference_code"].startswith("EPS")), data
		assert any(row["reference_code"] == "H_EPS" and row["is_heading"] for row in data), data

		# Without shares the statement says so instead of dividing by zero.
		frappe.db.delete("Share Capital Movement", {"company": year.company})
		empty = run_statement({"company": year.company, "fiscal_year": year.name})
		assert any("Share Capital" in issue or "سهام" in issue for issue in empty.issues), empty.issues
		# A non-profit entity has no earnings per share.
		_with_profile(year.company, entity_type="Non-profit")
		assert not any(
			line.get("per_share")
			for line in run_statement({"company": year.company, "fiscal_year": year.name}).lines
		)
	finally:
		frappe.db.rollback(save_point="eps")
		frappe.clear_cache()
	return {"company": year.company, "eps": {code: values[0] for code, values in eps.items()}}


def run_all():
	return {
		"restatement": check_restatement(),
		"weighted_shares": check_weighted_shares(),
		"eps": check_eps_lines(),
	}
