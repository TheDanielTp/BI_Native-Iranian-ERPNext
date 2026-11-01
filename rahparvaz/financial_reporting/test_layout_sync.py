"""M-17: the shipped layouts are written only when their file changed, and are protected."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from rahparvaz.financial_reporting import layouts

FOLDER = layouts.BY_FUNCTION


def shipped():
	return frappe.get_doc("Financial Report Template", layouts.layout_name(FOLDER))


def first_label():
	return frappe.db.get_value(
		"Financial Report Row", {"parent": layouts.layout_name(FOLDER), "idx": 1}, "display_name"
	)


class TestLayoutSync(IntegrationTestCase):
	def setUp(self):
		layouts.sync_layouts()

	def test_unchanged_files_are_not_written(self):
		modified = {
			folder: frappe.db.get_value("Financial Report Template", layouts.layout_name(folder), "modified")
			for folder in layouts.FOLDERS
		}
		self.assertEqual(layouts.sync_layouts(), {})
		for folder, value in modified.items():
			self.assertEqual(
				frappe.db.get_value("Financial Report Template", layouts.layout_name(folder), "modified"),
				value,
			)

	def test_a_changed_file_is_applied(self):
		expected = first_label()
		frappe.db.set_value(
			"Financial Report Row", {"parent": layouts.layout_name(FOLDER), "idx": 1}, "display_name", "old"
		)
		frappe.db.set_global(layouts._synced_key(FOLDER), "an older file")
		self.assertEqual(list(layouts.sync_layouts()), [layouts.layout_name(FOLDER)])
		self.assertEqual(first_label(), expected)

	def test_an_invalid_file_is_logged_and_does_not_block_migrate(self):
		data = layouts.load_layout(FOLDER)
		formula = next(row for row in data["rows"] if row["data_source"] == "Calculated Amount")
		formula["calculation_formula"] = "(1 + 1"
		frappe.db.set_global(layouts._synced_key(FOLDER), "an older file")
		load = layouts.load_layout
		with (
			patch.object(
				layouts, "load_layout", side_effect=lambda folder: data if folder == FOLDER else load(folder)
			),
			patch.object(layouts.frappe, "log_error") as log_error,
		):
			self.assertEqual(layouts.sync_layouts(), {})
		log_error.assert_called_once()
		self.assertNotIn("(1 + 1", [row.calculation_formula for row in shipped().rows])


class TestShippedLayoutProtection(IntegrationTestCase):
	def test_a_shipped_layout_cannot_be_edited_outside_developer_mode(self):
		doc = shipped()
		doc.rows[0].display_name = "changed"
		with patch.dict(frappe.conf, {"developer_mode": 0}):
			with self.assertRaises(frappe.ValidationError):
				doc.save()

	def test_a_copy_can_be_edited(self):
		copy = frappe.copy_doc(shipped())
		copy.template_name = "_Test copy of a shipped layout"
		copy.module = None
		with patch.dict(frappe.conf, {"developer_mode": 0}):
			copy.insert()
			copy.rows[0].display_name = "changed"
			copy.save()
