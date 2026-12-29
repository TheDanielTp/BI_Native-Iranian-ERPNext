"""Writing a document's memorandum (انتظامی) lines to the Memorandum Ledger Entry table.

This mirrors what ERPNext does for the GL, with the same lifecycle but fewer moving
parts, because nothing here is merged, converted or linked to parties:

* submit  -> one ledger row per memorandum line (a single bulk insert);
* cancel  -> the rows are flagged ``is_cancelled`` in place (one UPDATE). The GL writes
  counter-entries because its reports sum rows; every memorandum reader filters on
  ``is_cancelled = 0``, so a reversal row would only add noise;
* amend   -> the amended document is a new voucher and posts its own rows;
* rebuild -> rows of a voucher are recreated from the document, for repair or after the
  rules change.

Nothing in this module reads or writes GL Entry.
"""

import frappe
from frappe.utils import flt, getdate, now

LEDGER = "Memorandum Ledger Entry"
VOUCHER_TYPE = "Journal Entry"
# The layers the first version of the tables had; the migration of the old model writes these.
TAFSILI_COLUMNS = tuple(f"tafsili_{layer}" for layer in range(1, 5))

_FIELDS = (
	"name",
	"creation",
	"modified",
	"modified_by",
	"owner",
	"docstatus",
	"idx",
	"company",
	"posting_date",
	"account",
	"debit",
	"credit",
	"voucher_type",
	"voucher_no",
	"voucher_detail_no",
	"voucher_subtype",
	"is_opening",
	"is_cancelled",
	"remarks",
)


def _layer_columns():
	from rahparvaz.tafsili import settings

	return settings.layer_fieldnames()


def ledger_values(doc):
	"""The ledger rows of a Journal Entry as value tuples in ``_FIELDS`` order."""
	timestamp = now()
	columns = _layer_columns()
	user = frappe.session.user
	subtype = doc.get_voucher_subtype()
	opening = "Yes" if doc.get("is_opening") == "Yes" else "No"
	values = []
	for row in doc.get("memorandum_accounts") or []:
		values.append(
			(
				frappe.generate_hash(length=10),
				timestamp,
				timestamp,
				user,
				user,
				0,
				0,
				doc.company,
				doc.posting_date,
				row.account,
				row.debit or 0,
				row.credit or 0,
				VOUCHER_TYPE,
				doc.name,
				row.name,
				subtype,
				opening,
				0,
				row.get("remark") or doc.get("user_remark") or doc.get("remark"),
				*(row.get(column) for column in columns),
			)
		)
	return values


def post(doc):
	"""Insert the live ledger rows of a submitted Journal Entry. Returns the row count."""
	values = ledger_values(doc)
	if values:
		frappe.db.bulk_insert(LEDGER, [*_FIELDS, *_layer_columns()], values)
	return len(values)


def cancel(voucher_no, voucher_type=VOUCHER_TYPE):
	"""Flag a voucher's live rows as cancelled."""
	frappe.db.sql(
		f"""update `tab{LEDGER}` set is_cancelled = 1, modified = %s, modified_by = %s
		where voucher_type = %s and voucher_no = %s and is_cancelled = 0""",  # nosec B608
		(now(), frappe.session.user, voucher_type, voucher_no),
	)


def delete(voucher_no, voucher_type=VOUCHER_TYPE):
	frappe.db.delete(LEDGER, {"voucher_type": voucher_type, "voucher_no": voucher_no})


def classify(voucher_no, *, voucher_subtype, is_opening, voucher_type=VOUCHER_TYPE):
	"""Keep the document kind of the rows in step with ``reclassify_journal_entry``."""
	frappe.db.sql(
		f"""update `tab{LEDGER}` set voucher_subtype = %s, is_opening = %s
		where voucher_type = %s and voucher_no = %s""",  # nosec B608
		(voucher_subtype, is_opening, voucher_type, voucher_no),
	)


def rebuild_journal_entry(name):
	"""Recreate a Journal Entry's ledger rows from the document itself.

	Submitted documents get live rows, cancelled ones get cancelled rows (the history is
	kept, as in the GL), drafts get none. Safe to run repeatedly.
	"""
	doc = frappe.get_doc("Journal Entry", name)
	delete(name)
	if doc.docstatus == 0:
		return 0
	count = post(doc)
	if doc.docstatus == 2:
		cancel(name)
	return count


def rebuild_all(company=None):
	"""Rebuild every Journal Entry that has a memorandum section. Returns {name: rows}."""
	filters = {"parenttype": VOUCHER_TYPE, "parentfield": "memorandum_accounts"}
	names = frappe.get_all("Journal Entry Memorandum Account", filters=filters, pluck="parent", distinct=True)
	if company:
		names = frappe.get_all(
			"Journal Entry", filters={"name": ["in", names or [""]], "company": company}, pluck="name"
		)
	return {name: rebuild_journal_entry(name) for name in names}


def balance(company, account, to_date=None, *, include_opening=True):
	"""Debit minus credit of the live rows of a memorandum account (a convenience for tests and reports)."""
	conditions, values = ["company = %s", "account = %s", "is_cancelled = 0"], [company, account]
	if to_date:
		conditions.append("posting_date <= %s")
		values.append(to_date)
	if not include_opening:
		conditions.append("is_opening != 'Yes'")
	row = frappe.db.sql(
		f"select coalesce(sum(debit - credit), 0) from `tab{LEDGER}` where " + " and ".join(conditions),  # nosec B608
		values,
	)
	return row[0][0]


def voucher_rows(voucher_type, voucher_no):
	"""The memorandum rows a voucher posted, in their order, with their accounts' codes and names. (A cancelled voucher's rows are
	the ones it posted, flagged.)"""
	columns = "".join(f", l.`{column}`" for column in ledger_columns(_layer_columns()))
	return frappe.db.sql(
		f"""select l.account, acc.account_number, acc.account_name, l.debit, l.credit, l.remarks{columns}
		from `tab{LEDGER}` l inner join `tabAccount` acc on acc.name = l.account
		left join `tabJournal Entry Memorandum Account` line on line.name = l.voucher_detail_no
		where l.voucher_type = %s and l.voucher_no = %s order by line.idx, l.name""",  # nosec B608 - columns from settings
		(voucher_type, voucher_no),
		as_dict=True,
	)


def voucher_totals(voucher_nos):
	"""{(voucher type, voucher): total debit} of the vouchers' live memorandum rows."""
	if not voucher_nos:
		return {}
	return {
		(voucher_type, voucher_no): flt(total)
		for voucher_type, voucher_no, total in frappe.db.sql(
			f"""select voucher_type, voucher_no, sum(debit) from `tab{LEDGER}`
			where voucher_no in %s and is_cancelled = 0 group by voucher_type, voucher_no""",  # nosec B608
			(tuple(voucher_nos),),
		)
	}


def matched_sums(matches):
	"""(select expressions, values): debit minus credit for each of ``matches``, {column: value} with columns from the code. An
	empty one takes every row."""
	sums, values = [], {}
	for number, match in enumerate(matches):
		conditions = []
		for column, value in match.items():
			conditions.append(f"`{column}` = %({column}_{number})s")
			values[f"{column}_{number}"] = value
		sums.append(
			f"coalesce(sum(case when {' and '.join(conditions) or '1 = 1'} then debit - credit end), 0)"
		)
	return ", ".join(sums), values


def matched_balances(account, to_date, matches, without=None):
	"""The balance of a memorandum account up to ``to_date`` for each of ``matches`` (``matched_sums``), leaving out the rows of
	the Journal Entry ``without``."""
	sums, values = matched_sums(matches)
	row = frappe.db.sql(
		f"""select {sums} from `tab{LEDGER}`
		where account = %(account)s and is_cancelled = 0 and posting_date <= %(to_date)s
		and not (voucher_type = '{VOUCHER_TYPE}' and voucher_no = %(without)s)""",  # nosec B608 - values bound
		{**values, "account": account, "to_date": getdate(to_date), "without": without or ""},
	)
	return [flt(value) for value in row[0]]


def ledger_columns(columns):
	"""The ones of ``columns`` the ledger has (it may have fewer Tafsili columns than the GL)."""
	return [column for column in columns if frappe.db.has_column(LEDGER, column)]


def tuple_balances(company, to_date, columns, only_vouchers=None):
	"""The live balances per account and Tafsili tuple up to ``to_date`` (positive = debit), nonzero ones only.

	The year end closes them and carries them into the next year. ``columns`` are ledger columns (``ledger_columns``);
	``only_vouchers`` limits the rows to those vouchers.
	"""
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
		f"""select account{select}, sum(debit) - sum(credit) as balance from `tab{LEDGER}`
		where {" and ".join(conditions)}
		group by account{group}
		having round(sum(debit) - sum(credit), 6) != 0""",  # nosec B608 - columns from the settings, values bound
		values,
		as_dict=True,
	)
	for row in rows:
		row["balance"] = round(flt(row["balance"]), 6)
	return rows
