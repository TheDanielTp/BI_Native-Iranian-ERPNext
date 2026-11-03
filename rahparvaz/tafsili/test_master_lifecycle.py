"""M-13 (the review's R-36): a master doctype the registry does not list, connected by a company's group, keeps its leaves
in step like a listed one; the desk gets the same list.

Run with ``bench --site <site> run-tests --module rahparvaz.tafsili.test_master_lifecycle``; everything is rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase

from rahparvaz.tafsili import connection
from rahparvaz.tafsili.registry import MASTERS
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _group, _leaf


class TestUnlistedMaster(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.group = _group(COMPANY, "9641", "territories", masters=[{"master_doctype": "Territory"}])

	def territory(self, name):
		parent = frappe.db.get_value("Territory", {"is_group": 1}, "name", order_by="lft")
		return frappe.get_doc(
			{"doctype": "Territory", "territory_name": name, "parent_territory": parent}
		).insert()

	def test_it_joins_the_master_list(self):
		self.assertNotIn("Territory", MASTERS)
		self.assertIn("Territory", connection.master_doctypes())
		boot = frappe._dict()
		connection.boot_session(boot)
		self.assertIn("Territory", boot.rahparvaz_tafsili_masters)

	def test_a_deleted_record_drops_its_connection(self):
		territory = self.territory("_Test RP Territory")
		leaf = _leaf(COMPANY, self.group.name, "1", territory.name)
		leaf.append("references", {"reference_doctype": "Territory", "reference_name": territory.name})
		leaf.save()
		frappe.delete_doc("Territory", territory.name)
		self.assertFalse(
			frappe.db.exists(
				"Tafsili Leaf Reference", {"reference_doctype": "Territory", "reference_name": territory.name}
			)
		)
		self.assertTrue(frappe.db.exists("Tafsili Leaf", leaf.name), "the leaf stays")
