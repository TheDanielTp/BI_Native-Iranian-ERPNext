"""One-time, guarded conversion of imported Nosa memorandum accounts and postings."""

import hashlib
import json
from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _

from rahparvaz.accounting_import.vouchers import reconcile_batch
from rahparvaz.tafsili.api import get_or_create_memorandum_allocation


def preview(batch_name):
	"""Read-only preflight; no records are changed."""
	batch = frappe.get_doc("Accounting Import Batch", batch_name)
	records = _records(batch_name)
	memo_groups = [row for row in records["Account Group"] if _is_memorandum(row.source_code)]
	memo_accounts = [row for row in records["Account"] if _is_memorandum(row.source_code)]
	memo_keys = {row.source_key for row in memo_accounts}
	old_accounts = {row.source_key: row.target_name for row in records["Account"]}
	lines = [row for row in records["Voucher Line"] if row.payload.get("Acc") in memo_keys]
	by_voucher = defaultdict(list)
	for row in records["Voucher Line"]:
		by_voucher[row.parent_source_key].append(row)
	affected_keys = {row.parent_source_key for row in lines}
	mixed = 0
	for key in affected_keys:
		memo = [row for row in by_voucher[key] if row.payload.get("Acc") in memo_keys]
		ordinary = [row for row in by_voucher[key] if row.payload.get("Acc") not in memo_keys]
		if ordinary:
			mixed += 1
		if _totals(memo)[0] != _totals(memo)[1] or _totals(ordinary)[0] != _totals(ordinary)[1]:
			frappe.throw(_("Voucher {0} cannot be split into balanced ledgers.").format(key))
		voucher = next(row for row in records["Voucher"] if row.source_key == key)
		if voucher.target_doctype != "Journal Entry" or not frappe.db.exists(
			"Journal Entry", {"name": voucher.target_name, "docstatus": 1, "accounting_import_batch": batch_name}
		):
			frappe.throw(_("Voucher {0} is not a submitted imported Journal Entry.").format(key))
		journal_rows = frappe.get_all(
			"Journal Entry Account", filters={"parent": voucher.target_name},
			fields=["accounting_import_source_line_key", "account", "debit_in_account_currency", "credit_in_account_currency"],
		)
		journal_by_line = {row.accounting_import_source_line_key: row for row in journal_rows}
		if len(journal_by_line) != len(journal_rows) or set(journal_by_line) != {
			row.source_key for row in by_voucher[key]
		}:
			frappe.throw(_("Voucher {0} was changed after import; migration stopped.").format(key))
		for line in by_voucher[key]:
			posted = journal_by_line[line.source_key]
			if (
				posted.account != old_accounts[line.payload["Acc"]]
				or Decimal(str(posted.debit_in_account_currency or 0)) != Decimal(line.payload.get("debit") or "0")
				or Decimal(str(posted.credit_in_account_currency or 0)) != Decimal(line.payload.get("credit") or "0")
			):
				frappe.throw(_("Voucher {0} amounts or accounts differ from the staged source; migration stopped.").format(key))
	if not memo_groups or not memo_accounts or not lines:
		frappe.throw(_("This batch contains no imported memorandum accounts and postings."))
	if batch.status != "Completed":
		frappe.throw(_("Only a completed accounting import batch can be migrated."))
	return {
		"company": batch.target_company,
		"group_count": len(memo_groups),
		"account_count": len(memo_accounts),
		"voucher_count": len(affected_keys),
		"mixed_voucher_count": mixed,
		"line_count": len(lines),
		"debit": str(_totals(lines)[0]),
		"credit": str(_totals(lines)[1]),
	}


def migrate(batch_name):
	"""Run after a verified database backup. The whole batch is one transaction."""
	result = preview(batch_name)
	records = _records(batch_name)
	groups = [row for row in records["Account Group"] if _is_memorandum(row.source_code)]
	accounts = [row for row in records["Account"] if _is_memorandum(row.source_code)]
	memo_keys = {row.source_key for row in accounts}
	old_account_names = {row.source_key: row.target_name for row in groups + accounts}
	parent_by_old_name = {row.target_name: row.source_key for row in groups}
	memo_names = {}
	frappe.db.savepoint("migrate_memorandum_ledger")
	try:
		for row in groups + accounts:
			old = frappe.get_doc("Account", row.target_name)
			parent_key = row.parent_source_key if row.record_type == "Account Group" else parent_by_old_name.get(old.parent_account)
			memo = frappe.get_doc({
				"doctype": "Memorandum Account",
				"company": result["company"],
				"account_code": old.account_number,
				"account_name": old.account_name,
				"parent_memorandum_account": memo_names.get(parent_key),
				"is_group": old.is_group,
				"source_account": old.name,
			})
			for rule in frappe.get_all(
				"Tafsili Layer Rule",
				filters={"parenttype": "Account", "parent": old.name},
				fields=["layer_number", "mandatory", "restriction_type", "tafsili_group", "tafsili_leaf"],
				order_by="idx",
			):
				memo.append("tafsili_layer_rules", rule)
			memo.insert()
			memo_names[row.source_key] = memo.name

		lines_by_voucher = defaultdict(list)
		for row in records["Voucher Line"]:
			lines_by_voucher[row.parent_source_key].append(row)
		affected = {
			row.parent_source_key for row in records["Voucher Line"]
			if row.payload.get("Acc") in memo_keys
		}
		for voucher in records["Voucher"]:
			if voucher.source_key not in affected:
				continue
			old_journal = frappe.get_doc("Journal Entry", voucher.target_name)
			old_journal.cancel()
			ordinary_rows = [
				row for row in lines_by_voucher[voucher.source_key]
				if row.payload.get("Acc") not in memo_keys
			]
			new_journal = None
			if ordinary_rows:
				new_journal = frappe.copy_doc(old_journal)
				new_journal.name = None
				new_journal.docstatus = 0
				new_journal.amended_from = old_journal.name
				new_journal.accounting_import_fingerprint = hashlib.sha256(
					f"{batch_name}\x1fVoucher\x1f{voucher.source_key}\x1ffinancial".encode()
				).hexdigest()
				new_journal.set("accounts", [])
				ordinary_keys = {row.source_key for row in ordinary_rows}
				for old_row in old_journal.accounts:
					if old_row.accounting_import_source_line_key in ordinary_keys:
						new_row = old_row.as_dict()
						for field in ("name", "parent", "parenttype", "parentfield", "idx", "docstatus", "creation", "modified", "modified_by", "owner"):
							new_row.pop(field, None)
						new_journal.append("accounts", new_row)
				new_journal.insert()
				new_journal.submit()

			memo = frappe.get_doc({
				"doctype": "Memorandum Voucher",
				"company": result["company"],
				"posting_date": old_journal.posting_date,
				"title": old_journal.title or old_journal.user_remark or voucher.source_key,
				"source_journal_entry": new_journal.name if new_journal else None,
				"source_voucher_number": old_journal.accounting_import_voucher_number,
				"source_voucher_key": voucher.source_key,
				"source_kind": old_journal.accounting_import_source_kind,
				"import_batch": batch_name,
			})
			for old_row in old_journal.accounts:
				line_key = old_row.accounting_import_source_line_key
				line = next((row for row in lines_by_voucher[voucher.source_key] if row.source_key == line_key), None)
				if not line or line.payload.get("Acc") not in memo_keys:
					continue
				account = memo_names[line.payload["Acc"]]
				selection = {}
				if old_row.tafsili_allocation:
					old_allocation = frappe.get_doc("Tafsili Allocation", old_row.tafsili_allocation)
					selection = {detail.layer_number: detail.tafsili_leaf for detail in old_allocation.details if detail.tafsili_leaf}
				allocation = get_or_create_memorandum_allocation(result["company"], account, selection)["name"]
				memo.append("lines", {
					"memorandum_account": account,
					"debit": old_row.debit_in_account_currency,
					"credit": old_row.credit_in_account_currency,
					"tafsili_allocation": allocation,
					"remark": old_row.user_remark,
					"source_line_key": line_key,
				})
			memo.insert()
			memo.submit()
			primary = new_journal or memo
			frappe.db.set_value(
				"Accounting Import Record", voucher.name,
				{"target_doctype": primary.doctype, "target_name": primary.name}, update_modified=False,
			)
			for row in lines_by_voucher[voucher.source_key]:
				target = memo if row.payload.get("Acc") in memo_keys else new_journal
				frappe.db.set_value(
					"Accounting Import Record", row.name,
					{"target_doctype": target.doctype, "target_name": target.name}, update_modified=False,
				)
		for old_name in {old_account_names[row.source_key] for row in accounts}:
			frappe.db.set_value("Account", old_name, "disabled", 1, update_modified=False)
		for row in groups + accounts:
			frappe.db.set_value(
				"Accounting Import Record", row.name,
				{"target_doctype": "Memorandum Account", "target_name": memo_names[row.source_key]},
				update_modified=False,
			)
		reconciliation = reconcile_batch(batch_name)
		if reconciliation["errors"]:
			frappe.throw(_("Memorandum migration reconciliation failed: {0}").format(", ".join(reconciliation["errors"])))
	except Exception:
		frappe.db.rollback(save_point="migrate_memorandum_ledger")
		raise
	return {**result, "reconciliation": reconciliation}


def verify(batch_name):
	"""Read-only post-migration checks, including the report visible to users."""
	from rahparvaz.rah_parvaz.report.memorandum_ledger.memorandum_ledger import execute

	batch = frappe.get_doc("Accounting Import Batch", batch_name)
	records = _records(batch_name)
	memo_accounts = [row for row in records["Account"] if _is_memorandum(row.source_code)]
	memo_keys = {row.source_key for row in memo_accounts}
	expected_lines = sum(row.payload.get("Acc") in memo_keys for row in records["Voucher Line"])
	old_names = [frappe.db.get_value("Memorandum Account", row.target_name, "source_account") for row in memo_accounts]
	active_old_gl = frappe.db.count(
		"GL Entry", {"company": batch.target_company, "account": ["in", old_names], "is_cancelled": 0}
	)
	from_date = min(row.payload["posting_date"] for row in records["Voucher"])
	to_date = max(row.payload["posting_date"] for row in records["Voucher"])
	columns, rows = execute({"company": batch.target_company, "from_date": from_date, "to_date": to_date})
	result = {
		"active_gl_lines_on_former_memorandum_accounts": active_old_gl,
		"ledger_report_rows": len(rows),
		"ledger_report_columns": len(columns),
		"ledger_debit": str(sum((Decimal(str(row.debit or 0)) for row in rows), Decimal("0"))),
		"ledger_credit": str(sum((Decimal(str(row.credit or 0)) for row in rows), Decimal("0"))),
		"reconciliation_errors": reconcile_batch(batch_name)["errors"],
	}
	if active_old_gl or len(rows) != expected_lines or result["reconciliation_errors"]:
		frappe.throw(_("Post-migration memorandum ledger verification failed."))
	return result


def smoke_test_voucher(batch_name):
	"""Submit a representative new memorandum voucher, then roll it back."""
	batch = frappe.get_doc("Accounting Import Batch", batch_name)
	name = frappe.db.get_value(
		"Memorandum Voucher", {"import_batch": batch_name, "docstatus": 1}, "name"
	)
	if not name:
		frappe.throw(_("No submitted memorandum voucher is available for testing."))
	source = frappe.get_doc("Memorandum Voucher", name)
	frappe.db.savepoint("memorandum_voucher_smoke_test")
	try:
		doc = frappe.get_doc({
			"doctype": "Memorandum Voucher",
			"company": batch.target_company,
			"posting_date": source.posting_date,
			"title": "Memorandum validation smoke test",
		})
		for row in source.lines:
			doc.append("lines", {
				"memorandum_account": row.memorandum_account,
				"debit": row.debit,
				"credit": row.credit,
				"tafsili_allocation": row.tafsili_allocation,
			})
		doc.insert()
		doc.submit()
		return {"submitted": doc.docstatus == 1, "lines": len(doc.lines), "balanced": doc.total_debit == doc.total_credit}
	finally:
		frappe.db.rollback(save_point="memorandum_voucher_smoke_test")


def _records(batch_name):
	by_type = defaultdict(list)
	for row in frappe.get_all(
		"Accounting Import Record", filters={"import_batch": batch_name},
		fields=["name", "record_type", "source_key", "parent_source_key", "source_code", "payload_json", "target_doctype", "target_name"],
		order_by="sequence asc",
	):
		row.payload = json.loads(row.payload_json)
		by_type[row.record_type].append(row)
	return by_type


def _is_memorandum(code):
	return str(code or "").split("/")[0] == "9" or str(code or "").startswith("9")


def _totals(rows):
	return (
		sum((Decimal(row.payload.get("debit") or "0") for row in rows), Decimal("0")),
		sum((Decimal(row.payload.get("credit") or "0") for row in rows), Decimal("0")),
	)
