import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint, now_datetime


ROOT_TYPES = {
	"1": "Asset",
	"2": "Liability",
	"3": "Equity",
	"4": "Income",
	"5": "Expense",
	"6": "Expense",
	"8": "Expense",
	"9": "Memorandum",
}

CURRENCY_BY_SOURCE_NAME = {
	"ریال": "IRR",
	"دلار آمریکا": "USD",
	"یورو": "EUR",
	"پوند": "GBP",
}


@frappe.whitelist()
def import_masters(batch_name):
	batch = frappe.get_doc("Accounting Import Batch", batch_name)
	batch.check_permission("write")
	_validate_execution_request(batch)
	records = _load_records(batch.name)
	_preflight(batch, records)

	frappe.db.savepoint("accounting_import_masters")
	batch.db_set({"status": "Importing", "started_at": now_datetime(), "error_log": None})
	try:
		company = _create_company(batch)
		_create_reference_masters(batch, records)
		group_map = _create_account_groups(batch, records["Account Group"])
		account_map = _create_accounts(batch, records["Account"], group_map)
		tafsili_group_map = _create_tafsili_groups(batch, records["Tafsili Group"])
		tafsili_leaf_map = _create_tafsili_leaves(
			batch, records["Tafsili Leaf"], tafsili_group_map
		)
		_apply_tafsili_rules(
			batch,
			records["Account Tafsili Rule"],
			account_map,
			tafsili_group_map,
			tafsili_leaf_map,
		)
		batch.db_set(
			{
				"target_company": company.name,
				"status": "Masters Imported",
				"completed_at": now_datetime(),
			}
		)
	except Exception:
		frappe.db.rollback(save_point="accounting_import_masters")
		batch.db_set({"status": "Failed", "completed_at": now_datetime(), "error_log": frappe.get_traceback()})
		raise

	return {
		"batch": batch.name,
		"status": "Masters Imported",
		"company": company.name,
		"account_groups": len(group_map),
		"accounts": len(account_map),
		"tafsili_groups": len(tafsili_group_map),
		"tafsili_leaves": len(tafsili_leaf_map),
		"tafsili_rules": len(records["Account Tafsili Rule"]),
	}


def complete_reference_masters(batch_name):
	"""Complete reference masters for a batch whose accounting masters already exist."""
	batch = frappe.get_doc("Accounting Import Batch", batch_name)
	if batch.status != "Masters Imported" or not batch.target_company:
		frappe.throw(_("The batch must have imported accounting masters first."))
	records = _load_records(batch.name)
	_create_reference_masters(batch, records)
	return {
		"departments": len(records["Department"]),
		"units": len(records["Unit"]),
		"currencies": len(records["Currency"]),
	}


def _validate_execution_request(batch):
	if batch.status != "Validated":
		frappe.throw(_("Only a validated batch can import master data."))
	if cint(batch.dry_run):
		frappe.throw(_("Disable Dry Run and save the batch before importing master data."))
	for fieldname, label in (
		("target_company_name", _("Target Company Name")),
		("target_company_abbr", _("Target Company Abbreviation")),
		("target_country", _("Target Country")),
		("target_currency", _("Target Currency")),
	):
		if not batch.get(fieldname):
			frappe.throw(_("{0} is required.").format(label))
	if batch.source_company_name != batch.target_company_name:
		frappe.throw(_("The source and target company names must match for this import."))
	if frappe.db.exists("Company", batch.target_company_name):
		frappe.throw(_("Target Company already exists. This batch cannot overwrite it."))


def _load_records(batch_name):
	grouped = defaultdict(list)
	for row in frappe.get_all(
		"Accounting Import Record",
		filters={"import_batch": batch_name},
		fields=["name", "record_type", "source_key", "parent_source_key", "source_code", "payload_json"],
		order_by="sequence asc",
	):
		row.payload = json.loads(row.payload_json)
		grouped[row.record_type].append(row)
	return grouped


def _preflight(batch, records):
	root_codes = {row.source_code for row in records["Account Group"] if not row.parent_source_key}
	unknown_roots = root_codes - set(ROOT_TYPES)
	if unknown_roots:
		frappe.throw(_("No ERPNext root type mapping exists for source roots: {0}").format(", ".join(sorted(unknown_roots))))

	group_codes = {_logical_code(row.source_code) for row in records["Account Group"]}
	for account in records["Account"]:
		if _logical_code(account.payload.get("PCode")) not in group_codes:
			frappe.throw(_("Account {0} references an unknown account group.").format(account.source_key))

	tafsili_group_codes = {row.payload.get("canonical_code") for row in records["Tafsili Group"]}
	tafsili_leaf_keys = {row.source_key for row in records["Tafsili Leaf"]}
	for leaf in records["Tafsili Leaf"]:
		if leaf.payload.get("PCode") not in tafsili_group_codes:
			frappe.throw(_("Tafsili leaf {0} references an unknown group.").format(leaf.source_key))
	for rule in records["Account Tafsili Rule"]:
		if rule.payload.get("DetCode") and rule.payload.get("DetCode") not in tafsili_group_codes:
			frappe.throw(_("Tafsili rule {0} references an unknown group.").format(rule.source_key))
		if rule.payload.get("DetKey") and rule.payload.get("DetKey") not in tafsili_leaf_keys:
			frappe.throw(_("Tafsili rule {0} references an unknown leaf.").format(rule.source_key))


def _create_company(batch):
	previous = getattr(frappe.local.flags, "ignore_chart_of_accounts", False)
	frappe.local.flags.ignore_chart_of_accounts = True
	try:
		return frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": batch.target_company_name,
				"abbr": batch.target_company_abbr,
				"country": batch.target_country,
				"default_currency": batch.target_currency,
			}
		).insert()
	finally:
		frappe.local.flags.ignore_chart_of_accounts = previous


def _create_reference_masters(batch, records):
	department_root = frappe.db.get_value(
		"Department", {"company": batch.target_company_name, "is_group": 1}, "name"
	)
	for row in records["Department"]:
		department_name = row.payload.get("Name")
		existing = frappe.db.get_value(
			"Department",
			{"company": batch.target_company_name, "department_name": department_name},
			"name",
		)
		if existing:
			_mark_reused(row, "Department", existing)
			continue
		doc = frappe.get_doc(
			{
				"doctype": "Department",
				"department_name": department_name,
				"company": batch.target_company_name,
				"parent_department": department_root,
			}
		).insert()
		_mark_created(row, "Department", doc.name)

	for row in records["Unit"]:
		uom_name = row.payload.get("Name")
		existing = frappe.db.exists("UOM", uom_name)
		if existing:
			_mark_reused(row, "UOM", existing)
			continue
		doc = frappe.get_doc(
			{
				"doctype": "UOM",
				"uom_name": uom_name,
				"must_be_whole_number": not cint(row.payload.get("Frac")),
			}
		).insert()
		_mark_created(row, "UOM", doc.name)

	for row in records["Currency"]:
		currency = CURRENCY_BY_SOURCE_NAME.get(row.payload.get("Name"))
		if not currency or not frappe.db.exists("Currency", currency):
			frappe.throw(_("No ERPNext currency mapping exists for source currency {0}.").format(row.payload.get("Name")))
		frappe.db.set_value("Currency", currency, "enabled", 1, update_modified=False)
		_mark_reused(row, "Currency", currency)


def _create_account_groups(batch, records):
	result = {}
	for row in records:
		parent = result.get(row.parent_source_key)
		if _is_memorandum_code(row.source_code):
			doctype = "Memorandum Account"
			values = {
				"doctype": doctype,
				"account_name": row.payload.get("Name"),
				"account_code": _group_account_number(row.payload.get("path_parts") or []),
				"company": batch.target_company_name,
				"parent_memorandum_account": parent,
				"is_group": 1,
			}
		else:
			doctype = "Account"
			values = {
				"doctype": doctype,
				"account_name": row.payload.get("Name"),
				"account_number": _group_account_number(row.payload.get("path_parts") or []),
				"company": batch.target_company_name,
				"parent_account": parent,
				"is_group": 1,
				"root_type": ROOT_TYPES.get(row.source_code) if not parent else None,
			}
		doc = frappe.get_doc(values).insert(ignore_mandatory=doctype == "Account" and not bool(parent))
		result[row.source_key] = doc.name
		_mark_created(row, doctype, doc.name)
	return result


def _create_accounts(batch, records, group_map):
	groups_by_code = {
		_logical_code(record.source_code): group_map[record.source_key]
		for record in _records_for_batch(batch.name, "Account Group")
	}
	result = {}
	for row in records:
		parent = groups_by_code[_logical_code(row.payload.get("PCode"))]
		if _is_memorandum_code(row.source_code):
			doctype = "Memorandum Account"
			values = {
				"doctype": doctype,
				"account_name": row.payload.get("Name"),
				"account_code": row.source_code,
				"company": batch.target_company_name,
				"parent_memorandum_account": parent,
				"is_group": 0,
			}
		else:
			doctype = "Account"
			values = {
				"doctype": doctype,
				"account_name": row.payload.get("Name"),
				"account_number": row.source_code,
				"company": batch.target_company_name,
				"parent_account": parent,
				"is_group": 0,
			}
		doc = frappe.get_doc(values).insert()
		result[row.source_key] = doc.name
		_mark_created(row, doctype, doc.name)
	return result


def _create_tafsili_groups(batch, records):
	result = {}
	for row in records:
		doc = frappe.get_doc(
			{
				"doctype": "Tafsili Group",
				"company": batch.target_company_name,
				"group_code": row.payload.get("canonical_code"),
				"group_title": row.payload.get("Name"),
			}
		).insert()
		result[row.payload.get("canonical_code")] = doc.name
		_mark_created(row, "Tafsili Group", doc.name)
	return result


def _create_tafsili_leaves(batch, records, group_map):
	result = {}
	for row in records:
		doc = frappe.get_doc(
			{
				"doctype": "Tafsili Leaf",
				"company": batch.target_company_name,
				"tafsili_group": group_map[row.payload.get("PCode")],
				"leaf_code": row.payload.get("Num"),
				"leaf_title": row.payload.get("Name"),
			}
		).insert()
		result[row.source_key] = doc.name
		_mark_created(row, "Tafsili Leaf", doc.name)
	return result


def _apply_tafsili_rules(batch, records, account_map, group_map, leaf_map):
	by_account = defaultdict(list)
	for row in records:
		by_account[row.parent_source_key].append(row)
	for account_key, rule_records in by_account.items():
		account_doctype = "Memorandum Account" if _is_memorandum_code(
			frappe.db.get_value("Accounting Import Record", {"import_batch": batch.name, "record_type": "Account", "source_key": account_key}, "source_code")
		) else "Account"
		account = frappe.get_doc(account_doctype, account_map[account_key])
		for row in rule_records:
			if row.payload.get("redundant"):
				continue
			leaf_name = leaf_map.get(row.payload.get("DetKey"))
			group_code = row.payload.get("DetCode")
			if leaf_name:
				group_name = frappe.db.get_value("Tafsili Leaf", leaf_name, "tafsili_group")
			else:
				group_name = group_map[group_code]
			account.append(
				"tafsili_layer_rules",
				{
					"layer_number": cint(row.payload.get("Level") or 1),
					"mandatory": cint(row.payload.get("mandatory", True)),
					"restriction_type": row.payload.get("restriction_type"),
					"tafsili_group": group_name,
					"tafsili_leaf": leaf_name,
				},
			)
		account.save()
		for row in rule_records:
			if row.payload.get("redundant"):
				_mark_skipped(row, "Subsumed by an entire-group rule in the same layer.")
			else:
				_mark_created(row, account_doctype, account.name)


def _is_memorandum_code(code):
	return str(code or "").split("/")[0] == "9" or str(code or "").startswith("9")


def _records_for_batch(batch_name, record_type):
	rows = frappe.get_all(
		"Accounting Import Record",
		filters={"import_batch": batch_name, "record_type": record_type},
		fields=["name", "source_key", "source_code", "payload_json"],
		order_by="sequence asc",
	)
	for row in rows:
		row.payload = json.loads(row.payload_json)
	return rows


def _mark_created(record, target_doctype, target_name):
	frappe.db.set_value(
		"Accounting Import Record",
		record.name,
		{
			"target_doctype": target_doctype,
			"target_name": target_name,
			"import_status": "Created",
			"imported_at": now_datetime(),
		},
		update_modified=False,
	)


def _mark_skipped(record, message):
	frappe.db.set_value(
		"Accounting Import Record",
		record.name,
		{
			"validation_status": "Warning",
			"validation_messages": message,
			"import_status": "Skipped",
			"imported_at": now_datetime(),
		},
		update_modified=False,
	)


def _mark_reused(record, target_doctype, target_name):
	frappe.db.set_value(
		"Accounting Import Record",
		record.name,
		{
			"target_doctype": target_doctype,
			"target_name": target_name,
			"import_status": "Reused",
			"imported_at": now_datetime(),
		},
		update_modified=False,
	)


def _logical_code(value):
	return "".join(str(int(part)) if part.isdigit() else part for part in (value or "").split("/"))


def _group_account_number(path_parts):
	return "".join(part if index < 3 else part.zfill(2) for index, part in enumerate(path_parts))
