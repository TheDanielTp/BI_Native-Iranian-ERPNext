"""H-5: the register's guards stop changes to the books, not ERPNext's own flows; a closed year takes nothing.

Run with ``bench --site <site> run-tests --module rahparvaz.register.test_register_guards``; everything is rolled back.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days

from rahparvaz.localization.calendar import from_jalali
from rahparvaz.register import core, printing, status
from rahparvaz.register.core import ENTRY
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year, make_journal

COMPANY = "_Test Rahparvaz Register"
YEAR, CLOSED_YEAR = "_Test RP Register 1468", "_Test RP Register 1467"


def trail(voucher_type, voucher_no):
	return frappe.db.get_value(ENTRY, core.entry_of(voucher_type, voucher_no).name, "trail") or ""


class RegisterCompany(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.db.set_single_value("Voucher Register Settings", "enabled", 1)
		make_company(COMPANY, "_TRRG")
		for name, year in ((YEAR, 1468), (CLOSED_YEAR, 1467)):
			if not frappe.db.exists("Fiscal Year", name):
				make_jalali_year(name, year, [COMPANY])
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		cls.equity = ledger_account(COMPANY, root_type="Equity")
		cls.date = from_jalali(1468, 2, 1)

	def setUp(self):
		# Making a voucher Permanent moves the locked range forward: each test starts where the class did.
		frappe.db.savepoint("register_guards")

	def tearDown(self):
		frappe.flags.register_reason = None
		frappe.db.rollback(save_point="register_guards")

	def journal(self, date=None, amount=100):
		return make_journal(COMPANY, date or self.date, self.cash, self.equity, amount)

	def permanent(self, date=None):
		"""A journal entry made Permanent with everything before it."""
		entry = self.journal(date)
		status.make_permanent(
			COMPANY, core.entry_of("Journal Entry", entry.name).fiscal_year, entry.posting_date
		)
		return frappe.get_doc("Journal Entry", entry.name)


class TestRegisterGuards(RegisterCompany):
	"""H-5: the guards stop changes to the books, not ERPNext's own flows or edits that leave the ledger as it is."""

	def test_an_erpnext_flow_updates_a_permanent_voucher(self):
		entry = self.permanent()
		entry.title = "set by a reconciliation"
		entry.flags.ignore_validate_update_after_submit = True
		entry.save()
		self.assertIn("updated after submit by ERPNext", trail("Journal Entry", entry.name))

	def test_an_edit_that_keeps_the_ledger_goes_to_the_trail(self):
		entry = self.permanent()
		entry.title = "a clearer title"
		entry.save()
		self.assertIn("updated after submit: title", trail("Journal Entry", entry.name))

	def test_reposting_a_permanent_voucher_needs_the_changer_and_a_reason(self):
		entry = self.permanent()
		repost = frappe.get_doc(
			{
				"doctype": "Repost Accounting Ledger",
				"company": COMPANY,
				"vouchers": [{"voucher_type": "Journal Entry", "voucher_no": entry.name}],
			}
		)
		with self.assertRaisesRegex(frappe.ValidationError, "reasoned change"):
			repost.insert()
		with patch.object(status.frappe, "get_roles", return_value=["Accounts User"]):
			with self.assertRaises(frappe.PermissionError):
				status.before_repost(repost)
		frappe.flags.register_reason = "wrong cost center"
		try:
			status.before_repost(repost)
		finally:
			frappe.flags.register_reason = None
		self.assertIn("wrong cost center", trail("Journal Entry", entry.name))

	def test_a_temporary_voucher_is_free(self):
		entry = self.journal()
		entry.title = "still temporary"
		entry.save()
		self.assertEqual(trail("Journal Entry", entry.name), "")


class TestClosedYear(RegisterCompany):
	"""H-5: nothing is posted into, or edited in, a fiscal year the register has closed."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.closed_date = from_jalali(1467, 6, 1)
		cls.closed = make_journal(COMPANY, cls.closed_date, cls.cash, cls.equity, 50)
		status.make_permanent(COMPANY, CLOSED_YEAR, add_days(from_jalali(1468, 1, 1), -1))
		status.make_final(COMPANY, CLOSED_YEAR)

	def test_no_new_posting(self):
		with self.assertRaisesRegex(frappe.ValidationError, "closed"):
			self.journal(add_days(self.closed_date, 1))

	def test_no_edit_after_submit(self):
		entry = frappe.get_doc("Journal Entry", self.closed.name)
		entry.title = "too late"
		with self.assertRaisesRegex(frappe.ValidationError, "closed"):
			entry.save()

	def test_other_years_are_open(self):
		self.assertTrue(core.entry_of("Journal Entry", self.journal().name))


class TestCancelledVoucherPrint(RegisterCompany):
	"""A cancelled voucher (باطل) prints the rows it posted, not an empty table."""

	def test_the_rows_it_posted(self):
		entry = self.journal(amount=70)
		entry.cancel()
		rows = printing.document_rows("Journal Entry", entry.name)
		self.assertEqual(len(rows["rows"]), 2)
		self.assertEqual((rows["debit"], rows["credit"]), (70, 70))
		self.assertEqual({row.account for row in rows["rows"] if row.debit}, {self.cash})
