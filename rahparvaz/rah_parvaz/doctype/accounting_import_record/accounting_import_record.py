import hashlib
import json

import frappe
from frappe import _
from frappe.model.document import Document


class AccountingImportRecord(Document):
	def autoname(self):
		self.set_hashes()
		self.name = f"AIR-{self.fingerprint[:20].upper()}"

	def validate(self):
		self.set_hashes()
		if not self.is_new():
			previous = self.get_doc_before_save()
			if previous and (
				self.payload_sha256 != previous.payload_sha256
				or self.source_key != previous.source_key
				or self.record_type != previous.record_type
				or self.import_batch != previous.import_batch
			):
				frappe.throw(_("The staged source identity and payload are immutable."))

	def set_hashes(self):
		try:
			payload = json.loads(self.payload_json or "{}")
		except (TypeError, ValueError):
			frappe.throw(_("Payload must be valid JSON."))
		canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
		self.payload_json = canonical
		self.payload_sha256 = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
		identity = "\x1f".join((self.import_batch or "", self.record_type or "", self.source_key or ""))
		self.fingerprint = hashlib.sha256(identity.encode("utf-8")).hexdigest()

	def on_trash(self):
		batch_status = frappe.db.get_value("Accounting Import Batch", self.import_batch, "status")
		if batch_status in ("Importing", "Masters Imported", "Completed"):
			frappe.throw(_("Records of an importing or completed batch cannot be deleted."))
