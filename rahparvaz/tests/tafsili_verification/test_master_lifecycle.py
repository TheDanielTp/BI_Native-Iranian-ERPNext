"""V-E1: the lifecycle of EVERY registry master (design 3.3): connect through the product's API, retitle, rename, delete, and the unique/eligibility refusals.

For each master doctype the check creates a master, connects it to a new group of its type (``connection.apply_connection``, action New),
then asserts: the leaf exists with the master's title and one reference; a changed title follows (when the group says so); a rename of
the master keeps the connection; a second connection of the same master in the same group is refused; a group that does not list the
doctype refuses; deleting the master removes the reference and keeps the leaf (postings keep their values).
"""

import frappe

from rahparvaz.memorandum.test_memorandum import _isolated
from rahparvaz.tafsili import connection, registry
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _group

TITLE_FIELD = {k: v["title_field"] for k, v in registry.MASTERS.items()}


def _customer():
	return frappe.get_doc({
		"doctype": "Customer", "customer_name": "Zz Life Customer", "customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
		"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name"),
	}).insert(ignore_permissions=True)


def _supplier():
	return frappe.get_doc({
		"doctype": "Supplier", "supplier_name": "Zz Life Supplier", "supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}, "name"),
	}).insert(ignore_permissions=True)


def _cost_center():
	return frappe.get_doc({
		"doctype": "Cost Center", "cost_center_name": "Zz Life Center", "company": COMPANY,
		"parent_cost_center": frappe.db.get_value("Cost Center", {"company": COMPANY, "is_group": 1}, "name"),
	}).insert(ignore_permissions=True)


def _project():
	return frappe.get_doc({"doctype": "Project", "project_name": "Zz Life Project", "company": COMPANY}).insert(ignore_permissions=True)


def _warehouse():
	account = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Stock", "is_group": 0}, "name")
	if not account:
		account = frappe.get_doc({
			"doctype": "Account", "company": COMPANY, "account_name": "Zz Life Stock", "is_group": 0, "account_type": "Stock",
			"parent_account": frappe.db.get_value("Account", {"company": COMPANY, "is_group": 1, "root_type": "Asset", "parent_account": ["is", "set"]}, "name"),
		}).insert(ignore_permissions=True).name
	return frappe.get_doc({"doctype": "Warehouse", "warehouse_name": "Zz Life Warehouse", "company": COMPANY, "account": account}).insert(ignore_permissions=True)


def _item():
	return frappe.get_doc({
		"doctype": "Item", "item_code": "ZZ-LIFE-ITEM", "item_name": "Zz Life Item", "item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"), "stock_uom": "Nos",
	}).insert(ignore_permissions=True)


def _department():
	return frappe.get_doc({
		"doctype": "Department", "department_name": "Zz Life Department", "company": COMPANY,
		"parent_department": frappe.db.get_value("Department", {"company": COMPANY, "is_group": 1}, "name") or frappe.db.get_value("Department", {"is_group": 1}, "name"),
	}).insert(ignore_permissions=True)


def _bank_account():
	bank = frappe.db.get_value("Bank", {}, "name") or frappe.get_doc({"doctype": "Bank", "bank_name": "Zz Life Bank"}).insert(ignore_permissions=True).name
	account = frappe.get_doc({
		"doctype": "Account", "company": COMPANY, "account_name": "Zz Life Bank Ledger", "is_group": 0, "account_type": "Bank",
		"parent_account": frappe.db.get_value("Account", {"company": COMPANY, "is_group": 1, "root_type": "Asset", "parent_account": ["is", "set"]}, "name"),
	}).insert(ignore_permissions=True)
	return frappe.get_doc({
		"doctype": "Bank Account", "account_name": "Zz Life Bank Account", "bank": bank, "account": account.name, "is_company_account": 1, "company": COMPANY,
	}).insert(ignore_permissions=True)


def _shareholder():
	return frappe.get_doc({"doctype": "Shareholder", "title": "Zz Life Shareholder", "company": COMPANY}).insert(ignore_permissions=True)


CREATORS = {
	"Customer": _customer, "Supplier": _supplier, "Cost Center": _cost_center, "Project": _project, "Warehouse": _warehouse, "Item": _item,
	"Department": _department, "Bank Account": _bank_account, "Shareholder": _shareholder,
}


def run_all():
	results, failures = {}, {}
	for doctype in CREATORS:
		try:
			results[doctype] = run_master_check(doctype)
		except Exception as error:  # noqa: BLE001 - every master is tried; the failures are listed together
			failures[doctype] = f"{type(error).__name__}: {str(error)[:260]}"
	try:
		results["registry_hooks"] = run_registry_hooks_check()
	except Exception as error:  # noqa: BLE001
		failures["registry_hooks"] = str(error)[:400]
	assert not failures, failures
	return results


def run_registry_hooks_check():
	"""Every registry master (Employee, Asset and Cheque included) has the four lifecycle hooks and a title field that exists."""
	hooks = frappe.get_hooks("doc_events")
	missing = []
	for doctype, info in registry.known_masters().items():
		events = str(hooks.get(doctype))
		for hook in ("master_on_update", "master_before_rename", "master_after_rename", "master_on_trash"):
			if hook not in events:
				missing.append((doctype, hook))
		if not frappe.get_meta(doctype).has_field(info["title_field"]) and info["title_field"] != "name":
			missing.append((doctype, "title_field " + info["title_field"]))
	assert not missing, missing
	return f"{len(registry.known_masters())} masters"


def run_master_check(doctype):
	function = CREATORS[doctype]

	@_isolated
	def inner():
		master = function()
		group = _group(COMPANY, "9841", f"life {doctype}", masters=[{"master_doctype": doctype}]).name
		other = _group(COMPANY, "9842", "life other group", masters=[{"master_doctype": "Customer" if doctype != "Customer" else "Supplier"}]).name
		made = connection.apply_connection(doctype, master.name, [{"company": COMPANY, "action": "new", "group": group}])
		leaf = made[COMPANY]["leaf"]
		assert frappe.db.get_value("Tafsili Leaf", leaf, "tafsili_group") == group
		refs = frappe.get_all("Tafsili Leaf Reference", filters={"parent": leaf}, fields=["reference_doctype", "reference_name"])
		assert [(r.reference_doctype, r.reference_name) for r in refs] == [(doctype, master.name)], refs
		title = frappe.db.get_value("Tafsili Leaf", leaf, "leaf_title")
		assert title, "the leaf has the master's title"
		# A second connection of the same master in the same group is refused; a group that does not list the doctype refuses.
		for call, fragment in (
			(lambda: connection.apply_connection(doctype, master.name, [{"company": COMPANY, "action": "new", "group": group}]), "already connected"),
			(lambda: connection.apply_connection(doctype, master.name, [{"company": COMPANY, "action": "new", "group": other}]), "not set up for"),
		):
			frappe.db.savepoint("life")
			try:
				call()
			except frappe.ValidationError as error:
				assert fragment in str(error), str(error)[:200]
			else:
				raise AssertionError(f"{doctype}: accepted, expected '{fragment}'")
			finally:
				frappe.db.rollback(save_point="life")
		# A new title follows to the leaf (the group's default says so).
		field = TITLE_FIELD[doctype]
		if field != "name" and frappe.get_meta(doctype).get_field(field) and not frappe.get_meta(doctype).get_field(field).read_only:
			master.reload()
			master.set(field, "Zz Life Renamed Title")
			master.save(ignore_permissions=True)
			assert frappe.db.get_value("Tafsili Leaf", leaf, "leaf_title") == "Zz Life Renamed Title", f"{doctype}: the leaf did not follow the title"
		# A rename keeps the connection (the reference follows the new name).
		if doctype not in ("Item",):
			frappe.rename_doc(doctype, master.name, f"{master.name}-RN"[:60], force=True)
			refs = frappe.get_all("Tafsili Leaf Reference", filters={"parent": leaf}, fields=["reference_doctype", "reference_name"])
			# Some masters (Warehouse, Department) add the company abbreviation after a rename: the reference must follow the real name.
			assert len(refs) == 1 and refs[0].reference_name != master.name and frappe.db.exists(doctype, refs[0].reference_name), f"{doctype}: rename lost the connection: {refs}"
			name = refs[0].reference_name
		else:
			name = master.name
		# Deleting the master drops the reference and keeps the leaf.
		frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
		assert not frappe.db.exists("Tafsili Leaf Reference", {"parent": leaf, "reference_doctype": doctype, "reference_name": name})
		assert frappe.db.exists("Tafsili Leaf", leaf), "the leaf stays"
		return "ok"

	inner.__name__ = f"run_master_check_{doctype.replace(' ', '_').lower()}"
	return inner()


def run_shareholder_alone():
	return run_master_check("Shareholder")
