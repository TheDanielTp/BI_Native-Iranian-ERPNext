"""One-time audited amendment of Veresk XML postings from hundredths to Rial.

The original submitted vouchers remain as cancelled audit records. New amended
vouchers are built from immutable staged source rows at exactly 100x the source
numeric amounts, and the import batch records point to those amendments.
"""

from decimal import Decimal

import frappe

from rahparvaz.accounting_import.setup import create_import_custom_fields
from rahparvaz.accounting_import.vouchers import (
    _create_journal_entry,
    _create_memorandum_voucher,
    _load_context,
    _mark_voucher_created,
    reconcile_batch,
)


BATCH_NAME = "ACC-IMP-2026-00002"
SCALE = 100


def preview():
    create_import_custom_fields()
    batch = frappe.get_doc("Accounting Import Batch", BATCH_NAME)
    if batch.status != "Completed" or int(batch.get("source_amount_scale") or 1) != 1:
        frappe.throw("Veresk is not in the original completed, unscaled state.")
    check = reconcile_batch(BATCH_NAME)
    if check["errors"]:
        frappe.throw("Original Veresk postings do not reconcile; rescale stopped.")
    return {"batch": BATCH_NAME, "company": batch.target_company,
            "source_vouchers": check["checks"]["source_vouchers"],
            "financial_lines": check["checks"]["journal_entry_lines"],
            "memorandum_lines": check["checks"]["memorandum_voucher_lines"],
            "original_financial_debit": check["checks"]["source_financial_debit"],
            "target_financial_debit_rial": str(Decimal(check["checks"]["source_financial_debit"]) * SCALE)}


def amend(start=0, count=25):
    create_import_custom_fields()
    batch = frappe.get_doc("Accounting Import Batch", BATCH_NAME)
    if batch.status not in ("Completed", "Importing"):
        frappe.throw("The Veresk import batch is not ready for amendment.")
    if int(batch.get("source_amount_scale") or 1) not in (1, SCALE):
        frappe.throw("Unexpected amount scale on the Veresk batch.")
    if int(batch.get("source_amount_scale") or 1) == 1:
        preview()
        batch.db_set({"source_amount_scale": SCALE, "status": "Importing"})
        frappe.db.commit()
        batch.reload()

    context = _load_context(batch)
    vouchers = context["vouchers"]
    start, count = int(start), int(count)
    changed = []
    reused = []
    for voucher_record in vouchers[start:start + count]:
        source_key = voucher_record.source_key
        line_records = context["lines_by_voucher"][source_key]
        has_financial = any(row.payload.get("Acc") not in context["memorandum_keys"] for row in line_records)
        has_memo = any(row.payload.get("Acc") in context["memorandum_keys"] for row in line_records)
        old_journal_name = frappe.db.get_value("Journal Entry", {
            "accounting_import_batch": BATCH_NAME,
            "accounting_import_source_key": source_key, "docstatus": 1}, "name") if has_financial else None
        old_memo_name = frappe.db.get_value("Memorandum Voucher", {
            "import_batch": BATCH_NAME, "source_voucher_key": source_key, "docstatus": 1}, "name") if has_memo else None
        if has_financial and not old_journal_name or has_memo and not old_memo_name:
            frappe.throw(f"Active imported voucher {source_key} is missing.")
        existing_new = (
            (not has_financial or bool(frappe.db.get_value("Journal Entry", old_journal_name, "amended_from")))
            and (not has_memo or bool(frappe.db.get_value("Memorandum Voucher", old_memo_name, "amended_from")))
        )
        if existing_new:
            reused.append(source_key)
            continue

        frappe.db.savepoint("rescale_veresk_voucher")
        try:
            if old_memo_name:
                frappe.get_doc("Memorandum Voucher", old_memo_name).cancel()
            if old_journal_name:
                frappe.get_doc("Journal Entry", old_journal_name).cancel()
            journal = _create_journal_entry(
                batch, voucher_record, context, amended_from=old_journal_name
            ) if has_financial else None
            memo = _create_memorandum_voucher(
                batch, voucher_record, context, journal, amended_from=old_memo_name
            ) if has_memo else None
            _mark_voucher_created(voucher_record, line_records, journal, memo, context["memorandum_keys"])
        except Exception:
            frappe.db.rollback(save_point="rescale_veresk_voucher")
            raise
        frappe.db.commit()
        changed.append(source_key)
        if len(changed) % 10 == 0:
            print(f"Amended {len(changed)} Veresk vouchers in slice starting {start}", flush=True)
    return {"start": start, "count": min(count, max(len(vouchers) - start, 0)),
            "amended": len(changed), "reused": len(reused), "total": len(vouchers)}


def finish():
    batch = frappe.get_doc("Accounting Import Batch", BATCH_NAME)
    if int(batch.get("source_amount_scale") or 1) != SCALE:
        frappe.throw("The Veresk amount multiplier was not applied.")
    result = reconcile_batch(BATCH_NAME)
    if result["errors"]:
        frappe.throw(f"Scaled Veresk reconciliation failed: {result['errors']}")
    batch.db_set({"status": "Completed", "analysis_summary": frappe.as_json(result)})
    frappe.db.commit()
    return result
