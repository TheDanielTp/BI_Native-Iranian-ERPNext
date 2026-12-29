"""Masters a Tafsili group can be connected to, and what the app knows about each.

``MASTERS`` is the registry of design 2.4. A doctype that is not in it can still be connected: its
title is the doctype's title field, and it has no company field. Other apps extend the registry with
the ``tafsili_masters`` hook (a dotted path to a function returning ``{doctype: {...}}``).

An entry has:

* ``company_field``: the field that holds the company, or None for a global master (Customer);
* ``title_field``: the field the leaf title follows;
* ``eligible``: filters a record must meet to be connectable (a group cost center is not, because
  nothing can be posted to it);
* ``prefill`` (optional): {field: function of the company} for a master made from a Tafsili account.
"""

import frappe


def top_cost_center(company):
	"""The company's root cost center, the parent of a new one until somebody moves it."""
	return frappe.db.get_value(
		"Cost Center", {"company": company, "is_group": 1, "parent_cost_center": ("is", "not set")}
	)


MASTERS = {
	"Customer": {"company_field": None, "title_field": "customer_name", "eligible": {}},
	"Supplier": {"company_field": None, "title_field": "supplier_name", "eligible": {}},
	"Shareholder": {"company_field": "company", "title_field": "title", "eligible": {}},
	"Employee": {"company_field": "company", "title_field": "employee_name", "eligible": {}},
	"Cost Center": {
		"company_field": "company",
		"title_field": "cost_center_name",
		"eligible": {"is_group": 0},
		"prefill": {"parent_cost_center": top_cost_center},
	},
	"Project": {"company_field": "company", "title_field": "project_name", "eligible": {}},
	"Bank Account": {
		"company_field": "company",
		"title_field": "account_name",
		"eligible": {"is_company_account": 1},
	},
	"Item": {"company_field": None, "title_field": "item_name", "eligible": {"has_variants": 0}},
	"Warehouse": {"company_field": "company", "title_field": "warehouse_name", "eligible": {"is_group": 0}},
	"Asset": {"company_field": "company", "title_field": "asset_name", "eligible": {}},
	"Department": {"company_field": "company", "title_field": "department_name", "eligible": {"is_group": 0}},
	"Cheque": {"company_field": "company", "title_field": "title", "eligible": {}},
}


def known_masters():
	"""The registry with the entries other apps add."""
	masters = dict(MASTERS)
	for path in frappe.get_hooks("tafsili_masters") or []:
		masters.update(frappe.get_attr(path)() or {})
	return masters


def master_info(doctype):
	"""What is known about a master doctype: the registry entry, else its title field and no company field."""
	return known_masters().get(doctype) or {
		"company_field": None,
		"title_field": frappe.get_meta(doctype).title_field or "name",
		"eligible": {},
	}
