"""Point-in-time statement, with account rows restricted to exactly one depth."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from erpnext.accounts.report.financial_statements import get_data, get_period_list
from erpnext.accounts.utils import get_fiscal_year


ROOTS = (("Asset", "Debit"), ("Liability", "Credit"), ("Equity", "Credit"))


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("company") or not filters.get("as_of_date"):
		frappe.throw(_("Company and Statement Date are required."))
	frappe.get_doc("Company", filters.company).check_permission("read")
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)
	level = cint(filters.get("account_level") or 3)
	if not 1 <= level <= 20:
		frappe.throw(_("Account Level must be between 1 and 20."))
	current_date = getdate(filters.as_of_date)
	current_fy = get_fiscal_year(current_date, company=filters.company)
	comparison_date = getdate(filters.comparison_date) if filters.get("comparison_date") else add_days(current_fy[1], -1)
	if comparison_date >= current_date:
		frappe.throw(_("Comparison Date must be earlier than Statement Date."))

	_check_memorandum_is_separate(filters.company)
	excluded_accounts = _former_memorandum_accounts(filters.company)
	currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	by_date = {
		"current": _balances(filters, current_date, excluded_accounts),
		"comparison": _balances(filters, comparison_date, excluded_accounts),
	}
	columns = [
		{"fieldname": "section", "label": _("Section"), "fieldtype": "Data", "width": 160},
		{"fieldname": "account_code", "label": _("Account Code"), "fieldtype": "Data", "width": 125},
		{"fieldname": "account_title", "label": _("Account Title"), "fieldtype": "Data", "width": 360},
		{"fieldname": "current", "label": str(current_date), "fieldtype": "Currency", "options": "currency", "width": 175},
		{"fieldname": "comparison", "label": str(comparison_date), "fieldtype": "Currency", "options": "currency", "width": 175},
		{"fieldname": "currency", "label": _("Currency"), "fieldtype": "Link", "options": "Currency", "hidden": 1},
	]
	rows = []
	root_labels = _root_labels(filters.company, excluded_accounts)
	for root_type, _balance in ROOTS:
		current = by_date["current"][root_type]
		comparison = by_date["comparison"][root_type]
		current_accounts = current["accounts"]
		comparison_accounts = comparison["accounts"]
		all_accounts = {**comparison_accounts, **current_accounts}
		section = root_labels[root_type]
		for account, meta in all_accounts.items():
			if cint(meta.indent) != level - 1:
				continue
			current_value = flt(current_accounts[account].amount) if account in current_accounts else 0
			comparison_value = flt(comparison_accounts[account].amount) if account in comparison_accounts else 0
			if not filters.get("show_zero_values") and not (current_value or comparison_value):
				continue
			rows.append({
				"section": section,
				"account_code": meta.code,
				"account_title": meta.title,
				"current": current_value,
				"comparison": comparison_value,
				"currency": currency,
			})
		rows.append({
			"section": section,
			"account_title": _total_label(root_type, section),
			"current": current["total"],
			"comparison": comparison["total"],
			"currency": currency,
			"is_total_row": 1,
		})
	for key in ("current", "comparison"):
		parts = by_date[key]
		residual = flt(parts["Asset"]["total"] - parts["Liability"]["total"] - parts["Equity"]["total"], 2)
		profit = _period_profit(filters, current_date if key == "current" else comparison_date)
		parts["period_result"] = profit if abs(residual - profit) <= 0.01 else 0
		parts["difference"] = flt(residual - parts["period_result"], 2)
	if by_date["current"]["period_result"] or by_date["comparison"]["period_result"]:
		rows.append({
			"section": root_labels["Equity"],
			"account_title": _("Current period profit (loss)"),
			"current": by_date["current"]["period_result"],
			"comparison": by_date["comparison"]["period_result"],
			"currency": currency,
			"is_total_row": 1,
		})
	if by_date["current"]["difference"] or by_date["comparison"]["difference"]:
		rows.append({
			"section": root_labels["Equity"],
			"account_title": _("Unreconciled balance difference"),
			"current": by_date["current"]["difference"],
			"comparison": by_date["comparison"]["difference"],
			"currency": currency,
			"is_total_row": 1,
		})
	rows.append({
		"account_title": _("Total liabilities and equity"),
		"current": flt(by_date["current"]["Liability"]["total"] + by_date["current"]["Equity"]["total"] + by_date["current"]["period_result"] + by_date["current"]["difference"], 2),
		"comparison": flt(by_date["comparison"]["Liability"]["total"] + by_date["comparison"]["Equity"]["total"] + by_date["comparison"]["period_result"] + by_date["comparison"]["difference"], 2),
		"currency": currency,
		"is_total_row": 1,
	})
	message = _("Only accounts at the selected level are shown. Section totals include every descendant.")
	if by_date["current"]["difference"] or by_date["comparison"]["difference"]:
		message += " " + _("An unreconciled balance difference exists; this report must not be used as a statutory statement until resolved.")
	return columns, rows, message


def _balances(filters, date, excluded_accounts):
	period = get_period_list(None, None, date, date, "Date Range", "Yearly", accumulated_values=True, company=filters.company)
	result = {}
	for root_type, sign in ROOTS:
		options = frappe._dict({
			"company": filters.company,
			"period_start_date": period[0].year_start_date,
			"accumulated_values": 1,
			"show_zero_values": 1,
			"finance_book": filters.get("finance_book"),
			"include_default_book_entries": filters.get("include_default_book_entries"),
		})
		data = get_data(filters.company, root_type, sign, period, filters=options, accumulated_values=1, only_current_fiscal_year=False) or []
		key = period[0].key
		accounts = {}
		for row in data:
			if not row.get("account") or row.get("indent") is None or row.account in excluded_accounts:
				continue
			accounts[row.account] = frappe._dict({
				"indent": row.indent,
				"code": row.acc_number,
				"title": row.acc_name,
				"amount": flt(row.get(key)),
			})
		result[root_type] = {
			"accounts": accounts,
			"total": flt(data[-2].get(key)) if len(data) >= 2 and not data[-1] else 0,
		}
	return result


def _root_labels(company, excluded_accounts):
	roots = {row.root_type: row.account_name for row in frappe.get_all(
		"Account",
		filters={"company": company, "parent_account": ["is", "not set"], "root_type": ["in", ["Asset", "Liability", "Equity"]]},
		fields=["name", "root_type", "account_name"],
	) if row.name not in excluded_accounts}
	return {
		"Asset": roots.get("Asset") or _("Assets"),
		"Liability": roots.get("Liability") or _("Liabilities"),
		"Equity": roots.get("Equity") or _("Equity"),
	}


def _period_profit(filters, date):
	start = get_fiscal_year(date, company=filters.company)[1]
	period = get_period_list(None, None, start, date, "Date Range", "Yearly", accumulated_values=True, company=filters.company)
	result = {}
	for root_type, sign in (("Income", "Credit"), ("Expense", "Debit")):
		options = frappe._dict({
			"company": filters.company,
			"period_start_date": start,
			"accumulated_values": 1,
			"show_zero_values": 1,
			"finance_book": filters.get("finance_book"),
			"include_default_book_entries": filters.get("include_default_book_entries"),
		})
		data = get_data(
			filters.company, root_type, sign, period, filters=options,
			accumulated_values=1, only_current_fiscal_year=True, ignore_closing_entries=True,
		) or []
		result[root_type] = flt(data[-2].get(period[-1].key)) if len(data) >= 2 and not data[-1] else 0
	return flt(result["Income"] - result["Expense"], 2)


def _total_label(root_type, section):
	if root_type == "Asset":
		return _("Total assets")
	if root_type == "Liability":
		return _("Total liabilities")
	return _("Total shareholders' equity") if "سهام" in section else _("Total equity")


def _check_memorandum_is_separate(company):
	if not frappe.db.exists("DocType", "Memorandum Account"):
		return
	posted = frappe.db.sql("""select count(*) from `tabGL Entry` gl
		inner join `tabMemorandum Account` memo on memo.source_account = gl.account
		where memo.company = %s and gl.company = %s and gl.is_cancelled = 0""", (company, company))[0][0]
	if posted:
		frappe.throw(_("Active memorandum entries remain in the financial general ledger; reconcile them before generating this statement."))


def _former_memorandum_accounts(company):
	"""Hide historical ERP Account shells retained only for canceled voucher audit."""
	if not frappe.db.exists("DocType", "Memorandum Account"):
		return set()
	excluded = set(frappe.get_all("Memorandum Account", filters={"company": company, "source_account": ["is", "set"]}, pluck="source_account"))
	if not excluded:
		return excluded
	accounts = frappe.get_all("Account", filters={"company": company}, fields=["name", "parent_account"])
	children = {}
	for account in accounts:
		children.setdefault(account.parent_account, []).append(account.name)
	changed = True
	while changed:
		changed = False
		for account in accounts:
			if account.name not in excluded and children.get(account.name) and all(child in excluded for child in children[account.name]):
				excluded.add(account.name)
				changed = True
	return excluded
