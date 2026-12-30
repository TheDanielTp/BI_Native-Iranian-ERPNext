"""The app's install and migrate hooks: the same steps, so a fresh site gets what a migrated one has.

Frappe runs ``after_install`` when the app is installed and marks every patch as done without running it; ``after_migrate``
after every migrate. Each step is idempotent: on a site that has everything, it changes nothing.
"""

import frappe


def after_install():
	run()
	# A new site numbers its vouchers from the first one. (A site that already had vouchers numbered them first, in the
	# backfill patch, which then switched the register on.)
	frappe.db.set_single_value("Voucher Register Settings", "enabled", 1)


def after_migrate():
	run()


def run():
	from rahparvaz.app_uninstall import password
	from rahparvaz.financial_reporting.inheritance import OWN_FIELD
	from rahparvaz.setup import accounting_schema, custom_fields, property_setters

	# Classifications set before inheritance existed stay each account's own (decided before the field is created).
	inheritance_is_new = not frappe.get_meta("Account").has_field(OWN_FIELD)
	custom_fields.ensure()
	property_setters.ensure()
	accounting_schema.ensure()
	password.seed()
	ship_records(inheritance_is_new)


def ship_records(inheritance_is_new=False):
	"""The records the app ships: Tafsili types, Iranian account categories, the statement layouts."""
	from erpnext.accounts.doctype.account_category.account_category import import_account_categories

	from rahparvaz.financial_reporting.classification import categories_path
	from rahparvaz.financial_reporting.inheritance import mark_own_classifications
	from rahparvaz.financial_reporting.layouts import sync_layouts
	from rahparvaz.tafsili.type_templates import ensure_shipped_types

	ensure_shipped_types()
	if inheritance_is_new:
		mark_own_classifications()
	# ERPNext imports an app's categories only when a company is created; existing ones are never changed.
	import_account_categories(categories_path())
	sync_layouts()
