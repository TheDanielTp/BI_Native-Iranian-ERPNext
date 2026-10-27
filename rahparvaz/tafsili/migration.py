"""One-time move from Tafsili Allocation and flat layer rules to layer columns and layer tables.

Before: an account's rules were flat rows (layer, entire group or one leaf, group) and every
posting row pointed to a Tafsili Allocation (one composite record per account and selection,
registered as an Accounting Dimension on some fifty doctypes).

After: an account's rules are the layer, target and leaf tables, and every posting row carries
``tafsili_1 .. tafsili_N`` (one Tafsili Leaf per layer) itself.

The data move (phase 1) is one transaction and is verified before anything is removed: the
rules are rebuilt from the new tables and compared with the old rows, and the debit and credit
of every account and Tafsili account are compared before and after. Only then (phase 2, DDL
that commits implicitly) the allocation machinery is removed: the Accounting Dimension and its
custom fields, the old custom fields on Account and Journal Entry Account, the columns, and
the tables of the three old doctypes.
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _

from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili import settings
from rahparvaz.tafsili.convert import rules_to_tables

OLD_TABLES = ("Tafsili Allocation Detail", "Tafsili Allocation", "Tafsili Layer Rule")
POSTING_TABLES = ("GL Entry", "Journal Entry Account")
# Custom fields of the old model (besides the Accounting Dimension's tafsili_allocation fields).
OLD_CUSTOM_FIELDS = {
	"Account": ("tafsili_layer_rules",),
	"Journal Entry Account": ("tafsili_allocation", "select_tafsili", "tafsili_summary", "tafsili_section"),
	"Sales Invoice": (
		"receivable_tafsili_allocation",
		"select_tafsili",
		"tafsili_summary",
		"tafsili_allocation",
	),
	"Sales Invoice Item": ("tafsili_allocation", "select_tafsili", "tafsili_summary"),
	"Sales Taxes and Charges": ("tafsili_allocation", "select_tafsili", "tafsili_summary"),
}
# Columns left behind by earlier versions of the Tafsili work.
STALE_COLUMNS = {"GL Entry": ("tafsili_account",), "Journal Entry Account": ("tafsili_account",)}
CHILD_TABLES = (
	("tafsili_layers", "Account Tafsili Layer"),
	("tafsili_targets", "Account Tafsili Target"),
	("tafsili_leaves", "Account Tafsili Leaf"),
)


def old_model_exists():
	return all(frappe.db.table_exists(name) for name in OLD_TABLES)


def migrate(force=False):
	"""Both phases. Returns a summary; raises (leaving the data untouched) if a check fails."""
	if not old_model_exists():
		return {"skipped": "the old Tafsili model is already gone"}
	if not force and frappe.db.count("Account Tafsili Layer"):
		return {"skipped": "already migrated"}
	_refuse_unsupported_data()
	settings.ensure_layer_columns()
	frappe.db.commit()

	savepoint = "tafsili_migration"
	frappe.db.savepoint(savepoint)
	try:
		summary = {"rules": _migrate_rules(), "postings": _migrate_postings()}
		_verify_rules()
		_verify_postings()
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		raise
	frappe.db.commit()
	summary["removed"] = remove_old_model()
	return summary


def dry_run():
	"""Phase 1 only, reported and rolled back."""
	savepoint = "tafsili_dry_run"
	frappe.db.savepoint(savepoint)
	try:
		return {
			"rules": _migrate_rules(),
			"postings": _migrate_postings(),
			"checks": (_verify_rules(), _verify_postings()),
		}
	finally:
		frappe.db.rollback(save_point=savepoint)


def _refuse_unsupported_data():
	"""Documents other than Journal Entries have no Tafsili screen yet: do not lose their values."""
	for table, column in (
		("Sales Invoice", "receivable_tafsili_allocation"),
		("Sales Invoice Item", "tafsili_allocation"),
		("Sales Taxes and Charges", "tafsili_allocation"),
	):
		if frappe.db.has_column(table, column) and frappe.db.sql(
			f"select 1 from `tab{table}` where `{column}` is not null and `{column}` != '' limit 1"  # nosec B608
		):
			frappe.throw(_("{0} rows carry Tafsili allocations; port them before migrating.").format(table))
	other = frappe.db.sql(
		"""select voucher_type, count(*) from `tabGL Entry` where tafsili_allocation is not null
		and tafsili_allocation != '' and voucher_type != 'Journal Entry' group by voucher_type"""
	)
	if other:
		frappe.throw(
			_("GL entries of {0} carry Tafsili allocations; port those vouchers before migrating.").format(
				other
			)
		)


# --- Phase 1: the data ----------------------------------------------------------------------


def _migrate_rules():
	by_account = defaultdict(list)
	for row in frappe.db.sql(
		"""select parent, layer_number, mandatory, restriction_type, tafsili_group, tafsili_leaf
		from `tabTafsili Layer Rule` where parenttype = 'Account' and parentfield = 'tafsili_layer_rules'
		order by parent, idx""",
		as_dict=True,
	):
		by_account[row.parent].append(row)
	for account, old in by_account.items():
		layer_rows, target_rows, leaf_rows = rules_to_tables(old)
		for fieldname, doctype in CHILD_TABLES:
			converted = {
				"tafsili_layers": layer_rows,
				"tafsili_targets": target_rows,
				"tafsili_leaves": leaf_rows,
			}[fieldname]
			for index, row in enumerate(converted, 1):
				frappe.get_doc(
					{
						"doctype": doctype,
						"name": frappe.generate_hash(length=10),
						"parent": account,
						"parenttype": "Account",
						"parentfield": fieldname,
						"idx": index,
						**row,
					}
				).db_insert()
	return {"accounts": len(by_account)}


def _migrate_postings():
	count_layers = frappe.db.sql(
		"select coalesce(max(layer_number), 0) from `tabTafsili Allocation Detail` where tafsili_leaf is not null"
	)[0][0]
	if int(count_layers) > settings.max_layers():
		frappe.throw(
			_("Allocations use layer {0}, beyond the {1} columns.").format(
				count_layers, settings.max_layers()
			)
		)
	result = {}
	for table in POSTING_TABLES:
		changed = 0
		for layer in range(1, int(count_layers) + 1):
			frappe.db.sql(
				f"""update `tab{table}` posting
				inner join `tabTafsili Allocation Detail` detail
					on detail.parent = posting.tafsili_allocation and detail.parenttype = 'Tafsili Allocation'
					and detail.layer_number = %s and detail.tafsili_leaf is not null and detail.tafsili_leaf != ''
				set posting.`tafsili_{layer}` = detail.tafsili_leaf
				where posting.tafsili_allocation is not null and posting.tafsili_allocation != ''""",  # nosec B608
				layer,
			)
			changed += frappe.db.sql("select row_count()")[0][0]
		result[table] = changed
	return result


def _rule_signature(layer_rows, target_rows, leaf_rows):
	"""Layers as {layer: (mandatory, {group: (scope, frozenset(leaves))})} for comparison."""
	leaves = defaultdict(set)
	for row in leaf_rows:
		leaves[(int(row["layer_number"]), row["tafsili_group"])].add(row["tafsili_leaf"])
	signature = {}
	for layer in layer_rows:
		number = int(layer["layer_number"])
		signature[number] = (
			int(layer["mandatory"] or 0),
			{
				target["tafsili_group"]: (
					target["leaf_scope"],
					frozenset(leaves.get((number, target["tafsili_group"]), ())),
				)
				for target in target_rows
				if int(target["layer_number"]) == number
			},
		)
	return signature


def _verify_rules():
	"""The new tables carry exactly the old rules, account by account."""
	old = defaultdict(list)
	for row in frappe.db.sql(
		"""select parent, layer_number, mandatory, restriction_type, tafsili_group, tafsili_leaf
		from `tabTafsili Layer Rule` where parenttype = 'Account' and parentfield = 'tafsili_layer_rules'""",
		as_dict=True,
	):
		old[row.parent].append(row)
	new_accounts = {
		name
		for name in frappe.get_all(
			"Account Tafsili Layer", filters={"parenttype": "Account"}, pluck="parent", limit_page_length=0
		)
	}
	if new_accounts != set(old):
		frappe.throw(_("The accounts with Tafsili layers differ from the old rules."))
	for account, rows in old.items():
		expected = _rule_signature(*rules_to_tables(rows))
		loaded = rules.load_layers("Account", account)
		actual = {
			number: (
				int(layer.mandatory),
				{group: (target.scope, target.leaves) for group, target in layer.targets.items()},
			)
			for number, layer in loaded.items()
		}
		if expected != actual:
			frappe.throw(_("The Tafsili layers of {0} differ from the old rules.").format(account))
		# Every leaf the old rules accepted is accepted now.
		for row in rows:
			if row.restriction_type == "Specific Leaf":
				if not loaded[int(row.layer_number)].allows(row.tafsili_group, row.tafsili_leaf):
					frappe.throw(
						_("Account {0}: a leaf of the old rules is no longer accepted.").format(account)
					)
	return {"accounts_checked": len(old)}


def _totals(rows):
	totals = defaultdict(lambda: [Decimal(0), Decimal(0), 0])
	for key, debit, credit in rows:
		entry = totals[key]
		entry[0] += Decimal(str(debit or 0))
		entry[1] += Decimal(str(credit or 0))
		entry[2] += 1
	return {key: tuple(value) for key, value in totals.items()}


def _verify_postings():
	"""Per account and layer, the amounts that carried a leaf before carry it now."""
	layers = int(
		frappe.db.sql(
			"select coalesce(max(layer_number), 0) from `tabTafsili Allocation Detail` where tafsili_leaf is not null"
		)[0][0]
	)
	checked = {}
	for table, amounts in (("GL Entry", ("debit", "credit")), ("Journal Entry Account", ("debit", "credit"))):
		for layer in range(1, layers + 1):
			before = _totals(
				frappe.db.sql(
					f"""select concat(posting.account, '|', detail.tafsili_leaf), posting.{amounts[0]}, posting.{amounts[1]}
				from `tab{table}` posting
				inner join `tabTafsili Allocation Detail` detail
					on detail.parent = posting.tafsili_allocation and detail.parenttype = 'Tafsili Allocation'
					and detail.layer_number = {layer} and detail.tafsili_leaf is not null and detail.tafsili_leaf != ''
				where posting.tafsili_allocation is not null and posting.tafsili_allocation != ''""",  # nosec B608
				)
			)
			after = _totals(
				frappe.db.sql(
					f"""select concat(account, '|', `tafsili_{layer}`), {amounts[0]}, {amounts[1]} from `tab{table}`
				where `tafsili_{layer}` is not null and `tafsili_{layer}` != ''""",  # nosec B608
				)
			)
			if before != after:
				frappe.throw(_("{0}: layer {1} differs after the move.").format(table, layer))
			checked[f"{table}.{layer}"] = len(before)
	unfilled = frappe.db.sql(
		"""select count(*) from `tabGL Entry` where tafsili_allocation is not null and tafsili_allocation != ''
		and coalesce(tafsili_1, '') = '' and coalesce(tafsili_2, '') = '' and coalesce(tafsili_3, '') = ''
		and coalesce(tafsili_4, '') = ''"""
	)[0][0]
	# An allocation whose layers were all empty (a selection of nothing) carries no leaf; it is fine.
	empty_allocations = frappe.db.sql(
		"""select count(*) from `tabGL Entry` gle where gle.tafsili_allocation is not null and gle.tafsili_allocation != ''
		and not exists (select 1 from `tabTafsili Allocation Detail` d where d.parent = gle.tafsili_allocation
			and d.tafsili_leaf is not null and d.tafsili_leaf != '')"""
	)[0][0]
	if unfilled != empty_allocations:
		frappe.throw(
			_("{0} GL entries lost their Tafsili accounts in the move.").format(unfilled - empty_allocations)
		)
	return checked


# --- Phase 2: removing the allocation machinery ------------------------------------------------


def remove_old_model():
	"""Delete the Accounting Dimension, the old custom fields, their columns and the old tables."""
	removed = {"custom_fields": 0, "columns": 0, "tables": 0}
	doctypes = set(frappe.get_all("Custom Field", filters={"fieldname": "tafsili_allocation"}, pluck="dt"))
	_remove_dimension()
	for doctype, fieldnames in OLD_CUSTOM_FIELDS.items():
		for fieldname in fieldnames:
			removed["custom_fields"] += _delete_custom_field(doctype, fieldname)
	# The dimension's fields were deleted with it; the columns stay until dropped here.
	columns = {doctype: {"tafsili_allocation"} for doctype in doctypes}
	for doctype, fieldnames in OLD_CUSTOM_FIELDS.items():
		columns.setdefault(doctype, set()).update(fieldnames)
	for doctype, fieldnames in STALE_COLUMNS.items():
		columns.setdefault(doctype, set()).update(fieldnames)
	for doctype, fieldnames in columns.items():
		removed["columns"] += _drop_columns(doctype, fieldnames)
	for name in OLD_TABLES:
		frappe.db.sql_ddl(f"drop table if exists `tab{name}`")
		removed["tables"] += 1
	for name in OLD_TABLES:
		if frappe.db.exists("DocType", name):
			frappe.db.delete("DocType", {"name": name})
	removed["user_settings"] = clear_user_settings()
	for doctype in {*doctypes, *OLD_CUSTOM_FIELDS, "Account"}:
		frappe.clear_cache(doctype=doctype)
	frappe.clear_cache()
	return removed


def _remove_dimension():
	from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import delete_accounting_dimension

	name = frappe.db.get_value("Accounting Dimension", {"document_type": "Tafsili Allocation"})
	if not name:
		return
	dimension = frappe.get_doc("Accounting Dimension", name)
	frappe.db.delete("Accounting Dimension Detail", {"parenttype": "Accounting Dimension", "parent": name})
	# What the dimension's own deletion does (its custom fields and the budget option), without
	# queueing it a second time.
	delete_accounting_dimension(
		doc=frappe._dict(fieldname=dimension.fieldname, document_type=dimension.document_type)
	)
	frappe.db.delete("Accounting Dimension", {"name": name})
	frappe.db.commit()


def _delete_custom_field(doctype, fieldname):
	name = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": fieldname})
	if not name:
		return 0
	frappe.db.delete("Custom Field", {"name": name})
	frappe.db.delete("Property Setter", {"doc_type": doctype, "field_name": fieldname})
	return 1


def _drop_columns(doctype, fieldnames):
	dropped = 0
	if not frappe.db.table_exists(doctype):
		return 0
	for fieldname in sorted(fieldnames):
		if frappe.db.has_column(doctype, fieldname):
			frappe.db.sql_ddl(f"alter table `tab{doctype}` drop column `{fieldname}`")
			dropped += 1
	return dropped


def clear_user_settings():
	"""Forget list settings that name fields or doctypes of the old model.

	A saved list sort or column such as ``Tafsili Leaf.full_code`` makes the list refuse to open
	once the field is gone.
	"""
	gone = ("full_code", "group_code", "tafsili_allocation", "tafsili_layer_rules")
	count = 0
	for user, doctype, data in frappe.db.sql(
		"select user, doctype, data from `__UserSettings` where doctype like 'Tafsili%%' or doctype = 'Account'"
	):
		if doctype in OLD_TABLES or (
			doctype.startswith("Tafsili") and any(name in (data or "") for name in gone)
		):
			frappe.db.sql("delete from `__UserSettings` where user = %s and doctype = %s", (user, doctype))
			count += 1
	return count
