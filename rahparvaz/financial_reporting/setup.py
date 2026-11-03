import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from rahparvaz.financial_reporting.classification import (
	EXPENSE_NATURES,
	NATURE_FIELD,
	SCOPE_FIELD,
	categories_path,
	shipped_balance_sheet_categories,
)
from rahparvaz.financial_reporting.inheritance import OWN_FIELD, mark_own_classifications
from rahparvaz.localization.standard_reports import REMAINING_FIELD


def after_migrate():
	from rahparvaz.financial_reporting.layouts import sync_layouts

	# Classifications set before inheritance existed are kept as each account's own.
	first_inheritance = not frappe.get_meta("Account").has_field(OWN_FIELD)
	create_reporting_custom_fields()
	if first_inheritance:
		mark_own_classifications()
	sync_account_categories()
	sync_layouts()


def create_reporting_custom_fields():
	create_custom_fields(
		{
			"Account": [
				{
					"fieldname": NATURE_FIELD,
					"label": "Expense Nature",
					"fieldtype": "Select",
					"options": "\n" + "\n".join(EXPENSE_NATURES),
					"insert_after": "account_category",
					"depends_on": "eval:doc.root_type == 'Expense'",
					"description": (
						"The nature of the expense, for the statement by nature and the disclosures "
						"of the statement by function (Iranian Accounting Standard 1, paras 96-98). "
						"Set it on a Kol account; its Moein accounts take it."
					),
				},
				{
					"fieldname": OWN_FIELD,
					"label": "Own Classification",
					"fieldtype": "Check",
					"insert_after": NATURE_FIELD,
					"depends_on": "eval:['Income', 'Expense', 'Equity'].includes(doc.root_type) && doc.parent_account",
					"description": (
						"Unticked: the account category and expense nature come from the parent account (the Kol) "
						"and follow it when it changes. Ticked: they were set on this account and stay. "
						"Untick to take the parent's again."
					),
				},
			],
			"Cost Center": [
				{
					"fieldname": "rahparvaz_discontinued_from",
					"label": "Discontinued Operation From",
					"fieldtype": "Date",
					"insert_after": "is_group",
					"description": (
						"Set when the operations of this cost center (and those under it) are classified as "
						"discontinued. Statements ending on or after this date present their results as "
						"discontinued operations, for every period shown (Iranian Accounting Standard 31)."
					),
				},
			],
			"Financial Report Row": [
				{
					"fieldname": SCOPE_FIELD,
					"label": "Operation Scope",
					"fieldtype": "Select",
					"options": "\nContinuing\nDiscontinued",
					"insert_after": "balance_type",
					"depends_on": "eval:doc.data_source == 'Account Data'",
					"description": (
						"Empty: all operations. Continuing or Discontinued restricts the row to the "
						"operations of that kind (Iranian Accounting Standard 31)."
					),
				},
				{
					"fieldname": REMAINING_FIELD,
					"label": "Remaining Accounts",
					"fieldtype": "Check",
					"insert_after": SCOPE_FIELD,
					"depends_on": "eval:doc.data_source == 'Account Data'",
					"description": (
						"The row takes only the accounts of its filter that no other shown row of the same "
						"operations takes, such as accounts not classified yet, so the statement always "
						"adds up to the ledger."
					),
				},
			],
		},
		update=True,
	)
	frappe.clear_cache(doctype="Account")
	frappe.clear_cache(doctype="Financial Report Row")


def sync_account_categories():
	"""Create the app's Iranian Account Categories that do not exist yet.

	ERPNext only imports an app's categories (``account_categories.json``) when a company is
	created; existing sites need them on migrate too, and those of the statement of financial
	position always come from here. Existing categories are never changed.
	"""
	from erpnext.accounts.doctype.account_category.account_category import (
		create_account_categories,
		import_account_categories,
	)

	import_account_categories(categories_path())
	create_account_categories([frappe._dict(category) for category in shipped_balance_sheet_categories()])
