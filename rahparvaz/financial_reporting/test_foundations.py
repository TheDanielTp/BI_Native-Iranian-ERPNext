"""Checks for the reporting profile, the Iranian account categories and account classification.

Run with ``bench --site <site> execute rahparvaz.financial_reporting.test_foundations.run_all``.
Every write happens inside a savepoint that is rolled back, so the checks leave no data.
"""

import frappe

from rahparvaz.financial_reporting.classification import (
	EXPENSE_NATURES,
	NATURE_FIELD,
	SCOPE_FIELD,
	shipped_categories,
)


def check_categories():
	shipped = shipped_categories()
	assert len({category["account_category_name"] for category in shipped}) == len(shipped), "duplicate names"
	for category in shipped:
		root = frappe.db.get_value("Account Category", category["account_category_name"], "root_type")
		assert root == category["root_type"], (category["account_category_name"], root)
	return {"categories": len(shipped)}


def check_custom_fields():
	nature = frappe.get_meta("Account").get_field(NATURE_FIELD)
	assert nature and nature.fieldtype == "Select", nature
	assert [option for option in nature.options.split("\n") if option] == list(EXPENSE_NATURES)
	scope = frappe.get_meta("Financial Report Row").get_field(SCOPE_FIELD)
	assert scope and scope.options.split("\n") == ["", "Continuing", "Discontinued"], scope
	return {"fields": [NATURE_FIELD, SCOPE_FIELD]}


def _expect_error(function, fragment=None):
	try:
		function()
	except frappe.ValidationError as error:
		if fragment:
			assert fragment in str(error), str(error)
		frappe.clear_messages()
		return
	raise AssertionError(f"{function} was accepted")


def _company_with_groups():
	"""Any company that has both an Income and an Expense group account."""
	for company in frappe.get_all("Company", pluck="name"):
		groups = {
			root: frappe.db.get_value(
				"Account", {"company": company, "root_type": root, "is_group": 1}, "name"
			)
			for root in ("Income", "Expense", "Equity")
		}
		if all(groups.values()):
			return company, groups
	raise AssertionError("A company with Income, Expense and Equity group accounts is required")


def check_profile_validation():
	company = frappe.get_all("Company", pluck="name", limit=1)[0]

	def profile(**values):
		doc = frappe.get_doc({"doctype": "Financial Reporting Profile", "company": company, **values})
		return doc.validate

	_expect_error(profile(statement_scope="Consolidated"))
	_expect_error(profile(entity_type="Non-profit", present_eps=1))
	_expect_error(
		profile(labels=[{"reference_code": "REV", "label": "a"}, {"reference_code": "REV", "label": "b"}])
	)
	fiscal_year = frappe.get_all("Fiscal Year", pluck="name", limit=1)[0]
	_expect_error(
		profile(
			template_history=[
				{"fiscal_year": fiscal_year, "template": "x"},
				{"fiscal_year": fiscal_year, "template": "y"},
			]
		)
	)
	balance_sheet = frappe.db.get_value("Financial Report Template", {"report_type": "Balance Sheet"}, "name")
	if balance_sheet:
		_expect_error(profile(pl_template=balance_sheet))
	profile()()  # The defaults are valid.
	return {"company": company}


def check_account_validation():
	"""New accounts must be classified once the company has a profile; legacy ones are not blocked."""
	company, groups = _company_with_groups()
	income_category = next(
		c["account_category_name"] for c in shipped_categories() if c["root_type"] == "Income"
	)
	expense_category = next(
		c["account_category_name"] for c in shipped_categories() if c["root_type"] == "Expense"
	)
	equity_category = next(
		c["account_category_name"] for c in shipped_categories() if c["root_type"] == "Equity"
	)
	frappe.db.savepoint("reporting_foundations")
	try:
		# Accounts created before the company has a profile are legacy data.
		legacy = _new_account(company, groups["Income"], "Legacy").insert(ignore_permissions=True)
		if not frappe.db.exists("Financial Reporting Profile", company):
			frappe.get_doc({"doctype": "Financial Reporting Profile", "company": company}).insert(
				ignore_permissions=True
			)

		_expect_error(
			lambda: _new_account(company, groups["Income"], "No category").insert(ignore_permissions=True)
		)
		# A gain-or-loss account may take a category of the other performance side (H-17).
		_new_account(company, groups["Income"], "Other side", account_category=expense_category).insert(
			ignore_permissions=True
		)
		_expect_error(
			lambda: _new_account(
				company, groups["Expense"], "No nature", account_category=expense_category
			).insert(ignore_permissions=True)
		)
		_expect_error(
			lambda: _new_account(
				company, groups["Equity"], "Equity in income category", account_category=income_category
			).insert(ignore_permissions=True)
		)
		_new_account(company, groups["Income"], "Income ok", account_category=income_category).insert(
			ignore_permissions=True
		)
		expense = _new_account(
			company,
			groups["Expense"],
			"Expense ok",
			account_category=expense_category,
			**{NATURE_FIELD: EXPENSE_NATURES[1]},
		).insert(ignore_permissions=True)
		_new_account(company, groups["Equity"], "OCI ok", account_category=equity_category).insert(
			ignore_permissions=True
		)

		# A legacy unclassified account can still be edited; a classified one cannot lose its class.
		legacy.reload()
		legacy.account_name = "Legacy renamed"
		legacy.save(ignore_permissions=True)
		expense.reload()
		expense.set(NATURE_FIELD, "")
		_expect_error(lambda: expense.save(ignore_permissions=True))
	finally:
		frappe.db.rollback(save_point="reporting_foundations")
		frappe.clear_cache()
	return {"company": company}


def _new_account(company, parent, name, **values):
	return frappe.get_doc(
		{
			"doctype": "Account",
			"company": company,
			"parent_account": parent,
			"account_name": f"Reporting check {name}",
			"is_group": 0,
			**values,
		}
	)


def run_all():
	return {
		"categories": check_categories(),
		"custom_fields": check_custom_fields(),
		"profile_validation": check_profile_validation(),
		"account_validation": check_account_validation(),
	}
