"""How accounts are classified for the Iranian performance statements.

Every income, expense and comprehensive-income account carries two independent
attributes:

* its **function category** (ERPNext's ``Account.account_category``): which line of the
  statement by function it belongs to. The app's Iranian categories are data, in
  ``rah_parvaz/financial_report_template/account_categories.json``.
* for expenses, its **nature** (``Account.rahparvaz_expense_nature``): which line of the
  statement by nature it belongs to, and what the function statement must disclose
  (Iranian Accounting Standard 1, paras 96-98).

Classification is per ledger account, never by position in the chart or code prefix.
"""

import json
import os

import frappe

NATURE_FIELD = "rahparvaz_expense_nature"
SCOPE_FIELD = "rahparvaz_operation_scope"

MATERIALS = "Materials and Supplies Consumed"
# Changes in finished goods and work in progress: the periodic inventory adjustment and the
# absorption accounts that move costs into inventory, recorded in the P&L accounts.
CHANGES_IN_INVENTORIES = "Changes in Inventories of Finished Goods and Work in Progress"
EMPLOYEE_BENEFITS = "Employee Benefits"
DEPRECIATION = "Depreciation of Property, Plant and Equipment"
AMORTISATION = "Amortisation of Intangible Assets"
OTHER_EXPENSES = "Other Expenses"
EXPENSE_NATURES = (
	CHANGES_IN_INVENTORIES,
	MATERIALS,
	EMPLOYEE_BENEFITS,
	DEPRECIATION,
	AMORTISATION,
	OTHER_EXPENSES,
)

# Root types whose ledger accounts must be classified once a company has a profile.
PERFORMANCE_ROOT_TYPES = ("Income", "Expense")


def categories_path():
	return os.path.join(frappe.get_module_path("Rah Parvaz"), "financial_report_template")


def shipped_categories():
	"""The app's Iranian Account Categories, as shipped."""
	with open(os.path.join(categories_path(), "account_categories.json"), encoding="utf-8") as handle:
		return json.load(handle)


def shipped_balance_sheet_categories():
	"""The app's Iranian Account Categories of the statement of financial position, as shipped.

	The equity accounts of other comprehensive income keep their categories in
	``account_categories.json``; the statement of financial position places them too.
	"""
	with open(os.path.join(categories_path(), "balance_sheet_categories.json"), encoding="utf-8") as handle:
		return json.load(handle)


def shipped_category_names(root_type=None):
	return {
		category["account_category_name"]
		for category in shipped_categories()
		if root_type is None or category["root_type"] == root_type
	}
