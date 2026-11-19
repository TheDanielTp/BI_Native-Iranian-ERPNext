"""The year-end engine: balances per account, party, dimensions and Tafsili tuple, the rows of each step, and the posting.

``ledger_balances`` reads, the ``*_rows`` helpers build the rows a step would post, ``post`` posts them as chunked Journal
Entries. Amounts are in the company currency; a foreign-currency account is closed in its own currency too.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from rahparvaz.tafsili import settings
from rahparvaz.year_end import CHUNK


def tuple_columns():
	return settings.layer_fieldnames()


def ledger_balances(
	company, to_date, report_type, from_date=None, exclude_accounts=(), only_vouchers=None, subtypes=None
):
	"""The live ledger rows with a non-zero balance, grouped by account, party, cost center, project and Tafsili tuple, as of ``to_date``.

	``only_vouchers`` restricts to the rows of those vouchers; ``subtypes`` to those voucher subtypes (the closing documents).
	"""
	columns = tuple_columns()
	fields = ", ".join(f"ifnull(gl.`{column}`, '') as `{column}`" for column in columns)
	group = ", ".join(f"gl.`{column}`" for column in columns)
	conditions = ["gl.company = %(company)s", "gl.is_cancelled = 0", "gl.posting_date <= %(to_date)s"]
	values = {"company": company, "to_date": getdate(to_date)}
	if report_type:
		conditions.append("acc.report_type = %(report_type)s")
		values["report_type"] = report_type
	if from_date:
		conditions.append("gl.posting_date >= %(from_date)s")
		values["from_date"] = getdate(from_date)
	if exclude_accounts:
		conditions.append("gl.account not in %(exclude_accounts)s")
		values["exclude_accounts"] = tuple(exclude_accounts)
	if only_vouchers is not None:
		if not only_vouchers:
			return []
		conditions.append("gl.voucher_no in %(only_vouchers)s")
		values["only_vouchers"] = tuple(only_vouchers)
	if subtypes:
		conditions.append("gl.voucher_subtype in %(subtypes)s")
		values["subtypes"] = tuple(subtypes)
	rows = frappe.db.sql(
		f"""select gl.account, ifnull(gl.party_type, '') as party_type, ifnull(gl.party, '') as party, ifnull(gl.cost_center, '') as cost_center,
		ifnull(gl.project, '') as project, {fields}, sum(gl.debit) as debit, sum(gl.credit) as credit,
		sum(gl.debit_in_account_currency - gl.credit_in_account_currency) as balance_in_account_currency, acc.account_currency
		from `tabGL Entry` gl inner join `tabAccount` acc on acc.name = gl.account
		where {" and ".join(conditions)}
		group by gl.account, gl.party_type, gl.party, gl.cost_center, gl.project, {group}
		having round(sum(gl.debit) - sum(gl.credit), 6) != 0""",  # nosec B608 - columns come from settings, values bound
		values,
		as_dict=True,
	)
	for row in rows:
		row["balance"] = round(flt(row["debit"]) - flt(row["credit"]), 6)
	return rows


def row_for(source, amount, account_amount=None, drop_layers=(), account=None):
	"""A Journal Entry row of ``amount`` (positive = debit) on the source's account, party, dimensions and Tafsili tuple."""
	amount = round(amount, 6)
	row = {
		"account": account or source["account"],
		"cost_center": source.get("cost_center") or None,
		"project": source.get("project") or None,
	}
	if source.get("party"):
		row["party_type"], row["party"] = source["party_type"], source["party"]
	for number, column in enumerate(tuple_columns(), start=1):
		if source.get(column) and number not in drop_layers:
			row[column] = source[column]
	foreign = round(account_amount, 6) if account_amount else None
	side = "debit_in_account_currency" if amount > 0 else "credit_in_account_currency"
	row[side] = abs(foreign) if foreign else abs(amount)
	if foreign:
		row["exchange_rate"] = abs(amount) / abs(foreign)  # the base amount is exactly what the ledger holds
	row["_base"] = amount
	row["_foreign"] = foreign
	return row


def reversal_rows(balances, drop_layers=(), reverse=True):
	"""One row per balance that reverses it (``reverse=True``) or repeats it, without the layers that are not carried."""
	sign = -1 if reverse else 1
	return [
		row_for(
			source,
			sign * source["balance"],
			sign * flt(source["balance_in_account_currency"]) if _is_foreign(source) else None,
			drop_layers,
		)
		for source in balances
	]


def _is_foreign(row):
	"""Whether the row's account is kept in another currency than its company."""
	account = row["account"]
	currency, company = frappe.get_cached_value("Account", account, ["account_currency", "company"])
	return bool(currency) and currency != frappe.get_cached_value("Company", company, "default_currency")


def merge_rows(rows):
	"""Rows with the same account, party, dimensions and tuple become one (what dropping a layer leaves)."""
	columns = tuple_columns()
	merged = {}
	for row in rows:
		key = tuple(
			row.get(field) for field in ("account", "party_type", "party", "cost_center", "project", *columns)
		)
		if key not in merged:
			merged[key] = dict(row)
			continue
		target = merged[key]
		net = round(target["_base"] + row["_base"], 6)
		foreign = None
		if target.get("_foreign") is not None or row.get("_foreign") is not None:
			foreign = round((target.get("_foreign") or 0) + (row.get("_foreign") or 0), 6)
		fresh = row_for(target, net, foreign)
		target.update({key_: value for key_, value in fresh.items() if key_.startswith("_")})
		target.pop("debit_in_account_currency", None)
		target.pop("credit_in_account_currency", None)
		target.pop("exchange_rate", None)
		target.update(
			{
				key_: value
				for key_, value in fresh.items()
				if key_.endswith("_in_account_currency") or key_ == "exchange_rate"
			}
		)
	return [row for row in merged.values() if abs(row["_base"]) > 0.000001]


def balancing_row(rows, account):
	"""The row on ``account`` that balances ``rows`` (None when they already balance)."""
	net = round(sum(row["_base"] for row in rows), 6)
	if not net:
		return None
	return row_for({"account": account}, -net)


def check_accounts(company, accounts):
	"""The accounts must be ledger accounts of the company; returns a list of problems."""
	problems = []
	for label, account in accounts.items():
		values = (
			frappe.db.get_value(
				"Account", account, ["company", "is_group", "disabled", "is_memorandum"], as_dict=True
			)
			if account
			else None
		)
		if not values:
			problems.append(_("Choose the {0} account.").format(_(label)))
		elif values.company != company or values.is_group or values.disabled or values.is_memorandum:
			problems.append(_("{0} must be a ledger account of {1}.").format(account, company))
	return problems


def post(company, rows, posting_date, voucher_type, balancing_account, remark, opening=False):
	"""Post rows as Journal Entries of at most CHUNK rows, each balanced against ``balancing_account``.

	Returns [(voucher, rows, debit)]. The rows keep their Tafsili tuple exactly: the entries are marked so the voucher stage does
	not re-derive them.
	"""
	made = []
	for start in range(0, len(rows), CHUNK):
		chunk = rows[start : start + CHUNK]
		balance = balancing_row(chunk, balancing_account)
		lines = chunk + ([balance] if balance else [])
		doc = frappe.new_doc("Journal Entry")
		doc.update(
			{
				"company": company,
				"posting_date": posting_date,
				"voucher_type": voucher_type,
				"user_remark": remark,
				"is_opening": "Yes" if opening else "No",
			}
		)
		if any(_is_foreign(line) for line in lines):
			doc.multi_currency = 1
		for line in lines:
			doc.append("accounts", {key: value for key, value in line.items() if not key.startswith("_")})
		# The rows repeat the ledger's tuples exactly, whatever today's rules say: the Tafsili stages leave them as they
		# are and complete only the balancing row. CHUNK keeps the entry under ERPNext's background-submit threshold.
		doc.flags.tafsili_mirror_rows = {row.idx for row in doc.accounts[: len(chunk)]}
		doc.insert()
		doc.submit()
		made.append(
			(doc.name, len(lines), round(sum(line["_base"] for line in lines if line["_base"] > 0), 6))
		)
	return made
