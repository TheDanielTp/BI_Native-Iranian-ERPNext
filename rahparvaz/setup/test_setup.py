"""The schema the app adds, as code: every field and property is the app's, a migrate changes nothing more, money fits.

These read the site and never run a step that would change it: Frappe's schema sync commits, which a test must not do.
"""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from rahparvaz.patches.v1_1 import own_custom_fields_and_property_setters as ownership_patch
from rahparvaz.setup import MODULE, accounting_schema, custom_fields, property_setters
from rahparvaz.tafsili import settings


def _value(value):
	return "" if value is None else str(value)


class TestCustomFields(IntegrationTestCase):
	def test_every_field_exists_as_defined_and_is_the_apps(self):
		for doctype, fields in custom_fields.definitions().items():
			for field in fields:
				row = frappe.db.get_value(
					"Custom Field", {"dt": doctype, "fieldname": field["fieldname"]}, "*", as_dict=True
				)
				self.assertTrue(row, f"{doctype}.{field['fieldname']} is missing")
				self.assertEqual(row.module, MODULE, f"{doctype}.{field['fieldname']}")
				for key, value in field.items():
					self.assertEqual(
						_value(row.get(key)), _value(value), f"{doctype}.{field['fieldname']}.{key}"
					)

	def test_parts_do_not_collide(self):
		keys = [
			(doctype, field["fieldname"])
			for doctype, rows in custom_fields.definitions().items()
			for field in rows
		]
		self.assertEqual(len(keys), len(set(keys)))

	def test_a_higher_layer_limit_adds_columns_to_the_memorandum_tables_too(self):
		count = settings.DEFAULT_MAX_LAYERS + 1
		fields = custom_fields.tafsili_columns(count)
		for doctype in settings.OWN_COLUMN_DOCTYPES:
			self.assertEqual([field["fieldname"] for field in fields[doctype]], [f"tafsili_{count}"])
		journal_row = {field["fieldname"]: field for field in fields["Journal Entry Account"]}
		self.assertEqual(journal_row["tafsili_auto"]["insert_after"], f"tafsili_{count}")
		self.assertNotIn("Journal Entry Memorandum Account", custom_fields.tafsili_columns(count - 1))

	def test_the_ownership_patch_marks_only_the_apps_rows_and_can_run_again(self):
		others = frappe.get_all("Custom Field", filters={"module": ("is", "not set")}, pluck="name")
		ownership_patch.execute()
		ownership_patch.execute()
		self.assertEqual(
			frappe.get_all("Custom Field", filters={"module": ("is", "not set")}, pluck="name"), others
		)
		self.assertIn("Employee", {frappe.db.get_value("Custom Field", name, "dt") for name in others})


class TestPropertySetters(IntegrationTestCase):
	def test_every_property_is_in_place_and_the_apps(self):
		wanted = [
			("Journal Entry", "voucher_type", "options", "\n".join(property_setters.voucher_type_options())),
			("Journal Entry", "accounts", "reqd", "0"),
			("User", "desk_theme", "options", "\n".join(property_setters.desk_theme_options())),
			("Account", None, "title_field", "account_name"),
			("Account", None, "show_title_field_in_link", "1"),
		]
		for doctype, fieldname, prop, value in wanted:
			row = frappe.db.get_value(
				"Property Setter",
				{"doc_type": doctype, "field_name": fieldname or ("is", "not set"), "property": prop},
				["value", "module"],
				as_dict=True,
			)
			self.assertTrue(row, (doctype, fieldname, prop))
			self.assertEqual((row.value, row.module), (value, MODULE), (doctype, fieldname, prop))

	def test_nothing_left_to_apply(self):
		self.assertEqual(property_setters.ensure(), [])

	def test_the_closing_types_follow_erpnexts_list(self):
		from rahparvaz.accounting.document_kinds import ACCOUNT_CLOSING_ENTRY, CLOSING_ENTRY

		options = property_setters.voucher_type_options()
		self.assertEqual(options[-2:], [CLOSING_ENTRY, ACCOUNT_CLOSING_ENTRY])
		self.assertIn("Journal Entry", options)
		self.assertEqual(len(options), len(set(options)))


class TestMoneyColumns(IntegrationTestCase):
	def test_every_money_field_has_the_room(self):
		self.assertEqual(accounting_schema.narrow_fields(), [])
		for doctype in accounting_schema.DOCTYPES:
			if not frappe.db.exists("DocType", doctype):
				continue
			for fieldname in accounting_schema.money_fields(doctype):
				self.assertEqual(
					frappe.db.get_column_type(doctype, fieldname), "decimal(30,9)", f"{doctype}.{fieldname}"
				)

	def test_the_apps_own_money_fields_have_the_room(self):
		for doctype in frappe.get_all(
			"DocType", filters={"module": ("in", frappe.get_module_list("rahparvaz"))}, pluck="name"
		):
			meta = frappe.get_meta(doctype)
			if meta.issingle or meta.is_virtual:
				continue
			for field in meta.fields:
				if field.fieldtype == "Currency":
					self.assertEqual(
						field.length, accounting_schema.MONEY_LENGTH, f"{doctype}.{field.fieldname}"
					)
					self.assertEqual(frappe.db.get_column_type(doctype, field.fieldname), "decimal(30,9)")

	def _undone(self):
		"""Undo this test's writes when it ends: the test class rolls back only after its last test."""
		frappe.db.savepoint("test_setup")
		self.addCleanup(frappe.db.rollback, save_point="test_setup")

	def test_an_amount_past_a_trillion_rial_is_stored_and_read_exactly(self):
		self._undone()
		# Frappe reads a decimal column as a float: whole Rial amounts are exact up to 2^53, about 9 * 10^15.
		amount = 987_654_321_098_765
		frappe.db.sql(
			"""insert into `tabGL Entry` (name, debit, credit, creation, modified, owner, modified_by, docstatus, idx)
			values ('_test rial capacity', %s, 0, now(), now(), 'Administrator', 'Administrator', 0, 0)""",
			amount,
		)
		self.assertEqual(frappe.db.get_value("GL Entry", "_test rial capacity", "debit"), amount)
		stored = frappe.db.sql(
			"select cast(debit as char) from `tabGL Entry` where name = '_test rial capacity'"
		)
		self.assertEqual(stored[0][0], f"{amount}.000000000")

	def test_a_higher_length_set_by_someone_is_kept_and_a_lower_one_raised(self):
		self._undone()
		setter = {"doc_type": "GL Entry", "property": "length"}
		frappe.db.set_value("Property Setter", {**setter, "field_name": "debit"}, "value", "35")
		frappe.db.set_value("Property Setter", {**setter, "field_name": "credit"}, "value", "20")
		narrow = accounting_schema.narrow_fields()
		self.assertNotIn(("GL Entry", "debit"), narrow)
		self.assertIn(("GL Entry", "credit"), narrow)


class TestInstallParity(IntegrationTestCase):
	def test_install_and_migrate_run_the_same_steps(self):
		from rahparvaz.setup import install

		self.assertIn(
			"rahparvaz.setup.install.after_install", frappe.get_hooks("after_install", app_name="rahparvaz")
		)
		self.assertEqual(
			frappe.get_hooks("after_migrate", app_name="rahparvaz"), ["rahparvaz.setup.install.after_migrate"]
		)
		with mock.patch.object(install, "run") as run:
			install.after_install()
			install.after_migrate()
		self.assertEqual(run.call_count, 2)

	def test_erpnext_is_installed_first(self):
		self.assertEqual(frappe.get_hooks("required_apps", app_name="rahparvaz"), ["frappe/erpnext"])

	def test_a_new_site_has_the_voucher_register_on(self):
		from rahparvaz.setup import install

		frappe.db.set_single_value("Voucher Register Settings", "enabled", 0)
		with mock.patch.object(install, "run"):
			install.after_install()
		self.assertEqual(frappe.db.get_single_value("Voucher Register Settings", "enabled"), 1)
