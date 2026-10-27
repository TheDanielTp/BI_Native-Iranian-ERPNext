"""Keep the classification of a reporting company's accounts complete.

Once a company has a Financial Reporting Profile, a new income or expense ledger account
must be given a function category, and an expense account also its nature. An existing
account must not lose either. Accounts that were never classified are listed by the
Account Classification Review report and refused by the statements, so an unclassified
account can never silently drop out of a statement.
"""

import frappe
from frappe import _

from rahparvaz.financial_reporting.classification import NATURE_FIELD, PERFORMANCE_ROOT_TYPES
from rahparvaz.financial_reporting.inheritance import apply_inheritance


def validate_account(doc, method=None):
	# A Moein takes its Kol's classification unless one is set on it (inheritance.py).
	apply_inheritance(doc)
	# A category of another root type would put the account in the wrong statement; that
	# holds for every company, with or without a profile.
	_validate_category_root(doc)
	if doc.is_group or doc.get("is_memorandum") or not doc.company:
		return
	if not frappe.db.exists("Financial Reporting Profile", doc.company):
		return
	if doc.root_type not in PERFORMANCE_ROOT_TYPES:
		return
	previous = None if doc.is_new() else doc.get_doc_before_save()
	required = [("account_category", _("Account Category"))]
	if doc.root_type == "Expense":
		required.append((NATURE_FIELD, _("Expense Nature")))
	for fieldname, label in required:
		if doc.get(fieldname):
			continue
		if previous is None or previous.get(fieldname) or _became_ledger_account(doc, previous):
			frappe.throw(
				_(
					"{0} is required for income and expense accounts of a company with a Financial Reporting Profile."
				).format(label),
				title=_("Account Classification"),
			)


def _became_ledger_account(doc, previous):
	return bool(previous.is_group) or previous.root_type not in PERFORMANCE_ROOT_TYPES


def _validate_category_root(doc):
	if not doc.get("account_category"):
		return
	category_root = frappe.db.get_value("Account Category", doc.account_category, "root_type")
	if category_root and category_root != doc.root_type:
		frappe.throw(
			_("Account Category {0} is for {1} accounts, but this account is {2}.").format(
				frappe.bold(doc.account_category), _(category_root), _(doc.root_type)
			),
			title=_("Account Classification"),
		)
