"""One-time move of the old memorandum (انتظامی) model into the new one.

Before: ``Memorandum Account`` (a tree of its own), ``Memorandum Voucher`` and its lines.
After:  flagged ``Account`` rows, a memorandum section on a Journal Entry, and the rows of
``Memorandum Ledger Entry``.

* Accounts. A memorandum account that came from the chart (``source_account``) is flagged
  and enabled in place; the others are created in the Account tree under a group 9 that is
  created from their own groups. The Tafsili layer rules move to the Account.
* Vouchers. The lines of a voucher become the memorandum section of its related Journal
  Entry (they are inserted into the submitted document and posted). A voucher without
  one becomes a Journal Entry that consists of the section alone. Cancelled vouchers keep
  their cancelled history. Tafsili allocations become the per-layer columns
  ``tafsili_1..4`` (a layer is a column).
* Nothing is deleted here. The old doctypes are removed afterwards by Frappe's orphan
  clean-up, once their files are gone, so a failed check stops the migration with the old
  data still in place; the whole run is one transaction.

The totals of every account and every account/Tafsili pair are compared with the old lines
and the General Ledger is checked to be untouched before the run is accepted.
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import now

from rahparvaz.accounting.document_kinds import KIND_VOUCHER_TYPES
from rahparvaz.accounting_import.source_kinds import FUND_SQL_SOURCE_KINDS, VERESK_SOURCE_KINDS
from rahparvaz.memorandum import posting

SECTION = "Journal Entry Memorandum Account"
TAFSILI_COLUMNS = posting.TAFSILI_COLUMNS
SOURCE_KINDS = {**VERESK_SOURCE_KINDS, **FUND_SQL_SOURCE_KINDS, "Regular": "regular"}
ROOT_TYPE = "Asset"


def old_model_exists():
	return all(
		frappe.db.table_exists(doctype)
		for doctype in ("Memorandum Account", "Memorandum Voucher", "Memorandum Voucher Line")
	)


def preview():
	"""What would be migrated, per company. Read-only."""
	if not old_model_exists():
		return {}
	result = {}
	for company in frappe.get_all("Company", pluck="name"):
		accounts = frappe.db.count("Memorandum Account", {"company": company})
		if not accounts:
			continue
		result[company] = {
			"accounts": accounts,
			"vouchers": frappe.db.count("Memorandum Voucher", {"company": company}),
			"live_vouchers": frappe.db.count("Memorandum Voucher", {"company": company, "docstatus": 1}),
		}
	return result


def migrate(force=False):
	"""Run the whole move. One transaction: any failed check raises and nothing is kept."""
	if not old_model_exists():
		return {"skipped": "the old memorandum model is already gone"}
	if not force and (frappe.db.count("Memorandum Ledger Entry") or frappe.db.count(SECTION)):
		return {"skipped": "already migrated"}
	plan = preview()
	if not plan:
		return {"skipped": "no memorandum data"}

	gl_before = _gl_fingerprint()
	savepoint = "memorandum_migration"
	frappe.db.savepoint(savepoint)
	try:
		summary = {}
		for company in plan:
			summary[company] = _migrate_company(company)
		_verify(plan)
		if _gl_fingerprint() != gl_before:
			frappe.throw(_("The General Ledger changed during the memorandum migration."))
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		raise
	return summary


# --- Accounts ---------------------------------------------------------------------------


def _migrate_company(company):
	account_map = _migrate_accounts(company)
	vouchers = _migrate_vouchers(company, account_map)
	return {"accounts": len(account_map), **vouchers}


def _depth(row, by_name):
	depth = 0
	while row.parent_memorandum_account:
		row = by_name[row.parent_memorandum_account]
		depth += 1
	return depth


def _migrate_accounts(company):
	rows = frappe.get_all(
		"Memorandum Account",
		filters={"company": company},
		fields=[
			"name",
			"account_code",
			"account_name",
			"parent_memorandum_account",
			"is_group",
			"disabled",
			"source_account",
		],
	)
	by_name = {row.name: row for row in rows}
	account_map = {}
	for row in sorted(rows, key=lambda r: (_depth(r, by_name), r.account_code)):
		if row.source_account:
			account_map[row.name] = _flag_existing(company, row)
		else:
			parent = account_map[row.parent_memorandum_account] if row.parent_memorandum_account else None
			account_map[row.name] = _create_account(company, row, parent)
		_copy_tafsili_rules(row.name, account_map[row.name])
	_check_tree(company, account_map, by_name)
	return account_map


def _flag_existing(company, row):
	account = row.source_account
	info = frappe.db.get_value("Account", account, ["company", "is_group"], as_dict=True)
	if not info or info.company != company:
		frappe.throw(_("Memorandum account {0}: its chart account is missing.").format(row.account_code))
	if frappe.db.exists("GL Entry", {"account": account, "is_cancelled": 0}):
		frappe.throw(_("Account {0} still has live General Ledger entries.").format(account))
	# The old migration disabled the chart accounts; they are in use again.
	frappe.db.set_value("Account", account, {"is_memorandum": 1, "disabled": 0}, update_modified=False)
	return account


def _create_account(company, row, parent):
	conflict = frappe.db.get_value("Account", {"company": company, "account_number": row.account_code})
	if conflict:
		frappe.throw(_("Account number {0} is already used by {1}.").format(row.account_code, conflict))
	values = {
		"doctype": "Account",
		"company": company,
		"account_number": row.account_code,
		"account_name": row.account_name,
		"is_group": row.is_group,
		"is_memorandum": 1,
		"disabled": 0,
	}
	if parent:
		values["parent_account"] = parent
	else:
		values.update(root_type=ROOT_TYPE, report_type="Balance Sheet")
	account = frappe.get_doc(values)
	# A new root has no parent, which the form marks mandatory; charts are created this way.
	account.flags.ignore_mandatory = not parent
	return account.insert(ignore_permissions=True).name


def _copy_tafsili_rules(old_name, account):
	rules = frappe.get_all(
		"Tafsili Layer Rule",
		filters={
			"parenttype": "Memorandum Account",
			"parent": old_name,
			"parentfield": "tafsili_layer_rules",
		},
		fields=["*"],
		order_by="idx",
	)
	if not rules:
		return
	frappe.db.delete(
		"Tafsili Layer Rule",
		{"parenttype": "Account", "parent": account, "parentfield": "tafsili_layer_rules"},
	)
	for index, rule in enumerate(rules, 1):
		rule.update(parent=account, parenttype="Account", name=frappe.generate_hash(length=10), idx=index)
		frappe.get_doc({"doctype": "Tafsili Layer Rule", **rule}).db_insert()


def _check_tree(company, account_map, by_name):
	"""Every migrated account sits under the same parent as before and the flag is consistent."""
	for old, account in account_map.items():
		parent = by_name[old].parent_memorandum_account
		if parent and frappe.db.get_value("Account", account, "parent_account") != account_map[parent]:
			frappe.throw(
				_("Memorandum account {0} is not under the same parent as before.").format(
					by_name[old].account_code
				)
			)
	unflagged = frappe.db.sql(
		"""select child.name from `tabAccount` child join `tabAccount` parent on parent.name = child.parent_account
		where child.company = %s and parent.is_memorandum = 1 and child.is_memorandum = 0""",
		company,
	)
	if unflagged:
		frappe.throw(_("Accounts below a memorandum group are not flagged: {0}").format(unflagged[0][0]))
	frappe.clear_document_cache("Account")
	frappe.clear_cache(doctype="Account")


# --- Vouchers ---------------------------------------------------------------------------


def _allocations():
	"""{allocation: {layer: leaf}} for every allocation used by a memorandum line."""
	layers = defaultdict(dict)
	for detail in frappe.db.sql(
		"""select d.parent, d.layer_number, d.tafsili_leaf from `tabTafsili Allocation Detail` d
		where d.parenttype = 'Tafsili Allocation' and d.parent in (
			select distinct tafsili_allocation from `tabMemorandum Voucher Line`
			where tafsili_allocation is not null and tafsili_allocation != '')""",
		as_dict=True,
	):
		layers[detail.parent][int(detail.layer_number)] = detail.tafsili_leaf
	return layers


def _tafsili_columns(allocation, allocations):
	values = dict.fromkeys(TAFSILI_COLUMNS)
	for layer, leaf in (allocations.get(allocation) or {}).items():
		if layer < 1 or layer > len(TAFSILI_COLUMNS):
			frappe.throw(_("Tafsili layer {0} has no column.").format(layer))
		values[f"tafsili_{layer}"] = leaf
	return values


def _migrate_vouchers(company, account_map):
	allocations = _allocations()
	vouchers = frappe.get_all(
		"Memorandum Voucher",
		filters={"company": company},
		fields=[
			"name",
			"company",
			"creation",
			"modified",
			"owner",
			"docstatus",
			"posting_date",
			"title",
			"source_journal_entry",
			"source_voucher_number",
			"import_batch",
			"source_voucher_key",
			"source_kind",
			"amended_from",
		],
		order_by="creation, name",
	)
	lines = defaultdict(list)
	for line in frappe.db.sql(
		"""select l.* from `tabMemorandum Voucher Line` l join `tabMemorandum Voucher` v on v.name = l.parent
		where v.company = %s order by l.parent, l.idx""",
		company,
		as_dict=True,
	):
		lines[line.parent].append(line)

	attached = created = 0
	journal_of = {}
	attached_journals = []
	for voucher in vouchers:
		rows = [_section_row(line, account_map, allocations) for line in lines[voucher.name]]
		if not rows:
			continue
		if voucher.source_journal_entry:
			journal = _attach(voucher, rows)
			attached_journals.append(journal)
			attached += 1
		else:
			journal = _create_journal(voucher, rows, journal_of)
			created += 1
		journal_of[voucher.name] = journal
	# Attached lines were inserted under documents that are already submitted (or cancelled):
	# post them now. Created documents posted themselves when they were submitted.
	for name in attached_journals:
		posting.rebuild_journal_entry(name)
	return {"attached": attached, "created": created}


def _section_row(line, account_map, allocations):
	return {
		"account": account_map[line.memorandum_account],
		"debit": line.debit or 0,
		"credit": line.credit or 0,
		"remark": line.remark,
		"source_line_key": line.source_line_key or line.name,
		**_tafsili_columns(line.tafsili_allocation, allocations),
	}


def _attach(voucher, rows):
	journal = voucher.source_journal_entry
	info = frappe.db.get_value(
		"Journal Entry", journal, ["company", "posting_date", "docstatus"], as_dict=True
	)
	if not info or str(info.posting_date) != str(voucher.posting_date):
		frappe.throw(_("Voucher {0}: its Journal Entry is missing or on another date.").format(voucher.name))
	if info.docstatus != voucher.docstatus:
		frappe.throw(
			_("Voucher {0} and Journal Entry {1} are not in the same state.").format(voucher.name, journal)
		)
	if frappe.db.exists(SECTION, {"parent": journal, "parentfield": "memorandum_accounts"}):
		frappe.throw(_("Journal Entry {0} already has a memorandum section.").format(journal))
	_insert_rows(journal, "Journal Entry", info.docstatus, voucher, rows)
	return journal


def _insert_rows(journal, parenttype, docstatus, voucher, rows):
	timestamp = now()
	fields = [
		"name",
		"creation",
		"modified",
		"modified_by",
		"owner",
		"docstatus",
		"idx",
		"parent",
		"parentfield",
		"parenttype",
		"account",
		"debit",
		"credit",
		"remark",
		"source_line_key",
		*TAFSILI_COLUMNS,
	]
	values = [
		(
			frappe.generate_hash(length=10),
			voucher.creation,
			timestamp,
			voucher.owner,
			voucher.owner,
			docstatus,
			index,
			journal,
			"memorandum_accounts",
			parenttype,
			row["account"],
			row["debit"],
			row["credit"],
			row["remark"],
			row["source_line_key"],
			*(row[column] for column in TAFSILI_COLUMNS),
		)
		for index, row in enumerate(rows, 1)
	]
	frappe.db.bulk_insert(SECTION, fields, values)


def _create_journal(voucher, rows, journal_of):
	"""A Journal Entry made of the memorandum section alone."""
	kind = SOURCE_KINDS.get(voucher.source_kind or "", "regular")
	document = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": voucher.company,
			"posting_date": voucher.posting_date,
			"voucher_type": KIND_VOUCHER_TYPES[kind],
			"is_opening": "Yes" if kind == "opening" else "No",
			"user_remark": voucher.title,
			"accounting_import_batch": voucher.import_batch,
			"accounting_import_voucher_number": voucher.source_voucher_number,
			"accounting_import_source_key": voucher.source_voucher_key,
			"accounting_import_source_kind": voucher.source_kind,
			"amended_from": journal_of.get(voucher.amended_from),
			"memorandum_accounts": rows,
		}
	)
	document.flags.ignore_permissions = True
	if voucher.docstatus == 2:
		# Cancelled history is kept exactly as it was recorded: some of it predates the
		# rescaling of the amounts and has decimals that validation would round.
		document.flags.ignore_validate = True
		document.title = voucher.title
	document.insert()
	document.submit()
	if voucher.docstatus == 2:
		document.cancel()
	frappe.db.set_value(
		"Journal Entry",
		document.name,
		{"creation": voucher.creation, "owner": voucher.owner},
		update_modified=False,
	)
	return document.name


# --- Verification -----------------------------------------------------------------------


def _gl_fingerprint():
	return frappe.db.sql(
		"select count(*), coalesce(sum(debit), 0), coalesce(sum(credit), 0) from `tabGL Entry`"
	)[0]


def _totals(rows):
	totals = defaultdict(lambda: [Decimal(0), Decimal(0), 0])
	for key, debit, credit in rows:
		entry = totals[key]
		entry[0] += Decimal(str(debit or 0))
		entry[1] += Decimal(str(credit or 0))
		entry[2] += 1
	return {key: tuple(value) for key, value in totals.items()}


def _verify(plan):
	"""The new ledger carries exactly what the live old vouchers carried."""
	allocations = _allocations()
	for company in plan:
		account_map = {
			row.name: _account_for(row)
			for row in frappe.get_all(
				"Memorandum Account",
				filters={"company": company},
				fields=["name", "account_code", "source_account"],
			)
		}
		old = []
		for line in frappe.db.sql(
			"""select l.memorandum_account, l.tafsili_allocation, l.debit, l.credit
			from `tabMemorandum Voucher Line` l join `tabMemorandum Voucher` v on v.name = l.parent
			where v.company = %s and v.docstatus = 1""",
			company,
			as_dict=True,
		):
			columns = _tafsili_columns(line.tafsili_allocation, allocations)
			old.append(
				(
					(account_map[line.memorandum_account], *(columns[c] for c in TAFSILI_COLUMNS)),
					line.debit,
					line.credit,
				)
			)
		new = frappe.db.sql(
			"""select account, tafsili_1, tafsili_2, tafsili_3, tafsili_4, debit, credit
			from `tabMemorandum Ledger Entry` where company = %s and is_cancelled = 0""",
			company,
		)
		if _totals(old) != _totals((row[:5], row[5], row[6]) for row in new):
			frappe.throw(_("The memorandum ledger of {0} differs from the old vouchers.").format(company))
		cancelled_old = frappe.db.sql(
			"""select count(*) from `tabMemorandum Voucher Line` l join `tabMemorandum Voucher` v on v.name = l.parent
			where v.company = %s and v.docstatus = 2""",
			company,
		)[0][0]
		cancelled_new = frappe.db.count("Memorandum Ledger Entry", {"company": company, "is_cancelled": 1})
		if cancelled_old != cancelled_new:
			frappe.throw(
				_("The cancelled memorandum history of {0} differs from the old vouchers.").format(company)
			)
		unbalanced = frappe.db.sql(
			"""select voucher_no from `tabMemorandum Ledger Entry` where company = %s and is_cancelled = 0
			group by voucher_no having round(sum(debit) - sum(credit), 6) != 0 limit 1""",
			company,
		)
		if unbalanced:
			frappe.throw(_("Memorandum document {0} does not balance.").format(unbalanced[0][0]))


def _account_for(row):
	if row.source_account:
		return row.source_account
	return frappe.db.get_value(
		"Account",
		{
			"company": frappe.db.get_value("Memorandum Account", row.name, "company"),
			"account_number": row.account_code,
		},
	)


def dry_run():
	"""Run the migration, report what it did, and roll everything back."""
	savepoint = "memorandum_dry_run"
	frappe.db.savepoint(savepoint)
	try:
		summary = migrate(force=True)
		summary["ledger_rows"] = frappe.db.count("Memorandum Ledger Entry")
		summary["flagged_accounts"] = frappe.db.count("Account", {"is_memorandum": 1})
		return summary
	finally:
		frappe.db.rollback(save_point=savepoint)
