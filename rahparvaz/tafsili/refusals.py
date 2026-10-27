"""The durable record of a Tafsili refusal.

A refusal is an exception, so the transaction that met it is rolled back and, in a scheduled job or a batch
that catches the error, nobody sees it. The record is therefore written *after* the rollback, from a callback
Frappe runs when the transaction is rolled back, and committed on its own. A refusal that the caller catches and
whose transaction is later committed leaves no record (Frappe drops the callbacks on commit).
"""

import frappe


def record(company, voucher_type, voucher_no, account, layer, code, message):
	"""Queue the log row to be written once the failing transaction has been rolled back."""
	job = getattr(frappe.local, "job", None)
	row = {
		"doctype": "Tafsili Refusal Log",
		"company": company,
		"voucher_type": voucher_type,
		"voucher_no": voucher_no,
		"account": account,
		"layer": layer,
		"code": code,
		"message": str(message)[:2000],
		"user": frappe.session.user,
		"job": (job.get("method") if job else None),
	}

	def write():
		try:
			frappe.get_doc(row).insert(ignore_permissions=True, ignore_links=True)
			frappe.db.commit()  # nosemgrep - the original transaction is already rolled back
		except Exception:  # noqa: BLE001 - a failing log must never hide the refusal itself
			frappe.log_error(title="Tafsili refusal log")

	frappe.db.after_rollback.add(write)


def refuse(message, *, company, voucher_type, voucher_no, account, layer=None, code=None):
	"""Log the refusal (after the rollback) and raise it."""
	record(company, voucher_type, voucher_no, account, layer, code, message)
	frappe.throw(message)
