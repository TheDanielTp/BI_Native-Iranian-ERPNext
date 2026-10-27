"""Checks for the Account Classification Review report.

Run with ``bench --site <site> execute
rahparvaz.rah_parvaz.report.account_classification_review.test_account_classification_review.run_all``.
Writes happen inside a savepoint that is rolled back.
"""

import frappe

from rahparvaz.financial_reporting.classification import EXPENSE_NATURES, NATURE_FIELD, shipped_categories
from rahparvaz.financial_reporting.test_foundations import _company_with_groups, _expect_error, _new_account
from rahparvaz.localization.test_standard_reports import _company_years, gl_result
from rahparvaz.rah_parvaz.report.account_classification_review import account_classification_review as review


def check_every_account_listed():
	"""For every company-year: each income and expense ledger account is listed once, and the
	period movements of the listed accounts add up to the GL result."""
	checked = []
	for year in _company_years():
		rows = review.review_rows(year.company, year.year_start_date, year.year_end_date)
		names = [row["account"] for row in rows]
		assert len(names) == len(set(names)), "an account is listed twice"
		expected = set(
			frappe.get_all(
				"Account",
				filters={
					"company": year.company,
					"is_group": 0,
					"root_type": ("in", ("Income", "Expense")),
					"is_memorandum": 0,
				},
				pluck="name",
			)
		)
		assert expected <= set(names), expected - set(names)
		movement = sum(row["net_movement"] for row in rows if row["root_type"] in ("Income", "Expense"))
		result = gl_result(year.company, year.year_start_date, year.year_end_date)
		assert abs(movement + result) < 0.01, (year.company, year.name, movement, result)
		order = [review.STATUSES.index(row["status"]) for row in rows]
		assert order == sorted(order), "rows are not ordered by status"
		checked.append((year.company, year.name, len(rows)))
	return {"checked": checked}


def check_statuses_and_assignment():
	company, groups = _company_with_groups()
	expense_category = next(
		c["account_category_name"] for c in shipped_categories() if c["root_type"] == "Expense"
	)
	income_category = next(
		c["account_category_name"] for c in shipped_categories() if c["root_type"] == "Income"
	)
	foreign = frappe.db.get_value(
		"Account Category",
		{
			"root_type": "Expense",
			"name": ("not in", [c["account_category_name"] for c in shipped_categories()]),
		},
		"name",
	)
	frappe.db.savepoint("classification_review")
	try:
		expense = _new_account(company, groups["Expense"], "Review expense").insert(ignore_permissions=True)
		income = _new_account(company, groups["Income"], "Review income").insert(ignore_permissions=True)

		def status(account):
			return next(row["status"] for row in review.review_rows(company) if row["account"] == account)

		assert status(expense.name) == review.UNCLASSIFIED
		review.assign_classification([expense.name], account_category=expense_category)
		assert status(expense.name) == review.NO_NATURE
		review.assign_classification([expense.name], expense_nature=EXPENSE_NATURES[0])
		assert status(expense.name) == review.CLASSIFIED
		assert frappe.db.get_value("Account", expense.name, NATURE_FIELD) == EXPENSE_NATURES[0]
		if foreign:
			frappe.db.set_value("Account", expense.name, "account_category", foreign)
			assert status(expense.name) == review.FOREIGN_CATEGORY
		# A category of the wrong root type is refused by the Account validation.
		_expect_error(lambda: review.assign_classification([income.name], account_category=expense_category))
		_expect_error(lambda: review.assign_classification([income.name], expense_nature=EXPENSE_NATURES[0]))
		review.assign_classification([income.name], account_category=income_category)
		assert status(income.name) == review.CLASSIFIED
		frappe.db.set_value("Account", income.name, "account_category", expense_category)
		assert status(income.name) == review.ROOT_MISMATCH
		frappe.db.set_value("Account", income.name, "disabled", 1)
		_columns, data, _message, _chart, summary = review.execute({"company": company, "only_issues": 1})
		assert all(row["status"] != review.CLASSIFIED for row in data)
		assert sum(item["value"] for item in summary) >= len(data)
	finally:
		frappe.db.rollback(save_point="classification_review")
		frappe.clear_cache()
	return {"company": company}


def run_all():
	return {
		"every_account_listed": check_every_account_listed(),
		"statuses_and_assignment": check_statuses_and_assignment(),
	}
