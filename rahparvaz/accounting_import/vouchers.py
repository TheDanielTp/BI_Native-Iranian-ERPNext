import hashlib
import json
from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import now_datetime

from rahparvaz.accounting.document_kinds import KIND_VOUCHER_TYPES, ensure_voucher_types
from rahparvaz.accounting_import.setup import create_import_custom_fields
from rahparvaz.tafsili.api import get_or_create_allocation, get_or_create_memorandum_allocation


# The source system's voucher kinds, as the kind of document each one is here.
SOURCE_KIND_DOCUMENT_KINDS = {"1": "opening", "2": "closing", "3": "account_closing"}


def voucher_type_for_source_kind(kind):
	"""Journal Entry type for a source voucher kind (ordinary vouchers stay Journal Entry)."""
	return KIND_VOUCHER_TYPES[SOURCE_KIND_DOCUMENT_KINDS.get(kind, "regular")]


@frappe.whitelist()
def import_vouchers(batch_name):
	batch = frappe.get_doc("Accounting Import Batch", batch_name)
	batch.check_permission("write")
	if batch.status not in ("Masters Imported", "Importing", "Failed"):
		frappe.throw(_("The accounting masters must be imported before vouchers."))
	if not batch.target_company or not frappe.db.exists("Company", batch.target_company):
		frappe.throw(_("The target company does not exist."))
	if batch.error_count:
		frappe.throw(_("A batch with validation errors cannot import vouchers."))

	create_import_custom_fields()
	ensure_voucher_types()
	context = _load_context(batch)
	_preflight(batch, context)
	batch.db_set({"status": "Importing", "started_at": now_datetime(), "completed_at": None, "error_log": None})
	frappe.db.commit()

	created = 0
	reused = 0
	for position, voucher_record in enumerate(context["vouchers"], 1):
		if _reuse_existing_voucher(batch, voucher_record, context):
			reused += 1
			continue

		frappe.db.savepoint("accounting_import_voucher")
		try:
			journal_entry = _create_journal_entry(batch, voucher_record, context)
			memorandum_voucher = _create_memorandum_voucher(batch, voucher_record, context, journal_entry)
		except Exception:
			frappe.db.rollback(save_point="accounting_import_voucher")
			_mark_failed(voucher_record, frappe.get_traceback())
			batch.db_set(
				{
					"status": "Failed",
					"completed_at": now_datetime(),
					"error_log": f"Voucher {voucher_record.source_key}\n{frappe.get_traceback()}",
				}
			)
			frappe.db.commit()
			raise

		_mark_voucher_created(
			voucher_record, context["lines_by_voucher"][voucher_record.source_key],
			journal_entry, memorandum_voucher, context["memorandum_keys"],
		)
		created += 1
		if position % 25 == 0:
			frappe.db.commit()

	reconciliation = reconcile_batch(batch.name)
	if reconciliation["errors"]:
		batch.db_set(
			{
				"status": "Failed",
				"completed_at": now_datetime(),
				"error_log": json.dumps(reconciliation, ensure_ascii=False, indent=2, sort_keys=True),
			}
		)
		frappe.db.commit()
		frappe.throw(_("Voucher import reconciliation failed. Review the batch error log."))

	batch.db_set(
		{
			"status": "Completed",
			"completed_at": now_datetime(),
			"error_log": None,
			"analysis_summary": _merge_reconciliation(batch.analysis_summary, reconciliation),
		}
	)
	frappe.db.commit()
	return {"created": created, "reused": reused, "reconciliation": reconciliation}


def validate_sample(batch_name, voucher_source_keys=None):
	"""Submit representative vouchers and roll them back, leaving no accounting data."""
	batch = frappe.get_doc("Accounting Import Batch", batch_name)
	create_import_custom_fields()
	context = _load_context(batch)
	_preflight(batch, context)
	keys = voucher_source_keys or _representative_voucher_keys(context["vouchers"])
	results = []
	for source_key in keys:
		voucher_record = context["voucher_by_key"][str(source_key)]
		frappe.db.savepoint("accounting_import_sample")
		try:
			doc = _create_journal_entry(batch, voucher_record, context)
			memo = _create_memorandum_voucher(batch, voucher_record, context, doc)
			results.append(
				{
					"source_key": source_key,
					"journal_entry": doc.name if doc else None,
					"memorandum_voucher": memo.name if memo else None,
					"lines": (len(doc.accounts) if doc else 0) + (len(memo.lines) if memo else 0),
					"debit": str((doc.total_debit if doc else 0) + (memo.total_debit if memo else 0)),
					"credit": str((doc.total_credit if doc else 0) + (memo.total_credit if memo else 0)),
				}
			)
		finally:
			frappe.db.rollback(save_point="accounting_import_sample")
			context["allocation_cache"].clear()
	return results


def reconcile_batch(batch_name):
	batch = frappe.get_doc("Accounting Import Batch", batch_name)
	scale = Decimal(str(batch.get("source_amount_scale") or 1))
	context = _load_context(batch)
	voucher_rows = context["vouchers"]
	line_rows = [row for rows in context["lines_by_voucher"].values() for row in rows]
	memo_keys = context["memorandum_keys"]
	financial_lines = [row for row in line_rows if row.payload.get("Acc") not in memo_keys]
	memorandum_lines = [row for row in line_rows if row.payload.get("Acc") in memo_keys]
	def totals(rows):
		return (
			sum((Decimal(row.payload.get("debit") or "0") for row in rows), Decimal("0")),
			sum((Decimal(row.payload.get("credit") or "0") for row in rows), Decimal("0")),
		)
	source_debit, source_credit = totals(line_rows)
	financial_debit, financial_credit = totals(financial_lines)
	memorandum_debit, memorandum_credit = totals(memorandum_lines)
	source_tafsili_lines = sum(bool(row.payload.get("tafsili_keys")) for row in line_rows)
	financial_vouchers = sum(
		any(row.payload.get("Acc") not in memo_keys for row in context["lines_by_voucher"][voucher.source_key])
		for voucher in voucher_rows
	)
	memorandum_vouchers = sum(
		any(row.payload.get("Acc") in memo_keys for row in context["lines_by_voucher"][voucher.source_key])
		for voucher in voucher_rows
	)

	je_totals = frappe.db.sql(
		"""select count(*), coalesce(sum(total_debit), 0), coalesce(sum(total_credit), 0)
		from `tabJournal Entry`
		where accounting_import_batch = %s and docstatus = 1""",
		batch.name,
	)[0]
	je_line_count, je_tafsili_lines = frappe.db.sql(
		"""select count(*), sum(case when coalesce(jea.tafsili_allocation, '') != '' then 1 else 0 end)
		from `tabJournal Entry Account` jea
		inner join `tabJournal Entry` je on je.name = jea.parent
		where je.accounting_import_batch = %s and je.docstatus = 1""",
		batch.name,
	)[0]
	gl_totals = frappe.db.sql(
		"""select coalesce(sum(gle.debit), 0), coalesce(sum(gle.credit), 0)
		from `tabGL Entry` gle
		inner join `tabJournal Entry` je on je.name = gle.voucher_no
		where je.accounting_import_batch = %s
		  and je.docstatus = 1
		  and gle.voucher_type = 'Journal Entry'
		  and gle.is_cancelled = 0""",
		batch.name,
	)[0]
	memo_totals = frappe.db.sql(
		"""select count(*), coalesce(sum(total_debit), 0), coalesce(sum(total_credit), 0)
		from `tabMemorandum Voucher` where import_batch = %s and docstatus = 1""",
		batch.name,
	)[0]
	memo_line_count, memo_tafsili_lines = frappe.db.sql(
		"""select count(*), coalesce(sum(case when coalesce(mvl.tafsili_allocation, '') != '' then 1 else 0 end), 0)
		from `tabMemorandum Voucher Line` mvl
		inner join `tabMemorandum Voucher` mv on mv.name = mvl.parent
		where mv.import_batch = %s and mv.docstatus = 1""",
		batch.name,
	)[0]

	checks = {
		"source_amount_scale": str(scale),
		"source_vouchers": len(voucher_rows),
		"source_financial_vouchers": financial_vouchers,
		"source_memorandum_vouchers": memorandum_vouchers,
		"submitted_journal_entries": int(je_totals[0]),
		"submitted_memorandum_vouchers": int(memo_totals[0]),
		"source_lines": len(line_rows),
		"journal_entry_lines": je_line_count,
		"memorandum_voucher_lines": memo_line_count,
		"source_tafsili_lines": source_tafsili_lines,
		"journal_entry_tafsili_lines": je_tafsili_lines,
		"memorandum_tafsili_lines": memo_tafsili_lines,
		"source_debit": str(source_debit),
		"source_credit": str(source_credit),
		"source_financial_debit": str(financial_debit),
		"source_financial_credit": str(financial_credit),
		"source_memorandum_debit": str(memorandum_debit),
		"source_memorandum_credit": str(memorandum_credit),
		"journal_entry_debit": str(je_totals[1]),
		"journal_entry_credit": str(je_totals[2]),
		"memorandum_voucher_debit": str(memo_totals[1]),
		"memorandum_voucher_credit": str(memo_totals[2]),
		"gl_debit": str(gl_totals[0]),
		"gl_credit": str(gl_totals[1]),
	}
	errors = []
	for left, right in (
		("source_financial_vouchers", "submitted_journal_entries"),
		("source_memorandum_vouchers", "submitted_memorandum_vouchers"),
	):
		if int(checks[left]) != int(checks[right]):
			errors.append(f"{left} != {right}")
	if len(financial_lines) != je_line_count:
		errors.append("source financial lines != journal_entry_lines")
	if len(memorandum_lines) != memo_line_count:
		errors.append("source memorandum lines != memorandum_voucher_lines")
	if source_tafsili_lines != (je_tafsili_lines or 0) + (memo_tafsili_lines or 0):
		errors.append("source Tafsili lines != posted Tafsili lines")
	for left, right in (
		("source_financial_debit", "journal_entry_debit"),
		("source_financial_credit", "journal_entry_credit"),
		("source_financial_debit", "gl_debit"),
		("source_financial_credit", "gl_credit"),
		("source_memorandum_debit", "memorandum_voucher_debit"),
		("source_memorandum_credit", "memorandum_voucher_credit"),
	):
		if abs(Decimal(str(checks[left])) * scale - Decimal(str(checks[right]))) > Decimal("0.005"):
			errors.append(f"{left} != {right}")
	return {"checks": checks, "errors": errors}


def _load_context(batch):
	records = frappe.get_all(
		"Accounting Import Record",
		filters={"import_batch": batch.name},
		fields=[
			"name",
			"record_type",
			"source_key",
			"parent_source_key",
			"sequence",
			"payload_json",
			"target_name",
			"target_doctype",
			"import_status",
		],
		order_by="sequence asc",
	)
	for row in records:
		row.payload = json.loads(row.payload_json)

	vouchers = [row for row in records if row.record_type == "Voucher"]
	lines_by_voucher = defaultdict(list)
	for row in records:
		if row.record_type == "Voucher Line":
			lines_by_voucher[row.parent_source_key].append(row)

	return {
		"vouchers": vouchers,
		"voucher_by_key": {row.source_key: row for row in vouchers},
		"lines_by_voucher": lines_by_voucher,
		"accounts": {row.source_key: row.target_name for row in records if row.record_type == "Account"},
		"memorandum_keys": {
			row.source_key for row in records
			if row.record_type == "Account" and row.target_doctype == "Memorandum Account"
		},
		"leaves": {row.source_key: row.target_name for row in records if row.record_type == "Tafsili Leaf"},
		"cost_center": frappe.db.get_value("Company", batch.target_company, "cost_center"),
		"allocation_cache": {},
	}


def _preflight(batch, context):
	if len(context["vouchers"]) != batch.voucher_count:
		frappe.throw(_("Staged voucher count no longer matches the validated batch."))
	if sum(len(lines) for lines in context["lines_by_voucher"].values()) != batch.voucher_line_count:
		frappe.throw(_("Staged voucher-line count no longer matches the validated batch."))
	if not all(context["accounts"].values()):
		frappe.throw(_("At least one staged account is not mapped to ERPNext."))
	if not all(context["leaves"].values()):
		frappe.throw(_("At least one staged Tafsili leaf is not mapped to ERPNext."))
	for voucher in context["vouchers"]:
		if not context["lines_by_voucher"].get(voucher.source_key):
			frappe.throw(_("Voucher {0} has no lines.").format(voucher.source_key))


def _create_journal_entry(batch, voucher_record, context, amended_from=None):
	financial_lines = [
		row for row in context["lines_by_voucher"][voucher_record.source_key]
		if row.payload.get("Acc") not in context["memorandum_keys"]
	]
	if not financial_lines:
		return None
	payload = voucher_record.payload
	description = payload.get("Desc") or _("Imported Nosa voucher {0}").format(payload.get("DNum"))
	scale = Decimal(str(batch.get("source_amount_scale") or 1))
	fingerprint_source = f"{batch.name}\x1fVoucher\x1f{voucher_record.source_key}"
	if scale != 1:
		fingerprint_source += f"\x1fScale\x1f{scale}"
	fingerprint = hashlib.sha256(fingerprint_source.encode()).hexdigest()
	doc = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"voucher_type": voucher_type_for_source_kind(payload.get("Kind")),
			"company": batch.target_company,
			"posting_date": payload["posting_date"],
			"title": description,
			"user_remark": description,
			"accounting_import_batch": batch.name,
			"accounting_import_source_key": voucher_record.source_key,
			"accounting_import_fingerprint": fingerprint,
			"accounting_import_voucher_number": payload.get("DNum"),
			"accounting_import_fiscal_year": payload.get("fiscal_year"),
			"accounting_import_source_kind": payload.get("Kind"),
			"amended_from": amended_from,
		}
	)
	for line_record in financial_lines:
		line = line_record.payload
		account = context["accounts"][line.get("Acc")]
		allocation = _get_allocation(batch.target_company, account, line.get("tafsili_keys"), context)
		doc.append(
			"accounts",
			{
				"account": account,
				"debit_in_account_currency": str(Decimal(line.get("debit") or "0") * scale),
				"credit_in_account_currency": str(Decimal(line.get("credit") or "0") * scale),
				"exchange_rate": 1,
				"cost_center": context["cost_center"],
				"user_remark": line.get("Desc") or description,
				"tafsili_allocation": allocation,
				"accounting_import_source_line_key": line_record.source_key,
			},
		)
	doc.insert()
	# ERPNext queues Journal Entries with more than 100 rows. Imports must finish
	# posting before they can be reconciled or treated as completed.
	doc._submit()
	return doc


def _create_memorandum_voucher(batch, voucher_record, context, journal_entry=None, amended_from=None):
	memorandum_lines = [
		row for row in context["lines_by_voucher"][voucher_record.source_key]
		if row.payload.get("Acc") in context["memorandum_keys"]
	]
	if not memorandum_lines:
		return None
	payload = voucher_record.payload
	description = payload.get("Desc") or _("Imported Nosa voucher {0}").format(payload.get("DNum"))
	doc = frappe.get_doc({
		"doctype": "Memorandum Voucher",
		"company": batch.target_company,
		"posting_date": payload["posting_date"],
		"title": description,
		"source_journal_entry": journal_entry.name if journal_entry else None,
		"source_voucher_number": payload.get("DNum"),
		"source_voucher_key": voucher_record.source_key,
		"source_kind": payload.get("Kind"),
		"import_batch": batch.name,
		"amended_from": amended_from,
	})
	scale = Decimal(str(batch.get("source_amount_scale") or 1))
	for line_record in memorandum_lines:
		line = line_record.payload
		account = context["accounts"][line.get("Acc")]
		allocation = _get_allocation(
			batch.target_company, account, line.get("tafsili_keys"), context,
			account_doctype="Memorandum Account",
		)
		doc.append("lines", {
			"memorandum_account": account,
			"debit": str(Decimal(line.get("debit") or "0") * scale),
			"credit": str(Decimal(line.get("credit") or "0") * scale),
			"tafsili_allocation": allocation,
			"remark": line.get("Desc") or description,
			"source_line_key": line_record.source_key,
		})
	doc.insert()
	doc.submit()
	return doc


def _get_allocation(company, account, source_selections, context, account_doctype="Account"):
	selections = {
		int(layer): context["leaves"][source_leaf]
		for layer, source_leaf in (source_selections or {}).items()
		if source_leaf
	}
	cache_key = (account_doctype, account, tuple(sorted(selections.items())))
	if cache_key not in context["allocation_cache"]:
		factory = (
			get_or_create_memorandum_allocation
			if account_doctype == "Memorandum Account"
			else get_or_create_allocation
		)
		context["allocation_cache"][cache_key] = factory(company, account, selections)["name"]
	return context["allocation_cache"][cache_key]


def _reuse_existing_voucher(batch, voucher_record, context):
	lines = context["lines_by_voucher"][voucher_record.source_key]
	needs_financial = any(row.payload.get("Acc") not in context["memorandum_keys"] for row in lines)
	needs_memorandum = any(row.payload.get("Acc") in context["memorandum_keys"] for row in lines)
	financial_exists = not needs_financial or bool(
		voucher_record.target_doctype == "Journal Entry"
		and voucher_record.target_name
		and frappe.db.exists("Journal Entry", {"name": voucher_record.target_name, "docstatus": 1})
	)
	memorandum_exists = not needs_memorandum or bool(frappe.db.exists(
		"Memorandum Voucher",
		{"import_batch": batch.name, "source_voucher_key": voucher_record.source_key, "docstatus": 1},
	))
	return financial_exists and memorandum_exists


def _mark_voucher_created(voucher_record, line_records, journal_entry, memorandum_voucher, memorandum_keys):
	primary = journal_entry or memorandum_voucher
	values = {
		"target_doctype": primary.doctype,
		"target_name": primary.name,
		"import_status": "Created",
		"imported_at": now_datetime(),
	}
	frappe.db.set_value("Accounting Import Record", voucher_record.name, values, update_modified=False)
	for line_record in line_records:
		line_target = memorandum_voucher if line_record.payload.get("Acc") in memorandum_keys else journal_entry
		frappe.db.set_value(
			"Accounting Import Record", line_record.name,
			{**values, "target_doctype": line_target.doctype, "target_name": line_target.name},
			update_modified=False,
		)


def _mark_failed(voucher_record, traceback):
	frappe.db.set_value(
		"Accounting Import Record",
		voucher_record.name,
		{"import_status": "Failed", "validation_messages": traceback},
		update_modified=False,
	)


def _representative_voucher_keys(vouchers):
	first = vouchers[0]
	opening = next((row for row in vouchers if row.payload.get("Kind") == "1"), first)
	most_lines = max(vouchers, key=lambda row: int(row.payload.get("Ver") or 0))
	return list(dict.fromkeys([first.source_key, opening.source_key, most_lines.source_key]))


def _merge_reconciliation(summary_json, reconciliation):
	try:
		summary = json.loads(summary_json or "{}")
	except (TypeError, ValueError):
		summary = {}
	summary["reconciliation"] = reconciliation
	return json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True)
