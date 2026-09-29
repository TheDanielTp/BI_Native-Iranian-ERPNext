import frappe
from frappe import _

from erpnext.accounts.report.general_ledger.general_ledger import execute as execute_erpnext_general_ledger

from rahparvaz.tafsili.reporting import add_layer_values, get_layer_columns, get_max_layers


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("company"):
		frappe.throw(_("Company is required."))
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)
	frappe.get_doc("Company", filters.company).check_permission("read")
	if filters.get("categorize_by") == "Categorize by Voucher (Consolidated)":
		frappe.throw(_("Consolidated voucher rows cannot show individual Tafsili layers."))

	# Let ERPNext calculate opening/closing, currencies and voucher totals.
	# Include dimensions internally to obtain each GL row's allocation reference.
	filters.include_dimensions = 1
	columns, rows = execute_erpnext_general_ledger(filters)
	max_layers = get_max_layers(filters.company)
	columns = _split_account_columns(columns, max_layers)
	add_layer_values(rows, max_layers, split_code_and_title=True)
	_add_account_values(rows, filters.company)
	return columns, rows


def _split_account_columns(columns, max_layers):
	result = []
	for column in columns:
		fieldname = column.get("fieldname")
		if fieldname == "tafsili_allocation":
			continue
		if fieldname == "account":
			result.extend(
				[
					{"fieldname": "account_code", "label": _("Account Code"), "fieldtype": "Data", "width": 120},
					{"fieldname": "account_title", "label": _("Account Title"), "fieldtype": "Data", "width": 220},
				]
			)
			result.extend(get_layer_columns(max_layers, split_code_and_title=True))
		elif fieldname == "against":
			result.extend(
				[
					{
						"fieldname": "against_account_code",
						"label": _("Against Account Code"),
						"fieldtype": "Data",
						"width": 150,
					},
					{
						"fieldname": "against_account_title",
						"label": _("Against Account Title"),
						"fieldtype": "Data",
						"width": 220,
					},
				]
			)
		else:
			result.append(column)
	return result


def _add_account_values(rows, company):
	accounts = {
		account.name: account
		for account in frappe.get_all(
			"Account",
			filters={"company": company},
			fields=["name", "account_number", "account_name"],
		)
	}
	for row in rows:
		account = accounts.get(row.get("account"))
		row["account_code"] = (account.account_number or "") if account else ""
		row["account_title"] = (account.account_name or "") if account else (row.get("account") or "").strip("'")
		row["against_account_code"], row["against_account_title"] = _split_against(
			row.get("against"), accounts
		)


def _split_against(value, accounts):
	if not value:
		return "", ""
	parts = str(value).split(", ")
	codes = []
	titles = []
	index = 0
	while index < len(parts):
		match = None
		for end in range(len(parts), index, -1):
			candidate = ", ".join(parts[index:end])
			if candidate in accounts:
				match = accounts[candidate]
				index = end
				break
		if match:
			if match.account_number:
				codes.append(match.account_number)
			titles.append(match.account_name)
		else:
			titles.append(parts[index])
			index += 1
	return ", ".join(codes), ", ".join(titles)
