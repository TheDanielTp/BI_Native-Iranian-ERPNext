import hashlib
import json
from collections import defaultdict
from pathlib import Path

import frappe
from frappe import _
from frappe.utils import now, now_datetime
from frappe.utils.file_manager import get_file_path, save_file

from rahparvaz.accounting_import.nosa_xml import analyze_file, canonical_payload


COUNT_FIELDS = {
	"Account Group": "account_group_count",
	"Account": "account_count",
	"Tafsili Group": "tafsili_group_count",
	"Tafsili Leaf": "tafsili_leaf_count",
	"Account Tafsili Rule": "tafsili_rule_count",
	"Voucher": "voucher_count",
	"Voucher Line": "voucher_line_count",
}

REANALYZABLE_STATUSES = {"Draft", "Analyzed", "Validated", "Failed"}


@frappe.whitelist()
def analyze_batch(batch_name):
	batch = frappe.get_doc("Accounting Import Batch", batch_name)
	batch.check_permission("write")
	if batch.status not in REANALYZABLE_STATUSES:
		frappe.throw(_("A batch in status {0} cannot be analyzed.").format(batch.status))
	if not batch.source_file:
		frappe.throw(_("Attach the source XML file before analysis."))

	batch.db_set({"status": "Analyzed", "started_at": now_datetime(), "completed_at": None})
	try:
		analysis = analyze_file(get_file_path(batch.source_file))
		_validate_batch_source(batch, analysis)
		stage_analysis(batch, analysis)
	except Exception:
		batch.db_set(
			{
				"status": "Failed",
				"completed_at": now_datetime(),
				"error_log": frappe.get_traceback(),
			},
		)
		raise

	return {
		"batch": batch.name,
		"status": "Validated" if not analysis["error_count"] else "Analyzed",
		"error_count": analysis["error_count"],
		"warning_count": analysis["warning_count"],
		"counts": analysis["counts"],
	}


def create_batch_from_path(path, target_company_name, source_system="Nosa"):
	"""Create and analyze a batch from a server-local file (CLI/controlled migration use)."""
	path = Path(path)
	content = path.read_bytes()
	file_doc = save_file(path.name, content, None, None, is_private=1)
	batch = frappe.get_doc(
		{
			"doctype": "Accounting Import Batch",
			"target_company_name": target_company_name,
			"source_system": source_system,
			"source_format": "XML",
			"source_file": file_doc.file_url,
			"dry_run": 1,
		}
	).insert()
	file_doc.db_set(
		{
			"attached_to_doctype": batch.doctype,
			"attached_to_name": batch.name,
			"attached_to_field": "source_file",
		}
	)
	return analyze_batch(batch.name)


def stage_analysis(batch, analysis):
	frappe.db.delete("Accounting Import Record", {"import_batch": batch.name})
	issues_by_source = defaultdict(list)
	for issue in analysis["issues"]:
		if issue.get("source_key"):
			issues_by_source[str(issue["source_key"])].append(issue)

	created = now()
	owner = frappe.session.user
	fields = (
		"name",
		"creation",
		"modified",
		"modified_by",
		"owner",
		"docstatus",
		"idx",
		"import_batch",
		"record_type",
		"source_key",
		"parent_source_key",
		"source_code",
		"sequence",
		"fingerprint",
		"payload_json",
		"payload_sha256",
		"validation_status",
		"validation_messages",
		"import_status",
	)
	values = []
	for record in analysis["records"]:
		payload_json = canonical_payload(record["payload"])
		payload_sha = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
		identity = "\x1f".join((batch.name, record["record_type"], record["source_key"]))
		fingerprint = hashlib.sha256(identity.encode("utf-8")).hexdigest()
		record_issues = issues_by_source.get(record["source_key"], [])
		validation_status = _record_validation_status(record_issues)
		values.append(
			(
				f"AIR-{fingerprint[:20].upper()}",
				created,
				created,
				owner,
				owner,
				0,
				record["sequence"],
				batch.name,
				record["record_type"],
				record["source_key"],
				record.get("parent_source_key"),
				record.get("source_code"),
				record["sequence"],
				fingerprint,
				payload_json,
				payload_sha,
				validation_status,
				json.dumps(record_issues, ensure_ascii=False, sort_keys=True) if record_issues else None,
				"Pending",
			)
		)

	frappe.db.bulk_insert("Accounting Import Record", fields=fields, values=values, chunk_size=1000)

	metadata = analysis["metadata"]
	summary = {
		"metadata": metadata,
		"counts": analysis["counts"],
		"statistics": analysis["statistics"],
		"issues": analysis["issues"],
	}
	updates = {
		"source_file_name": metadata["source_file_name"],
		"source_sha256": metadata["source_sha256"],
		"source_database": metadata["source_database"],
		"source_company_name": metadata["source_company_name"],
		"source_version": metadata["source_version"],
		"error_count": analysis["error_count"],
		"warning_count": analysis["warning_count"],
		"analysis_summary": json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True),
		"error_log": None,
		"status": "Validated" if not analysis["error_count"] else "Analyzed",
		"completed_at": now_datetime(),
	}
	for record_type, fieldname in COUNT_FIELDS.items():
		updates[fieldname] = analysis["counts"].get(record_type, 0)
	batch.db_set(updates)


def _validate_batch_source(batch, analysis):
	metadata = analysis["metadata"]
	if batch.source_sha256 and batch.source_sha256 != metadata["source_sha256"]:
		frappe.throw(_("The attached file no longer matches the immutable source checksum."))
	duplicate = frappe.db.exists(
		"Accounting Import Batch",
		{"source_sha256": metadata["source_sha256"], "name": ["!=", batch.name]},
	)
	if duplicate:
		frappe.throw(_("This exact source file is already registered in batch {0}.").format(duplicate))
	if not metadata.get("source_company_name"):
		frappe.throw(_("The source XML does not contain a company name."))


def _record_validation_status(issues):
	if any(issue["severity"] == "Error" for issue in issues):
		return "Error"
	if issues:
		return "Warning"
	return "Valid"
