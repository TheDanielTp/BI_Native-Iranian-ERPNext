"""Checks that Moein accounts take their Kol's classification (inheritance.py).

Run with ``bench --site <site> execute rahparvaz.financial_reporting.test_inheritance.run_all``.
Accounts and profiles are made inside savepoints that are rolled back.
"""

import frappe
from frappe.utils import cint

from rahparvaz.financial_reporting.classification import (
	EMPLOYEE_BENEFITS,
	NATURE_FIELD,
	OTHER_EXPENSES,
)
from rahparvaz.financial_reporting.inheritance import (
	CLASSIFICATION_FIELDS,
	OWN_FIELD,
	_values,
	mark_own_classifications,
)
from rahparvaz.rah_parvaz.report.account_classification_review import account_classification_review as review

ADMIN = "هزینه‌های اداری و عمومی"
SELLING = "هزینه‌های فروش و توزیع"
FINANCE = "هزینه‌های مالی"


def classification_source(account):
	"""The account its classification comes from: itself, or the nearest parent that set it (the checks' oracle)."""
	name = account
	while name:
		row = frappe.db.get_value(
			"Account", name, ["parent_account", OWN_FIELD, *CLASSIFICATION_FIELDS], as_dict=True
		)
		if not row:
			return None
		if cint(row.get(OWN_FIELD)) or not row.parent_account:
			return name if any(_values(row).values()) else None
		name = row.parent_account
	return None


def _target():
	"""A company with a plain (not memorandum) Expense group account."""
	for company in frappe.get_all("Company", pluck="name"):
		root = frappe.db.get_value(
			"Account", {"company": company, "root_type": "Expense", "is_group": 1, "is_memorandum": 0}, "name"
		)
		if root:
			return company, root
	raise AssertionError("A company with an Expense group account is required")


def _account(company, parent, name, is_group=0, **values):
	return frappe.get_doc(
		{
			"doctype": "Account",
			"company": company,
			"parent_account": parent,
			"account_name": f"Inheritance check {name}",
			"is_group": is_group,
			**values,
		}
	).insert(ignore_permissions=True)


def _classification(name):
	return frappe.db.get_value("Account", name, ["account_category", NATURE_FIELD, OWN_FIELD])


def check_moein_follows_kol():
	company, root = _target()
	frappe.db.savepoint("inheritance")
	try:
		kol = _account(
			company, root, "Kol", is_group=1, account_category=ADMIN, **{NATURE_FIELD: OTHER_EXPENSES}
		)
		assert _classification(kol.name) == (ADMIN, OTHER_EXPENSES, 1), _classification(kol.name)
		# A new Moein takes its Kol's classification.
		first = _account(company, kol.name, "Moein 1")
		second = _account(company, kol.name, "Moein 2")
		assert _classification(first.name) == (ADMIN, OTHER_EXPENSES, 0), _classification(first.name)
		assert classification_source(first.name) == kol.name

		# A Moein given only its own nature keeps its Kol's category.
		nature_only = _account(company, kol.name, "Nature only", **{NATURE_FIELD: EMPLOYEE_BENEFITS})
		assert _classification(nature_only.name) == (ADMIN, EMPLOYEE_BENEFITS, 1), _classification(
			nature_only.name
		)

		# A Moein changed by hand keeps its own classification.
		second.account_category = SELLING
		second.save()
		assert _classification(second.name) == (SELLING, OTHER_EXPENSES, 1), _classification(second.name)
		assert classification_source(second.name) == second.name

		# Changing the Kol moves the Moein that follow it, not the one with its own.
		kol.reload()
		kol.account_category = FINANCE
		kol.set(NATURE_FIELD, EMPLOYEE_BENEFITS)
		kol.save()
		assert _classification(first.name) == (FINANCE, EMPLOYEE_BENEFITS, 0), _classification(first.name)
		assert _classification(second.name) == (SELLING, OTHER_EXPENSES, 1), _classification(second.name)

		# Unticking the own classification takes the Kol's again.
		second.reload()
		second.set(OWN_FIELD, 0)
		second.save()
		assert _classification(second.name) == (FINANCE, EMPLOYEE_BENEFITS, 0), _classification(second.name)

		# A deeper group follows too, with the accounts under it.
		sub = _account(company, kol.name, "Sub-Kol", is_group=1)
		deep = _account(company, sub.name, "Deep Moein")
		assert _classification(deep.name) == (FINANCE, EMPLOYEE_BENEFITS, 0)
		kol.reload()
		kol.account_category = ADMIN
		kol.save()
		assert _classification(sub.name)[0] == ADMIN and _classification(deep.name)[0] == ADMIN
		assert classification_source(deep.name) == kol.name

		# A Moein moved to another Kol takes the new Kol's classification.
		other = _account(
			company, root, "Other Kol", is_group=1, account_category=SELLING, **{NATURE_FIELD: OTHER_EXPENSES}
		)
		first.reload()
		first.parent_account = other.name
		first.save()
		assert _classification(first.name) == (SELLING, OTHER_EXPENSES, 0), _classification(first.name)

		# With a reporting profile a new Moein needs a classification, which its Kol gives it.
		if not frappe.db.exists("Financial Reporting Profile", company):
			frappe.get_doc({"doctype": "Financial Reporting Profile", "company": company}).insert(
				ignore_permissions=True
			)
		_account(company, kol.name, "Moein under a profile")
		bare = _account(company, root, "Bare Kol", is_group=1)
		try:
			_account(company, bare.name, "Moein without a Kol classification")
		except frappe.ValidationError:
			frappe.clear_messages()
		else:
			raise AssertionError("an unclassified Moein was accepted under a profile")
	finally:
		frappe.db.rollback(save_point="inheritance")
		frappe.clear_cache()
	return {"company": company}


def check_existing_classifications_kept():
	"""Classifications set before inheritance existed stay on their accounts."""
	company, root = _target()
	frappe.db.savepoint("inheritance_marking")
	try:
		kol = _account(company, root, "Marked Kol", is_group=1, account_category=ADMIN)
		same = _account(company, kol.name, "Same as Kol")
		different = _account(company, kol.name, "Different from Kol")
		# As before the field existed: values written directly, no own flag.
		frappe.db.set_value("Account", different.name, {"account_category": SELLING, OWN_FIELD: 0})
		for name in (kol.name, same.name):
			frappe.db.set_value("Account", name, OWN_FIELD, 0)
		mark_own_classifications()
		assert _classification(same.name)[2] == 0
		assert _classification(different.name) == (SELLING, None, 1), _classification(different.name)
		assert _classification(kol.name)[2] == 1
	finally:
		frappe.db.rollback(save_point="inheritance_marking")
		frappe.clear_cache()
	return {"checked": True}


def check_review_by_kol():
	"""The review lists Kol accounts, and gives selected Moein accounts their Kol's again."""
	company, root = _target()
	frappe.db.savepoint("inheritance_review")
	try:
		kol = _account(
			company, root, "Review Kol", is_group=1, account_category=ADMIN, **{NATURE_FIELD: OTHER_EXPENSES}
		)
		follower = _account(company, kol.name, "Review follower")
		own = _account(company, kol.name, "Review own", account_category=SELLING)
		row = next(row for row in review.kol_rows(company) if row["account"] == kol.name)
		assert (row["moein_accounts"], row["own_moein_accounts"], row["status"]) == (
			2,
			1,
			review.CLASSIFIED,
		), row
		moeins = {row["account"]: row for row in review.review_rows(company)}
		assert (
			moeins[follower.name]["classified_on"] == kol.name
			and not moeins[follower.name]["own_classification"]
		)
		assert moeins[own.name]["classified_on"] == own.name and moeins[own.name]["own_classification"]
		columns = [
			column["fieldname"] for column in review.execute({"company": company, "level": review.KOL})[0]
		]
		assert "moein_accounts" in columns and "classified_on" not in columns, columns
		review.inherit_classification([own.name])
		assert _classification(own.name) == (ADMIN, OTHER_EXPENSES, 0), _classification(own.name)
		# Assigning to a Kol classifies the Moein accounts that follow it.
		review.assign_classification([kol.name], account_category=SELLING)
		assert _classification(follower.name)[0] == SELLING
	finally:
		frappe.db.rollback(save_point="inheritance_review")
		frappe.clear_cache()
	return {"company": company}


def check_child_company_classification():
	"""A child company's accounts can be classified, though ERPNext keeps their chart in step
	with the parent company's: only a change of classification alone skips that check."""
	child = frappe.db.get_value(
		"Company",
		{"parent_company": ("is", "set"), "allow_account_creation_against_child_company": 0},
		"name",
	)
	if not child:
		return {"skipped": "no child company"}
	parent_company = frappe.get_cached_value("Company", child, "parent_company")
	parent_names = set(frappe.get_all("Account", filters={"company": parent_company}, pluck="account_name"))
	account = next(
		(
			name
			for name, title in frappe.get_all(
				"Account",
				filters={"company": child, "is_group": 0, "root_type": "Expense", "is_memorandum": 0},
				fields=["name", "account_name"],
				as_list=True,
			)
			if title not in parent_names
		),
		None,
	)
	if not account:
		return {"skipped": "every account mirrors the parent company"}
	frappe.db.savepoint("inheritance_child")
	try:
		doc = frappe.get_doc("Account", account)
		doc.account_category = ADMIN
		doc.set(NATURE_FIELD, OTHER_EXPENSES)
		doc.save()
		assert _classification(account)[:2] == (ADMIN, OTHER_EXPENSES)
		doc.reload()
		doc.account_name = doc.account_name + " renamed"
		try:
			doc.save()
		except frappe.ValidationError:
			frappe.clear_messages()
		else:
			raise AssertionError("a structural change of a child company's account skipped the chart check")
	finally:
		frappe.db.rollback(save_point="inheritance_child")
		frappe.clear_cache()
	return {"company": child, "account": account}


def run_all():
	return {
		"child_company": check_child_company_classification(),
		"moein_follows_kol": check_moein_follows_kol(),
		"existing_kept": check_existing_classifications_kept(),
		"review_by_kol": check_review_by_kol(),
	}
