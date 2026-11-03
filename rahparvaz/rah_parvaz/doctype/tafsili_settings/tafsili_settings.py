import frappe
from frappe import _
from frappe.model.document import Document

from rahparvaz.tafsili import settings


class TafsiliSettings(Document):
	def validate(self):
		if not 1 <= (self.max_layers or 0) <= settings.HARD_MAX_LAYERS:
			frappe.throw(
				_("Maximum Tafsili Layers must be between 1 and {0}.").format(settings.HARD_MAX_LAYERS)
			)
		used = settings.used_layers()
		if self.max_layers < used:
			frappe.throw(_("An account already uses layer {0}; the maximum cannot be lower.").format(used))

	def on_update(self):
		# The columns are DDL on the GL Entry and the voucher tables (an index build on the ledger): a background job adds
		# them, so a timeout can no longer leave the settings saved with only some tables changed. Idempotent: saving again
		# retries.
		frappe.enqueue(
			"rahparvaz.tafsili.settings.ensure_layer_columns",
			queue="long",
			job_id="rahparvaz_tafsili_layer_columns",
			deduplicate=True,
			enqueue_after_commit=True,
			now=frappe.in_test,
		)
		frappe.msgprint(
			_("The Tafsili columns for {0} layers are being created in the background.").format(
				self.max_layers
			),
			alert=True,
		)
