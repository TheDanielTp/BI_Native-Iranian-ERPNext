"""The year-end engine: balances per account, party, dimensions, finance book and Tafsili tuple, the rows of each step,
and the posting.

``ledger_balances`` reads, the ``*_rows`` helpers build the rows a step would post, ``post`` posts them as chunked Journal
Entries. Amounts are in the company currency; a foreign-currency account is closed in its own currency too.
"""

import frappe
from frappe import _
from frappe.model.meta import get_field_precision
from frappe.utils import flt, getdate

from rahparvaz.register.lock import year_end_voucher
from rahparvaz.tafsili import settings
from rahparvaz.year_end import CHUNK


def tuple_columns():
	return settings.layer_fieldnames()


def dimension_columns():
	"""ERPNext's custom accounting dimensions (cost center and project are columns of their own)."""
	from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import get_accounting_dimensions

	return list(get_accounting_dimensions())


def key_fields():
	"""What a closing keeps apart: account, party, dimensions, finance book and Tafsili tuple."""
	return (
		"account",
		"party_type",
		"party",
		"cost_center",
		"project",
		*dimension_columns(),
		"finance_book",
		*tuple_columns(),
	)


def balance_key(row):
	"""The key of a ledger balance or of a row built from one (a row holds its finance book as ``_finance_book``)."""
	return tuple(
		(row.get("_finance_book", row.get("finance_book")) if field == "finance_book" else row.get(field))
		or None
		for field in key_fields()
	)


def ledger_balances(
	company,
	to_date,
	report_type,
	from_date=None,
	exclude_accounts=(),
	only_vouchers=None,
	subtypes=None,
	foreign_residues=False,
):
	"""The live ledger rows with a non-zero balance, grouped by ``key_fields``, as of ``to_date``.

	``only_vouchers`` restricts to the rows of those vouchers; ``subtypes`` to those voucher subtypes (the closing documents).
	``foreign_residues`` gives instead the foreign-currency groups whose balance is zero in one currency and not in the other:
	a Journal Entry cannot close them, so they are revalued first.
	"""
	columns = [*dimension_columns(), *tuple_columns()]
	fields = ", ".join(f"ifnull(gl.`{column}`, '') as `{column}`" for column in columns)
	# Grouped by the same ifnull() it selects: an empty value may be stored as NULL or '' (an import, a direct write), and
	# the two must be one balance, or the closing reverses one and leaves the other.
	group = ", ".join(f"ifnull(gl.`{column}`, '')" for column in columns)
	# ERPNext gives a Journal Entry row without a cost center the company's default, so the closing cannot post a row
	# without one: a ledger row that has none is closed and reopened on the default.
	cost_center = "coalesce(nullif(gl.cost_center, ''), %(default_cost_center)s, '')"
	conditions = ["gl.company = %(company)s", "gl.is_cancelled = 0", "gl.posting_date <= %(to_date)s"]
	values = {
		"company": company,
		"to_date": getdate(to_date),
		"default_cost_center": frappe.get_cached_value("Company", company, "cost_center"),
	}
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
	having = "round(sum(gl.debit) - sum(gl.credit), 6) != 0"
	if foreign_residues:
		conditions.append("acc.account_currency != %(company_currency)s")
		values["company_currency"] = frappe.get_cached_value("Company", company, "default_currency")
		having = """(round(sum(gl.debit) - sum(gl.credit), 6) = 0)
			!= (round(sum(gl.debit_in_account_currency - gl.credit_in_account_currency), 6) = 0)"""
	rows = frappe.db.sql(
		f"""select gl.account, ifnull(gl.party_type, '') as party_type, ifnull(gl.party, '') as party, {cost_center} as cost_center,
		ifnull(gl.project, '') as project, ifnull(gl.finance_book, '') as finance_book, {fields}, sum(gl.debit) as debit,
		sum(gl.credit) as credit, sum(gl.debit_in_account_currency - gl.credit_in_account_currency) as balance_in_account_currency,
		acc.account_currency
		from `tabGL Entry` gl inner join `tabAccount` acc on acc.name = gl.account
		where {" and ".join(conditions)}
		group by gl.account, ifnull(gl.party_type, ''), ifnull(gl.party, ''), {cost_center}, ifnull(gl.project, ''),
			ifnull(gl.finance_book, ''), {group}
		having {having}""",  # nosec B608 - columns come from settings and ERPNext's dimensions, values bound
		values,
		as_dict=True,
	)
	for row in rows:
		row["balance"] = round(flt(row["debit"]) - flt(row["credit"]), 6)
	return rows


def row_for(source, amount, account_amount=None, drop_layers=(), account=None):
	"""A Journal Entry row of ``amount`` (positive = debit) on the source's account, party, dimensions and Tafsili tuple.

	The finance book is the voucher's, not the row's: it is kept as ``_finance_book`` and ``post`` makes one set of
	vouchers per book.
	"""
	amount = round(amount, 6)
	row = {
		"account": account or source["account"],
		"cost_center": source.get("cost_center") or None,
		"project": source.get("project") or None,
	}
	for column in dimension_columns():
		row[column] = source.get(column) or None
	if source.get("party"):
		row["party_type"], row["party"] = source["party_type"], source["party"]
	for number, column in enumerate(tuple_columns(), start=1):
		if source.get(column) and number not in drop_layers:
			row[column] = source[column]
	foreign = round(account_amount, 6) if account_amount else None
	side = "debit_in_account_currency" if amount > 0 else "credit_in_account_currency"
	row[side] = abs(foreign) if foreign else abs(amount)
	if foreign:
		# ERPNext posts foreign x rate rounded to the company currency. The rate is always passed (ERPNext would replace a
		# rate of exactly 1 with the market's), and the base is what ERPNext will post, so the balancing row matches it.
		rate = flt(abs(amount) / abs(foreign), 9)
		row["exchange_rate"] = rate
		amount = (1 if amount > 0 else -1) * flt(abs(foreign) * rate, _base_precision(row["account"]))
	row["_base"] = amount
	row["_foreign"] = foreign
	row["_finance_book"] = source.get("_finance_book", source.get("finance_book")) or None
	return row


def _base_precision(account):
	company = frappe.get_cached_value("Account", account, "company")
	currency = frappe.get_cached_value("Company", company, "default_currency")
	return get_field_precision(frappe.get_meta("Journal Entry Account").get_field("debit"), currency=currency)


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
	"""Rows with the same account, party, dimensions, finance book and tuple become one (what dropping a layer leaves)."""
	merged = {}
	for row in rows:
		key = balance_key(row)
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
	"""The row on ``account`` that balances ``rows`` (None when they already balance), in their finance book."""
	net = round(sum(row["_base"] for row in rows), 6)
	if not net:
		return None
	return row_for({"account": account, "_finance_book": rows[0].get("_finance_book")}, -net)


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
	"""Post rows as Journal Entries of at most CHUNK rows per finance book, each balanced against ``balancing_account``.

	Returns [(voucher, rows, debit)]. The rows keep their Tafsili tuple exactly: they are marked by idx, so the Tafsili
	stages leave them as they are and complete only the balancing row. CHUNK keeps an entry under ERPNext's threshold for
	submitting in the background, which would lose the marks.
	"""
	books = {}
	for row in rows:
		books.setdefault(row.get("_finance_book"), []).append(row)
	made = []
	for book, book_rows in books.items():
		for start in range(0, len(book_rows), CHUNK):
			chunk = book_rows[start : start + CHUNK]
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
					"finance_book": book,
				}
			)
			if any(_is_foreign(line) for line in lines):
				doc.multi_currency = 1
			for line in lines:
				doc.append("accounts", {key: value for key, value in line.items() if not key.startswith("_")})
			doc.flags.tafsili_mirror_rows = {row.idx for row in doc.accounts[: len(chunk)]}
			doc.flags.ignore_exchange_rate = True
			# The tool's own voucher: checks that exist to stop moving balances (account nature) leave it alone. A flag on
			# the document, set only here, so a manual entry of the same kind is still checked.
			doc.flags.from_year_end = True
			doc.insert()
			with year_end_voucher(doc.name):
				doc.submit()
			hide_from_party_ledger(doc.name)
			made.append(
				(doc.name, len(lines), round(sum(line["_base"] for line in lines if line["_base"] > 0), 6))
			)
	return made


def hide_from_party_ledger(voucher_no):
	"""Keep a year-end entry out of ERPNext's receivable and payable ledger.

	The closing and the opening reverse each other per party, so the receivable and payable reports, aging and payment
	reconciliation keep showing the invoices themselves instead of two unallocated entries per party and year. The general
	ledger keeps the rows. Called again after a cancellation, which in ERPNext's immutable-ledger mode adds live rows.
	"""
	frappe.db.sql(
		"update `tabPayment Ledger Entry` set delinked = 1 where voucher_type = 'Journal Entry' and voucher_no = %s",
		voucher_no,
	)


# --- Memorandum (انتظامی) balances ------------------------------------------------------------------------------------------
# The closing clears them and the opening carries them into the next year, in memorandum-only Journal Entries
# (docs/memorandum_design.md): their rows go to the memorandum ledger, never to the GL.

MEMORANDUM_LEDGER = "Memorandum Ledger Entry"


def memorandum_columns():
	"""The Tafsili columns the memorandum ledger has (it may have fewer than the GL)."""
	return [column for column in tuple_columns() if frappe.db.has_column(MEMORANDUM_LEDGER, column)]


def memorandum_balances(company, to_date, only_vouchers=None):
	"""The live memorandum balances per account and Tafsili tuple up to ``to_date`` (positive = debit)."""
	columns = memorandum_columns()
	select = "".join(f", ifnull(`{column}`, '') as `{column}`" for column in columns)
	group = "".join(f", ifnull(`{column}`, '')" for column in columns)
	conditions = ["company = %(company)s", "is_cancelled = 0", "posting_date <= %(to_date)s"]
	values = {"company": company, "to_date": getdate(to_date)}
	if only_vouchers is not None:
		if not only_vouchers:
			return []
		conditions.append("voucher_no in %(only_vouchers)s")
		values["only_vouchers"] = tuple(only_vouchers)
	rows = frappe.db.sql(
		f"""select account{select}, sum(debit) - sum(credit) as balance from `tab{MEMORANDUM_LEDGER}`
		where {" and ".join(conditions)}
		group by account{group}
		having round(sum(debit) - sum(credit), 6) != 0""",  # nosec B608 - columns from the settings, values bound
		values,
		as_dict=True,
	)
	for row in rows:
		row["balance"] = round(flt(row["balance"]), 6)
	return rows


def memorandum_rows(balances, reverse=True, drop_layers=()):
	"""Memorandum section rows that reverse (or repeat) the balances, without the layers not carried, merged per tuple."""
	sign = -1 if reverse else 1
	merged = {}
	columns = memorandum_columns()
	for source in balances:
		amount = round(sign * source["balance"], 6)
		row = {"account": source["account"]}
		for number, column in enumerate(tuple_columns(), start=1):
			if column in columns and source.get(column) and number not in drop_layers:
				row[column] = source[column]
		key = (row["account"], *(row.get(column) for column in columns))
		merged[key] = (row, round(merged.get(key, (row, 0))[1] + amount, 6))
	out = []
	for row, amount in merged.values():
		if abs(amount) < 0.000001:
			continue
		row = dict(row)
		row["debit" if amount > 0 else "credit"] = abs(amount)
		out.append(row)
	return out


def post_memorandum(company, rows, posting_date, voucher_type, remark, opening=False):
	"""One memorandum-only Journal Entry with ``rows``; returns [(voucher, rows, debit)] like ``post``, or [] for no rows."""
	if not rows:
		return []
	debit = round(sum(flt(row.get("debit")) for row in rows), 6)
	credit = round(sum(flt(row.get("credit")) for row in rows), 6)
	if abs(debit - credit) > 0.005:
		frappe.throw(
			_(
				"The memorandum ledger does not balance (debit {0}, credit {1}): correct it before the year end."
			).format(debit, credit)
		)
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
	for row in rows:
		doc.append("memorandum_accounts", row)
	doc.flags.from_year_end = True
	doc.insert()
	with year_end_voucher(doc.name):
		doc.submit()
	return [(doc.name, len(rows), debit)]
