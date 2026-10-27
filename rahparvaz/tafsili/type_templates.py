"""The shipped Tafsili types: vocabulary the company can edit, never a rule.

A type is a template. Making a group copies the type's master list into the group; editing a type
afterwards changes nothing that exists. The shipped types only save typing the common cases.
"""

import frappe

# (type_key, English name, Persian name, description, master doctypes)
SHIPPED = (
	("general", "General", "عمومی", "Tafsili accounts that are not connected to any master.", ()),
	(
		"person",
		"Person",
		"اشخاص",
		"Customers, suppliers, employees and shareholders in one group.",
		("Customer", "Supplier", "Employee", "Shareholder"),
	),
	("employee", "Employee", "پرسنل", "Employees.", ("Employee",)),
	("cost_center", "Cost Center", "مرکز هزینه", "Cost centers.", ("Cost Center",)),
	("project", "Project", "پروژه", "Projects.", ("Project",)),
	("bank_account", "Bank Account", "حساب بانکی", "The company's bank accounts.", ("Bank Account",)),
	("item", "Item", "کالا", "Items.", ("Item",)),
	("warehouse", "Warehouse", "انبار", "Warehouses.", ("Warehouse",)),
	("asset", "Asset", "دارایی", "Assets.", ("Asset",)),
	("department", "Department", "دپارتمان", "Departments.", ("Department",)),
	("cheque", "Cheque", "چک", "Received and issued cheques.", ("Cheque",)),
)
GENERAL = "general"


def _persian():
	language = frappe.db.get_single_value("System Settings", "language") or "en"
	return str(language).lower().startswith("fa")


def ensure_shipped_types():
	"""Create the shipped types that are missing. Idempotent; never changes a type that exists.

	A shipped type is found by its key, so renaming it (or changing the site language later) does not
	create a second one.
	"""
	persian = _persian()
	made = []
	for key, english, farsi, description, masters in SHIPPED:
		if frappe.db.exists("Tafsili Type", {"type_key": key}):
			continue
		name = farsi if persian else english
		if frappe.db.exists("Tafsili Type", name):
			name = english if persian else farsi
		doc = frappe.get_doc(
			{
				"doctype": "Tafsili Type",
				"type_name": name,
				"type_key": key,
				"is_system": 1,
				"description": description,
				"masters": [
					{"master_doctype": doctype} for doctype in masters if frappe.db.exists("DocType", doctype)
				],
			}
		)
		doc.flags.ignore_permissions = True
		doc.insert()
		made.append(doc.name)
	return made


def general_type():
	"""The name of the General type (created when missing)."""
	name = frappe.db.get_value("Tafsili Type", {"type_key": GENERAL}, "name")
	if not name:
		ensure_shipped_types()
		name = frappe.db.get_value("Tafsili Type", {"type_key": GENERAL}, "name")
	return name
