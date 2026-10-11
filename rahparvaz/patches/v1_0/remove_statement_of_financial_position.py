import frappe


def execute():
	if frappe.db.exists("Report", "Statement of Financial Position"):
		frappe.delete_doc(
			"Report",
			"Statement of Financial Position",
			force=True,
			ignore_permissions=True,
		)
