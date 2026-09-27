import frappe


VERESK_COMPANY = "شرکت اندیشه راه ورسک"

TRANSACTION_DOCTYPES = (
	"Payment Entry",
	"Sales Invoice",
	"Purchase Invoice",
	"Journal Entry",
	"Stock Entry",
	"Delivery Note",
	"Purchase Receipt",
	"Sales Order",
	"Purchase Order",
	"Asset",
	"Payroll Entry",
	"Expense Claim",
	"Salary Slip",
)

COMPANY_MASTER_DOCTYPES = (
	"Bank Account",
	"Warehouse",
	"Cost Center",
	"Department",
)

LEGACY_KEY_FIELDS = {
	"Customer": "veresk_key",
	"Supplier": "veresk_key",
	"Bank Account": "veresk_key",
	"Cost Center": "veresk_key",
	"Journal Entry": "veresk_key",
}

LEGACY_CUSTOM_FIELDS = {
	("Customer", "veresk_key"),
	("Supplier", "veresk_key"),
	("Bank Account", "veresk_key"),
	("Cost Center", "veresk_key"),
	("Journal Entry", "veresk_key"),
	("Journal Entry Account", "veresk_det_key"),
	("Journal Entry Account", "veresk_det2_key"),
}


def preview(company=VERESK_COMPANY):
	"""Return the exact records eligible for legacy cleanup without changing data."""
	result = {"company": company, "company_exists": bool(frappe.db.exists("Company", company))}
	for doctype in TRANSACTION_DOCTYPES + COMPANY_MASTER_DOCTYPES:
		if _has_company_field(doctype):
			result[doctype] = frappe.db.count(doctype, {"company": company})
	for doctype in ("GL Entry", "Stock Ledger Entry"):
		if _has_company_field(doctype):
			result[doctype] = frappe.db.count(doctype, {"company": company})
	for doctype in ("Tafsili Allocation", "Tafsili Leaf", "Tafsili Group"):
		if frappe.db.exists("DocType", doctype):
			result[doctype] = frappe.db.count(doctype, {"company": company})
	for doctype, fieldname in LEGACY_KEY_FIELDS.items():
		if frappe.db.exists("DocType", doctype) and frappe.db.has_column(doctype, fieldname):
			result[f"{doctype}.{fieldname}"] = frappe.db.count(doctype, {fieldname: ("is", "set")})
	return result


def delete(company=VERESK_COMPANY):
	"""Delete only the previous Veresk import and verify that no scoped records remain."""
	if company != VERESK_COMPANY:
		frappe.throw("Legacy cleanup is restricted to the known Veresk company.")
	before = preview(company)
	if not before["company_exists"]:
		return {"before": before, "after": before, "deleted": False}

	frappe.flags.ignore_account_permission = True
	try:
		for doctype in TRANSACTION_DOCTYPES:
			_delete_company_documents(doctype, company, cancel=True)

		_delete_ledger_stragglers(company)
		_delete_company_documents("Tafsili Allocation", company)
		_delete_company_documents("Tafsili Leaf", company)
		_delete_company_documents("Tafsili Group", company)

		for doctype in COMPANY_MASTER_DOCTYPES:
			_delete_company_documents(doctype, company, tree_order=doctype in ("Warehouse", "Cost Center"))

		_delete_legacy_key_documents()
		_unlink_fiscal_years(company)
		_delete_accounts(company)
		_reset_company_defaults(company)
		frappe.delete_doc(
			"Company", company, force=True, ignore_permissions=True, ignore_on_trash=True
		)
		_delete_legacy_custom_fields()
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		raise
	finally:
		frappe.flags.ignore_account_permission = False

	frappe.clear_cache()
	after = preview(company)
	remaining = {
		key: value
		for key, value in after.items()
		if key not in ("company", "company_exists") and isinstance(value, int) and value
	}
	if after["company_exists"] or remaining:
		frappe.throw(f"Veresk cleanup verification failed: {remaining}")
	return {"before": before, "after": after, "deleted": True}


def _has_company_field(doctype):
	return frappe.db.exists("DocType", doctype) and frappe.db.has_column(doctype, "company")


def _delete_company_documents(doctype, company, cancel=False, tree_order=False):
	if not _has_company_field(doctype):
		return
	order_by = "lft desc" if tree_order and frappe.db.has_column(doctype, "lft") else "creation desc"
	names = frappe.get_all(
		doctype,
		filters={"company": company},
		pluck="name",
		order_by=order_by,
		limit_page_length=0,
	)
	for name in names:
		doc = frappe.get_doc(doctype, name)
		if cancel and doc.docstatus == 1:
			doc.flags.ignore_permissions = True
			doc.flags.ignore_links = True
			doc.cancel()
		frappe.delete_doc(
			doctype,
			name,
			force=True,
			ignore_permissions=True,
			ignore_on_trash=True,
		)


def _delete_ledger_stragglers(company):
	frappe.db.delete("GL Entry", {"company": company})
	frappe.db.delete("Stock Ledger Entry", {"company": company})
	if frappe.db.exists("DocType", "Payment Ledger Entry"):
		frappe.db.sql(
			"""
			delete ple from `tabPayment Ledger Entry` ple
			inner join `tabAccount` account on account.name = ple.account
			where account.company = %s
			""",
			company,
		)


def _delete_accounts(company):
	if not _has_company_field("Account"):
		return
	for name in frappe.get_all(
		"Account",
		filters={"company": company},
		pluck="name",
		order_by="lft desc",
		limit_page_length=0,
	):
		frappe.delete_doc(
			"Account", name, force=True, ignore_permissions=True, ignore_on_trash=True
		)


def _delete_legacy_key_documents():
	for doctype, fieldname in LEGACY_KEY_FIELDS.items():
		if not frappe.db.exists("DocType", doctype) or not frappe.db.has_column(doctype, fieldname):
			continue
		for name in frappe.get_all(
			doctype,
			filters={fieldname: ("is", "set")},
			pluck="name",
			limit_page_length=0,
		):
			if frappe.db.exists(doctype, name):
				frappe.delete_doc(
					doctype, name, force=True, ignore_permissions=True, ignore_on_trash=True
				)


def _unlink_fiscal_years(company):
	for name in frappe.get_all("Fiscal Year", pluck="name", limit_page_length=0):
		doc = frappe.get_doc("Fiscal Year", name)
		rows = list(doc.get("companies") or [])
		remaining = [row for row in rows if row.company != company]
		if len(remaining) != len(rows):
			doc.set("companies", remaining)
			doc.save(ignore_permissions=True)


def _reset_company_defaults(company):
	if frappe.db.get_single_value("Global Defaults", "default_company") == company:
		frappe.db.set_single_value("Global Defaults", "default_company", "")


def _delete_legacy_custom_fields():
	for doctype, fieldname in LEGACY_CUSTOM_FIELDS:
		name = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": fieldname}, "name")
		if name:
			frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
