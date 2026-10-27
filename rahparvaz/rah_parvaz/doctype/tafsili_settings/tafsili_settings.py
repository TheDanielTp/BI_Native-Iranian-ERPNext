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
		settings.ensure_layer_columns()
