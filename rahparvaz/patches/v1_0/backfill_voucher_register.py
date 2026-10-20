"""Number every posting voucher that has no register entry yet, then turn the register on. Idempotent."""

import frappe

from rahparvaz.register import backfill


def execute():
	frappe.reload_doc("rah_parvaz", "doctype", "voucher_register_entry")
	frappe.reload_doc("rah_parvaz", "doctype", "voucher_register_counter")
	frappe.reload_doc("rah_parvaz", "doctype", "voucher_register_settings")
	backfill.backfill()
	backfill.switch_on()
