"""دفتر حساب‌های انتظامی: the only report that shows memorandum (انتظامی) entries.

Memorandum entries live in their own table and are read by nothing else: not the
Journal, Kol, Moein or Tafsili books, not a trial balance and not a financial
statement. This ledger lists, account by account, the opening balance, the movements,
the period totals and the closing balance, like a Moein book.
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import getdate

from rahparvaz.accounting.document_kinds import excluded_kinds, exclusion_sql
from rahparvaz.ledger_reports.extras import balance_side
from rahparvaz.tafsili.leaves import leaf_labels

LEDGER = "Memorandum Ledger Entry"
LAYERS = 4


def execute(filters=None):
	filters = validate_filters(filters)
	accounts = selected_accounts(filters)
	movements = get_movements(filters, accounts)
	openings = get_opening_balances(filters, accounts)
	layers = [
		layer for layer in range(1, LAYERS + 1) if any(row.get(f"tafsili_{layer}") for row in movements)
	]
	add_tafsili_values(movements, layers)
	return get_columns(layers), build_rows(accounts, openings, movements)


def validate_filters(filters):
	filters = frappe._dict(filters or {})
	for fieldname in ("company", "from_date", "to_date"):
		if not filters.get(fieldname):
			frappe.throw(_("{0} is required.").format(_(fieldname.replace("_", " ").title())))
	if not frappe.has_permission(LEDGER, "read"):
		frappe.throw(_("You do not have permission to read memorandum entries."), frappe.PermissionError)
	frappe.get_doc("Company", filters.company).check_permission("read")
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date cannot be after To Date."))
	return filters


def selected_accounts(filters):
	"""{account: info} of the memorandum ledger accounts in scope, in chart-code order.

	A group selects every account below it; no selection means every memorandum account.
	"""
	rows = frappe.get_all(
		"Account",
		filters={"company": filters.company, "is_memorandum": 1},
		fields=["name", "account_number", "account_name", "is_group", "lft", "rgt"],
		order_by="account_number, name",
		limit_page_length=0,
	)
	selected = filters.get("account")
	if selected:
		if isinstance(selected, str):
			selected = frappe.parse_json(selected) if selected.startswith("[") else [selected]
		scopes = []
		for name in selected:
			scope = next((row for row in rows if row.name == name), None)
			if not scope:
				frappe.throw(_("{0} is not a memorandum account of this company.").format(name))
			scopes.append(scope)
		rows = [row for row in rows if any(scope.lft <= row.lft and row.rgt <= scope.rgt for scope in scopes)]
	return {row.name: row for row in rows if not row.is_group}


def _conditions(filters, accounts, prefix="m."):
	conditions = [
		f"{prefix}company = %(company)s",
		f"{prefix}is_cancelled = 0",
		f"{prefix}account in %(accounts)s",
	]
	values = {"company": filters.company, "accounts": tuple(accounts) or ("",)}
	if filters.get("tafsili_leaf"):
		conditions.append(
			"(" + " or ".join(f"{prefix}tafsili_{layer} = %(leaf)s" for layer in range(1, LAYERS + 1)) + ")"
		)
		values["leaf"] = filters.tafsili_leaf
	if filters.get("source_voucher_number"):
		conditions.append("je.accounting_import_voucher_number = %(source_number)s")
		values["source_number"] = filters.source_voucher_number
	return conditions, values


def get_movements(filters, accounts):
	if not accounts:
		return []
	conditions, values = _conditions(filters, accounts)
	conditions.append("m.posting_date between %(from_date)s and %(to_date)s")
	values.update(from_date=filters.from_date, to_date=filters.to_date)
	return frappe.db.sql(
		f"""select m.name, m.posting_date, m.account, m.debit, m.credit, m.voucher_no,
			m.remarks, m.is_opening, m.voucher_subtype, m.tafsili_1, m.tafsili_2, m.tafsili_3, m.tafsili_4,
			je.accounting_import_voucher_number as source_document_number
		from `tab{LEDGER}` m
		left join `tabJournal Entry` je on je.name = m.voucher_no and m.voucher_type = 'Journal Entry'
		where {" and ".join(conditions)} {exclusion_sql(excluded_kinds(filters), "m.")}
		order by m.posting_date, m.creation, m.name""",  # nosec B608 - fixed text, values bound
		values,
		as_dict=True,
	)


def get_opening_balances(filters, accounts):
	"""{account: debit minus credit} before the period."""
	if not accounts:
		return {}
	conditions, values = _conditions(filters, accounts)
	conditions.append("m.posting_date < %(from_date)s")
	values["from_date"] = filters.from_date
	rows = frappe.db.sql(
		f"""select m.account, sum(m.debit - m.credit) from `tab{LEDGER}` m
		left join `tabJournal Entry` je on je.name = m.voucher_no and m.voucher_type = 'Journal Entry'
		where {" and ".join(conditions)} {exclusion_sql(excluded_kinds(filters), "m.")}
		group by m.account""",  # nosec B608
		values,
	)
	return {account: Decimal(str(balance or 0)) for account, balance in rows}


def add_tafsili_values(rows, layers):
	leaves = {row.get(f"tafsili_{layer}") for row in rows for layer in layers} - {None}
	if not leaves:
		return
	info = leaf_labels(leaves)
	for row in rows:
		for layer in layers:
			leaf = info.get(row.get(f"tafsili_{layer}"))
			row[f"tafsili_code_{layer}"] = leaf.code if leaf else ""
			row[f"tafsili_title_{layer}"] = leaf.title if leaf else ""


def build_rows(accounts, openings, movements):
	by_account = defaultdict(list)
	for row in movements:
		by_account[row.account].append(row)

	output = []
	grand_debit = grand_credit = Decimal(0)
	shown = 0
	for name, account in accounts.items():
		rows = by_account.get(name, [])
		opening = openings.get(name, Decimal(0))
		if not rows and not opening:
			continue
		shown += 1
		code, title = account.account_number or "", account.account_name or ""
		balance = opening
		output.append(_label_row("opening", "مانده اول دوره", code, title, balance))
		debit = credit = Decimal(0)
		for row in rows:
			row_debit, row_credit = Decimal(str(row.debit or 0)), Decimal(str(row.credit or 0))
			balance += row_debit - row_credit
			debit += row_debit
			credit += row_credit
			row.update(
				account_code=code,
				account_title=title,
				balance=float(balance),
				balance_side=balance_side(balance),
			)
			output.append(row)
		output.append(
			{
				**_label_row("account_total", "جمع گردش دوره", code, title, None),
				"debit": float(debit),
				"credit": float(credit),
			}
		)
		output.append(_label_row("closing", "مانده پایان دوره", code, title, balance))
		grand_debit += debit
		grand_credit += credit
	if shown > 1:
		output.append(
			{
				"ledger_row_type": "grand_total",
				"remarks": "جمع کل",
				"debit": float(grand_debit),
				"credit": float(grand_credit),
			}
		)
	return output


def _label_row(kind, label, code, title, balance):
	row = {"ledger_row_type": kind, "remarks": label, "account_code": code, "account_title": title}
	if balance is not None:
		row.update(balance=float(balance), balance_side=balance_side(balance))
	return row


def get_columns(layers):
	columns = [
		{"fieldname": "posting_date", "label": _("Posting Date"), "fieldtype": "Date", "width": 110},
		{
			"fieldname": "voucher_no",
			"label": _("Journal Entry"),
			"fieldtype": "Link",
			"options": "Journal Entry",
			"width": 150,
		},
		{
			"fieldname": "source_document_number",
			"label": _("Source Voucher Number"),
			"fieldtype": "Data",
			"width": 110,
		},
		{"fieldname": "account_code", "label": _("Account Code"), "fieldtype": "Data", "width": 100},
		{"fieldname": "account_title", "label": _("Account Title"), "fieldtype": "Data", "width": 240},
	]
	for layer in layers:
		columns.extend(
			[
				{
					"fieldname": f"tafsili_code_{layer}",
					"label": _("Tafsili Code {0}").format(layer),
					"fieldtype": "Data",
					"width": 110,
				},
				{
					"fieldname": f"tafsili_title_{layer}",
					"label": _("Tafsili Title {0}").format(layer),
					"fieldtype": "Data",
					"width": 200,
				},
			]
		)
	columns.extend(
		[
			{"fieldname": "remarks", "label": _("Remarks"), "fieldtype": "Data", "width": 260},
			{"fieldname": "debit", "label": _("Debit"), "fieldtype": "Currency", "width": 150},
			{"fieldname": "credit", "label": _("Credit"), "fieldtype": "Currency", "width": 150},
			{"fieldname": "balance", "label": _("Balance"), "fieldtype": "Currency", "width": 160},
			{"fieldname": "balance_side", "label": "تشخیص", "fieldtype": "Data", "width": 70},
		]
	)
	return columns
