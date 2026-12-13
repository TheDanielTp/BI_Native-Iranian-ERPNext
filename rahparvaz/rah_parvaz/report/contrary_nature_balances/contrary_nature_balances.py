"""Contrary Nature Balances (گزارش خلاف ماهیت): balances on the wrong side of their account's nature.

Every ledger account with a nature (``accounting/nature.py``) is examined: at the account level, or per Tafsili account of
the group set on it (a customer with a credit balance under a debit receivable). Two bases:

* ``End of Period``: the balance at the end date;
* ``Any Day``: every account (or Tafsili account) whose running balance was on the wrong side on any day of the period, with
  the first such day, the largest contrary amount and the number of days.

A balance-sheet account counts every row up to the date; an income or expense account only the rows of the fiscal year of the
end date. Accounts whose nature is not set can be judged by their root type instead (assets and expenses debit, the others
credit). User permissions on GL Entry apply (H-10).
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate

from rahparvaz.accounting import nature
from rahparvaz.utils.permissions import and_match_condition

END_OF_PERIOD, ANY_DAY = "End of Period", "Any Day"
AS_SET, ACCOUNT_ONLY = "As Set on the Account", "Account Only"
DEBIT_ROOTS = ("Asset", "Expense")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.company or not filters.to_date:
		frappe.throw(_("Choose the company and the end date."))
	to_date = getdate(filters.to_date)
	year_start = _year_start(filters.company, to_date)
	from_date = getdate(filters.from_date) if filters.from_date else year_start
	if from_date > to_date:
		frappe.throw(_("From Date cannot be after To Date."))
	accounts = _accounts(filters)
	precision = nature._precision(filters.company)
	rows = []
	for (column, scope), group in _batches(accounts, filters, year_start).items():
		if filters.basis == ANY_DAY:
			rows.extend(_any_day(group, column, scope, from_date, to_date, precision))
		else:
			rows.extend(_end_of_period(group, column, scope, to_date, precision))
	rows.sort(key=lambda row: (row["account"], row.get("tafsili") or ""))
	return _columns(filters), rows


def _year_start(company, day):
	from erpnext.accounts.utils import get_fiscal_year

	found = get_fiscal_year(day, company=company, raise_on_missing=False)
	return getdate(found[1]) if found else getdate(f"{day.year}-01-01")


def _accounts(filters):
	"""{account: dict(nature, control, layer, report_type, group)} of the company's ledger accounts to examine."""
	conditions = {"company": filters.company, "is_group": 0}
	if frappe.get_meta("Account").has_field("is_memorandum"):
		conditions["is_memorandum"] = 0
	if filters.account:
		lft, rgt = frappe.db.get_value("Account", filters.account, ["lft", "rgt"])
		conditions["lft"] = (">=", lft)
		conditions["rgt"] = ("<=", rgt)
	fields = ["name", "root_type", "report_type"]
	has_nature = frappe.get_meta("Account").has_field(nature.NATURE_FIELD)
	if has_nature:
		fields += [nature.NATURE_FIELD, nature.CONTROL_FIELD, nature.GROUP_FIELD]
	found = {}
	for row in frappe.get_all("Account", filters=conditions, fields=fields):
		value = row.get(nature.NATURE_FIELD) if has_nature else None
		if not value and cint(filters.include_root_type):
			value = nature.DEBIT if row.root_type in DEBIT_ROOTS else nature.CREDIT
		if not value:
			continue
		group = row.get(nature.GROUP_FIELD) if filters.level != ACCOUNT_ONLY else None
		found[row.name] = frappe._dict(
			nature=value,
			control=row.get(nature.CONTROL_FIELD) or "",
			group=group,
			layer=nature.group_layer(row.name, group) if group else None,
			report_type=row.report_type,
		)
	return found


def _batches(accounts, filters, year_start):
	"""Accounts grouped by the Tafsili column they are read per (or None) and the first date counted (or None)."""
	batches = defaultdict(dict)
	for name, info in accounts.items():
		column = f"tafsili_{info.layer}" if info.layer else None
		scope = year_start if info.report_type == "Profit and Loss" else None
		batches[(column, scope)][name] = info
	return batches


def _leaf_select(column):
	return f"ifnull(gl.`{column}`, '')" if column else "''"


def _end_of_period(accounts, column, scope, to_date, precision):
	leaf = _leaf_select(column)
	conditions = ["gl.account in %(accounts)s", "gl.is_cancelled = 0", "gl.posting_date <= %(to_date)s"]
	values = {"accounts": tuple(accounts), "to_date": to_date}
	if scope:
		conditions.append("gl.posting_date >= %(scope)s")
		values["scope"] = scope
	result = frappe.db.sql(
		f"""select gl.account, {leaf} as leaf, sum(gl.debit) - sum(gl.credit) as balance
		from `tabGL Entry` gl
		where {" and ".join(conditions)}{and_match_condition("GL Entry", "gl")}
		group by gl.account, {leaf}""",  # nosec B608 - columns from the account's layer, values bound
		values,
		as_dict=True,
	)
	rows = []
	for row in result:
		info = accounts[row.account]
		if nature.is_contrary(info.nature, row.balance, precision):
			rows.append(_row(row.account, row.leaf, info, row.balance, precision))
	return rows


def _any_day(accounts, column, scope, from_date, to_date, precision):
	leaf = _leaf_select(column)
	base = ["gl.account in %(accounts)s", "gl.is_cancelled = 0"]
	values = {"accounts": tuple(accounts), "from_date": from_date, "to_date": to_date}
	if scope:
		base.append("gl.posting_date >= %(scope)s")
		values["scope"] = scope
	match = and_match_condition("GL Entry", "gl")
	opening = {
		(row.account, row.leaf): flt(row.balance)
		for row in frappe.db.sql(
			f"""select gl.account, {leaf} as leaf, sum(gl.debit) - sum(gl.credit) as balance from `tabGL Entry` gl
			where {" and ".join(base)} and gl.posting_date < %(from_date)s{match}
			group by gl.account, {leaf}""",  # nosec B608 - columns from the account's layer, values bound
			values,
			as_dict=True,
		)
	}
	days = defaultdict(list)
	for row in frappe.db.sql(
		f"""select gl.account, {leaf} as leaf, gl.posting_date, sum(gl.debit) - sum(gl.credit) as net from `tabGL Entry` gl
		where {" and ".join(base)} and gl.posting_date between %(from_date)s and %(to_date)s{match}
		group by gl.account, {leaf}, gl.posting_date
		order by gl.posting_date""",  # nosec B608 - columns from the account's layer, values bound
		values,
		as_dict=True,
	):
		days[(row.account, row.leaf)].append((getdate(row.posting_date), flt(row.net)))
	rows = []
	for key in set(opening) | set(days):
		account, leaf_value = key
		info = accounts[account]
		running = opening.get(key, 0.0)
		first, worst, contrary_days = None, 0.0, 0
		points = [(from_date, 0.0), *days.get(key, [])]
		for index, (day, net) in enumerate(points):
			running += net
			following = points[index + 1][0] if index + 1 < len(points) else add_days(to_date, 1)
			if following == day:
				continue
			if nature.is_contrary(info.nature, running, precision):
				first = first or day
				worst = max(worst, abs(running))
				contrary_days += date_diff(following, day)
		if first:
			row = _row(account, leaf_value, info, running, precision)
			row.update(
				first_contrary_date=first, largest_contrary=flt(worst, precision), contrary_days=contrary_days
			)
			rows.append(row)
	return rows


def _row(account, leaf, info, balance, precision):
	balance = flt(balance, precision)
	return {
		"account": account,
		"tafsili": leaf or None,
		"nature": _(info.nature),
		"control": _(info.control) if info.control else "",
		"debit": balance if balance > 0 else 0,
		"credit": -balance if balance < 0 else 0,
		"contrary_amount": abs(balance) if nature.is_contrary(info.nature, balance, precision) else 0,
	}


def _columns(filters):
	columns = [
		{
			"fieldname": "account",
			"label": _("Account"),
			"fieldtype": "Link",
			"options": "Account",
			"width": 260,
		},
		{
			"fieldname": "tafsili",
			"label": _("Tafsili Account"),
			"fieldtype": "Link",
			"options": "Tafsili Leaf",
			"width": 200,
		},
		{"fieldname": "nature", "label": _("Balance Nature"), "fieldtype": "Data", "width": 100},
		{"fieldname": "control", "label": _("Nature Control"), "fieldtype": "Data", "width": 100},
		{"fieldname": "debit", "label": _("Debit Balance"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "credit", "label": _("Credit Balance"), "fieldtype": "Currency", "width": 150},
		{
			"fieldname": "contrary_amount",
			"label": _("Contrary Amount"),
			"fieldtype": "Currency",
			"width": 150,
		},
	]
	if filters.basis == ANY_DAY:
		columns += [
			{
				"fieldname": "first_contrary_date",
				"label": _("First Contrary Day"),
				"fieldtype": "Date",
				"width": 120,
			},
			{
				"fieldname": "largest_contrary",
				"label": _("Largest Contrary Amount"),
				"fieldtype": "Currency",
				"width": 150,
			},
			{"fieldname": "contrary_days", "label": _("Contrary Days"), "fieldtype": "Int", "width": 100},
		]
	return columns
