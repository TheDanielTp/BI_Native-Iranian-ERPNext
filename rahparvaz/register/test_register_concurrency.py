"""H-6: register numbers under concurrent postings.

Run with ``bench --site <site> run-tests --module rahparvaz.register.test_register_concurrency``. The rows the test commits
from a second connection are deleted again.
"""

import frappe
from frappe.tests import IntegrationTestCase

from rahparvaz.register import core
from rahparvaz.register.core import COUNTER, ENTRY


class TestCounterUnderConcurrency(IntegrationTestCase):
	"""H-6: a number is taken from the latest committed counter, whatever the posting transaction read before.

	With MariaDB's innodb_snapshot_isolation on, the old locking read failed here with error 1020 ("Record has changed since
	last read"), so the second of two concurrent postings in a company failed.
	"""

	COMPANY, YEAR, DATE = "_Test RP Concurrency", "_Test RP Concurrency Year", "2026-01-15"

	def tearDown(self):
		frappe.db.rollback()  # releases the locks this test took, so the other connection can clean up
		with self.secondary_connection():
			frappe.db.delete(COUNTER, {"company": self.COMPANY})
			frappe.db.delete(ENTRY, {"company": self.COMPANY})
			frappe.db.commit()
		super().tearDown()

	def test_numbers_follow_a_posting_committed_meanwhile(self):
		frappe.db.sql(f"select count(*) from `tab{ENTRY}`")  # this transaction's snapshot starts here
		with self.secondary_connection():
			frappe.db.sql(
				f"""insert into `tab{COUNTER}` (name, company, fiscal_year, last_number) values ('_test_rp_c', %s, %s, 41)""",
				(self.COMPANY, self.YEAR),
			)
			frappe.db.sql(
				f"""insert into `tab{ENTRY}` (name, company, fiscal_year, voucher_type, voucher_no, register_number,
				daily_number, posting_date, status, state) values ('_test_rp_e', %s, %s, 'Journal Entry', '_test_rp_v', 41, 1, %s,
				'Temporary', 'Live')""",
				(self.COMPANY, self.YEAR, self.DATE),
			)
			frappe.db.commit()
		self.assertEqual(core.next_number(self.COMPANY, self.YEAR), 42)
		self.assertEqual(core.daily_number(self.COMPANY, self.DATE), 2)
