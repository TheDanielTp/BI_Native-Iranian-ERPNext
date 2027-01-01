"""The cleanup patch removes only what nothing uses. Dropping a table or a column commits, so these tests read the statements
instead of running them; everything else is rolled back."""

from pathlib import Path
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from rahparvaz.patches.v1_1 import remove_leftovers as cleanup
from rahparvaz.setup import custom_fields


def insert(doctype, **values):
	"""A bare row, without the rules for a real one."""
	doc = frappe.get_doc({"doctype": doctype, **values})
	if not doc.name:
		doc.set_new_name()
	doc.db_insert()
	return doc.name


class TestRemoveLeftovers(IntegrationTestCase):
	def setUp(self):
		frappe.db.savepoint("cleanup")
		self.addCleanup(frappe.db.rollback, save_point="cleanup")

	def statements(self, step):
		with mock.patch.object(frappe.db, "sql_ddl") as ddl:
			step()
		return [call.args[0] for call in ddl.call_args_list]

	def test_a_table_that_has_a_doctype_stays(self):
		with mock.patch.object(cleanup, "TRIAL_DOCTYPES", ("No Such Trial", "Currency")):
			self.assertEqual(
				self.statements(cleanup.drop_trial_tables), ["drop table if exists `tabNo Such Trial`"]
			)

	def test_only_a_column_without_a_field_and_without_a_value_goes(self):
		# a field of the doctype, a column that is filled, and one that is neither
		columns = {"tabCurrency": ["currency_name", "owner", "_liked_by"], "tabCompany": ["abbr"]}
		with mock.patch.object(cleanup, "old_columns", return_value=columns):
			self.assertEqual(
				self.statements(cleanup.drop_old_columns),
				["alter table `tabCurrency` drop column `_liked_by`"],
			)

	def test_an_empty_custom_field_keeps_its_column(self):
		insert("Custom Field", name="Currency-_liked_by", dt="Currency", fieldname="_liked_by")
		self.assertFalse(cleanup.is_unused("tabCurrency", "_liked_by"))

	def test_columns_are_looked_for_in_tables_of_a_doctype_only(self):
		with mock.patch.object(cleanup, "OLD_COLUMNS", ("currency_name", "defkey")):
			found = cleanup.old_columns()
		self.assertEqual(found["tabCurrency"], ["currency_name"])
		self.assertTrue(all(frappe.db.exists("DocType", table[3:]) for table in found))

	def test_a_translation_that_differs_from_the_shipped_one_stays(self):
		frappe.db.delete("Translation", {"source_text": ("in", ("Dr", "Detail Account"))})
		same = insert("Translation", language="fa", source_text="Dr", translated_text="بد")
		other = insert("Translation", language="fa", source_text="Dr", translated_text="بدهکار")
		old = insert(
			"Translation", language="fa", source_text="Detail Account", translated_text="حساب تفصیلی"
		)
		cleanup.delete_old_settings()
		self.assertFalse(frappe.db.exists("Translation", same))
		self.assertTrue(frappe.db.exists("Translation", other))
		self.assertFalse(frappe.db.exists("Translation", old))

	def test_the_app_ships_the_translations_it_deletes(self):
		shipped = Path(frappe.get_app_path("rahparvaz", "translations", "fa.csv")).read_text(encoding="utf-8")
		for source, translated in cleanup.SHIPPED_TRANSLATIONS.items():
			self.assertIn(f"\n{source},{translated}\n", shipped)

	def test_settings_of_the_old_memorandum_doctypes_go(self):
		old = insert("Property Setter", doc_type="Memorandum Voucher", property="length", value="30")
		new = insert("Property Setter", doc_type="Memorandum Ledger Entry", property="length", value="30")
		cleanup.delete_old_settings()
		self.assertFalse(frappe.db.exists("Property Setter", old))
		self.assertTrue(frappe.db.exists("Property Setter", new))

	def test_the_tafsili_tables_get_a_new_place_before_their_section_goes(self):
		name = "Account-tafsili_rules_section"
		if not frappe.db.exists("Custom Field", name):
			insert(
				"Custom Field",
				name=name,
				dt="Account",
				fieldname="tafsili_rules_section",
				fieldtype="Section Break",
				owner="Administrator",
			)

		def still_there(fields):
			self.assertTrue(frappe.db.exists("Custom Field", name))
			self.assertEqual(fields, custom_fields.tafsili_account_tables())

		with mock.patch.object(custom_fields, "create", side_effect=still_there) as create:
			cleanup.delete_old_section()
		create.assert_called_once()
		self.assertFalse(frappe.db.exists("Custom Field", name))

	def test_every_field_of_the_app_follows_one_that_exists(self):
		"""The fault this cleanup repairs: a field placed after one that only some sites have."""
		for doctype, fields in custom_fields.definitions().items():
			known = {field.fieldname for field in frappe.get_meta(doctype).fields} | {
				field["fieldname"] for field in fields
			}
			for field in fields:
				if field.get("insert_after"):
					self.assertIn(
						field["insert_after"], known - {"tafsili_rules_section"}, field["fieldname"]
					)

	def test_the_empty_module_goes_and_its_files_are_not_touched(self):
		listed = Path(frappe.get_app_path("rahparvaz", "modules.txt"))
		before = listed.read_text()
		self.assertNotIn(cleanup.MODULE, before.splitlines())
		if not frappe.db.exists("Module Def", cleanup.MODULE):
			insert(
				"Module Def", name=cleanup.MODULE, module_name=cleanup.MODULE, app_name="rahparvaz", custom=0
			)
		report = insert("Report", name="_Test Cleanup Report", module=cleanup.MODULE, ref_doctype="Account")
		cleanup.delete_module()
		self.assertTrue(frappe.db.exists("Module Def", cleanup.MODULE), "a report still uses it")
		frappe.db.delete("Report", {"name": report})
		cleanup.delete_module()
		self.assertFalse(frappe.db.exists("Module Def", cleanup.MODULE))
		self.assertEqual(listed.read_text(), before)
		self.assertTrue(Path(frappe.get_app_path("rahparvaz", "accounting", "document_kinds.py")).exists())

	def test_a_number_card_that_is_public_or_in_use_stays(self):
		cards = ("Sum of Debit", "Sum of Opening_debit", "Sum of Period_0")
		frappe.db.delete("Number Card", {"name": ("in", cards)})
		for name, public in zip(cards, (0, 1, 0), strict=True):
			insert(
				"Number Card",
				name=name,
				label=name,
				type="Report",
				report_name=cleanup.NUMBER_CARDS[name],
				is_public=public,
			)
		insert(
			"Number Card Link",
			card="Sum of Period_0",
			parent="_Test",
			parenttype="Dashboard",
			parentfield="cards",
		)
		cleanup.delete_number_cards()
		self.assertEqual(
			sorted(frappe.get_all("Number Card", {"name": ("in", cards)}, pluck="name")),
			["Sum of Opening_debit", "Sum of Period_0"],
		)

	def test_only_payment_accounts_of_a_missing_company_go(self):
		company = frappe.db.get_value("Company", {}, "name")
		rows = [
			insert(
				"Mode of Payment Account",
				parent="_Test Mode",
				parenttype="Mode of Payment",
				parentfield="accounts",
				company=name,
			)
			for name in (company, "_Test No Such Company")
		]
		cleanup.delete_accounts_of_missing_companies()
		self.assertEqual(
			frappe.get_all("Mode of Payment Account", {"name": ("in", rows)}, pluck="name"), rows[:1]
		)
