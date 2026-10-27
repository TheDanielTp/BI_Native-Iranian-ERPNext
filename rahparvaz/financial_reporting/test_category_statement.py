"""An account category may not move an account into another statement.

Run with ``bench --site <site> run-tests --module`` and this module's dotted path.
"""

import frappe
from frappe.tests import IntegrationTestCase

from rahparvaz.financial_reporting.validation import _validate_category_root


class TestCategoryStatement(IntegrationTestCase):
	def category(self, root_type):
		name = frappe.db.get_value("Account Category", {"root_type": root_type}, order_by="name")
		self.assertTrue(name, f"An Account Category of root type {root_type} is required")
		return name

	def account(self, root_type, category):
		return frappe._dict(root_type=root_type, account_category=category)

	def test_income_and_expense_categories_may_cross(self):
		# ERPNext's Standard chart: "Gain/Loss on Asset Disposal" (Expense) in "Other Operating Income".
		_validate_category_root(self.account("Expense", "Other Operating Income"))
		_validate_category_root(self.account("Income", self.category("Expense")))

	def test_categories_of_another_statement_are_refused(self):
		with self.assertRaises(frappe.ValidationError):
			_validate_category_root(self.account("Asset", self.category("Income")))
		with self.assertRaises(frappe.ValidationError):
			_validate_category_root(self.account("Expense", self.category("Liability")))

	def test_same_root_and_no_category_pass(self):
		_validate_category_root(self.account("Asset", self.category("Asset")))
		_validate_category_root(self.account("Expense", None))
