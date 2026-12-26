"""The register's locked range (HK-A25): no new posting dated in a Permanent range or in a year whose closing is posted, unless
the changer gives a reason. Synthetic books; run with ``bench --site <site> run-tests --module
rahparvaz.register.test_locked_range``; everything is rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days

from rahparvaz.localization.calendar import from_jalali
from rahparvaz.register import lock
from rahparvaz.register.backfill import backfill
from rahparvaz.register.status import make_permanent
from rahparvaz.setup.property_setters import ensure_voucher_types
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year

COMPANY = "_Test Rahparvaz Lock"
ABBR = "_TRLK"
YEAR = "_Test RP Lock 1469"
YEAR_END = add_days(from_jalali(1470, 1, 1), -1)


def _entry(day, amount=100, voucher_type="Journal Entry", submit=True):
	cost_center = frappe.get_cached_value("Company", COMPANY, "cost_center")
	cash = ledger_account(COMPANY, account_type="Cash")
	equity = ledger_account(COMPANY, root_type="Equity")
	entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": COMPANY,
			"posting_date": day,
			"voucher_type": voucher_type,
			"accounts": [
				{"account": cash, "debit_in_account_currency": amount, "cost_center": cost_center},
				{"account": equity, "credit_in_account_currency": amount, "cost_center": cost_center},
			],
		}
	).insert()
	if submit:
		entry.submit()
	return entry


def _user(email, *roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Lock",
				"send_welcome_email": 0,
				"user_type": "System User",
			}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.add_roles(*roles)
	frappe.permissions.add_user_permission("Company", COMPANY, email, ignore_permissions=True)
	return email


class TestLockedRange(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		frappe.db.set_single_value("Voucher Register Settings", "enabled", 1)
		make_company(COMPANY, ABBR)
		make_jalali_year(YEAR, 1469, [COMPANY])
		_entry(from_jalali(1469, 2, 1))
		make_permanent(COMPANY, YEAR, from_jalali(1469, 2, 20))

	def setUp(self):
		frappe.db.savepoint("locked_range")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.flags.in_import = False
		frappe.db.rollback(save_point="locked_range")

	def entry_of(self, voucher):
		return frappe.db.get_value(
			"Voucher Register Entry", {"voucher_no": voucher}, ["status", "trail"], as_dict=True
		)

	def test_the_lock_date_is_stored(self):
		self.assertEqual(lock.lock_date(COMPANY, YEAR), from_jalali(1469, 2, 20))

	def test_a_posting_inside_the_range_needs_a_reason(self):
		draft = _entry(from_jalali(1469, 2, 10), submit=False)
		with self.assertRaises(frappe.ValidationError):
			draft.submit()

	def test_the_changer_posts_with_a_reason_and_the_entry_is_permanent(self):
		draft = _entry(from_jalali(1469, 2, 10), submit=False)
		lock.submit_with_reason("Journal Entry", draft.name, "late bank charge")
		entry = self.entry_of(draft.name)
		self.assertEqual(entry.status, "Permanent")
		self.assertIn("late bank charge", entry.trail)

	def test_a_user_without_the_changer_role_is_refused_even_with_a_reason(self):
		draft = _entry(from_jalali(1469, 2, 10), submit=False)
		frappe.set_user(_user("zz.lock.clerk@example.com", "Accounts User"))
		with self.assertRaises(frappe.ValidationError):
			lock.submit_with_reason("Journal Entry", draft.name, "please")

	def test_a_posting_after_the_range_is_free(self):
		self.assertEqual(_entry(from_jalali(1469, 3, 1)).docstatus, 1)

	def test_the_lock_never_moves_back_by_itself(self):
		_entry(from_jalali(1469, 2, 25))
		make_permanent(COMPANY, YEAR, from_jalali(1469, 2, 26))
		self.assertEqual(lock.lock_date(COMPANY, YEAR), from_jalali(1469, 2, 26))
		lock.advance_lock(COMPANY, YEAR, from_jalali(1469, 1, 5))
		self.assertEqual(lock.lock_date(COMPANY, YEAR), from_jalali(1469, 2, 26))
		with self.assertRaises(frappe.ValidationError):
			lock.move_lock_back(COMPANY, YEAR, from_jalali(1469, 2, 1), "")
		lock.move_lock_back(COMPANY, YEAR, from_jalali(1469, 2, 1), "wrong period made permanent")
		self.assertEqual(lock.lock_date(COMPANY, YEAR), from_jalali(1469, 2, 1))

	def test_an_import_needs_the_reason_on_its_data_import(self):
		draft = _entry(from_jalali(1469, 2, 10), submit=False)
		frappe.flags.in_import = True
		# A request rolls a refused submit back; here a savepoint does.
		frappe.db.savepoint("refused_import")
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc("Journal Entry", draft.name).submit()
		frappe.db.rollback(save_point="refused_import")
		frappe.flags.in_import = False
		frappe.get_doc(
			{
				"doctype": "Data Import",
				"reference_doctype": "Journal Entry",
				"import_type": "Insert New Records",
				"status": "In Progress",
				lock.REASON_FIELD: "migration of the last month",
			}
		).insert()
		frappe.flags.in_import = True
		draft.reload()
		draft.submit()
		self.assertIn("migration of the last month", self.entry_of(draft.name).trail)

	def test_the_year_end_tools_own_voucher_passes(self):
		draft = _entry(from_jalali(1469, 2, 10), submit=False)
		with lock.year_end_voucher(draft.name):
			draft.submit()
		self.assertEqual(draft.docstatus, 1)


class TestClosedYearRule(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		frappe.db.set_single_value("Voucher Register Settings", "enabled", 1)
		make_company(COMPANY, ABBR)
		if not frappe.db.exists("Fiscal Year", YEAR):
			make_jalali_year(YEAR, 1469, [COMPANY])

	def setUp(self):
		frappe.db.savepoint("closed_year")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Voucher Register Settings", "changer_role", "")
		frappe.db.rollback(save_point="closed_year")

	def test_a_closing_voucher_passes_and_then_closes_the_year(self):
		closing = _entry(YEAR_END, voucher_type="Closing Entry")
		self.assertEqual(closing.docstatus, 1)
		draft = _entry(from_jalali(1469, 11, 1), submit=False)
		with self.assertRaises(frappe.ValidationError):
			draft.submit()
		lock.submit_with_reason("Journal Entry", draft.name, "audit adjustment")
		self.assertEqual(draft.reload().docstatus, 1)

	def test_a_manual_closing_or_opening_entry_in_a_locked_range_needs_the_changer(self):
		_entry(YEAR_END, voucher_type="Closing Entry")
		# Accounts Manager may post closing types (AUDIT M-9) but is not the changer once the settings name another role.
		frappe.db.set_single_value("Voucher Register Settings", "changer_role", "System Manager")
		frappe.set_user(_user("zz.lock.manager@example.com", "Accounts Manager", "Accounts User"))
		for voucher_type in ("Closing Entry", "Opening Entry"):
			draft = _entry(from_jalali(1469, 11, 2), voucher_type=voucher_type, submit=False)
			with self.assertRaises(frappe.ValidationError):
				lock.submit_with_reason("Journal Entry", draft.name, "manual")


class TestMissingLocks(IntegrationTestCase):
	"""Years that became permanent without a stored date: numbered as closed by the backfill, or before the date was kept."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		frappe.db.set_single_value("Voucher Register Settings", "enabled", 1)
		make_company(COMPANY, ABBR)
		if not frappe.db.exists("Fiscal Year", YEAR):
			make_jalali_year(YEAR, 1469, [COMPANY])

	def setUp(self):
		frappe.db.savepoint("missing_locks")
		self.counter = {"company": COMPANY, "fiscal_year": YEAR}
		# The company's vouchers of this class only: an earlier class may have left its own in the year.
		frappe.db.delete("Voucher Register Entry", self.counter)
		# Reasons are kept per request by voucher name, and a rolled-back test's names are given again.
		frappe.local.rahparvaz_locked_postings = {}
		self.clear()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="missing_locks")

	def clear(self):
		"""As before the date was kept: no date, no trail."""
		frappe.db.set_value(
			"Voucher Register Counter", self.counter, {lock.LOCK_FIELD: None, lock.TRAIL_FIELD: None}
		)

	def permanent(self, *vouchers):
		for voucher in vouchers:
			frappe.db.set_value("Voucher Register Entry", {"voucher_no": voucher.name}, "status", "Permanent")

	def test_a_closed_year_is_locked_to_its_last_day_even_without_its_closing(self):
		entry = _entry(from_jalali(1469, 3, 1))
		closing = _entry(YEAR_END, voucher_type="Closing Entry")
		self.permanent(entry, closing)
		self.clear()
		self.assertEqual(lock.fill_missing_locks(COMPANY), {(COMPANY, YEAR): YEAR_END})
		self.assertIn(
			str(YEAR_END), frappe.db.get_value("Voucher Register Counter", self.counter, lock.TRAIL_FIELD)
		)
		frappe.flags.register_reason = "the year is reopened"
		try:
			closing.reload().cancel()
		finally:
			frappe.flags.register_reason = None
		self.assertFalse(lock.closing_exists(COMPANY, YEAR))
		self.assertRaises(frappe.ValidationError, _entry, from_jalali(1469, 11, 1))

	def test_a_running_year_is_locked_to_its_last_permanent_voucher(self):
		first, second = _entry(from_jalali(1469, 3, 1)), _entry(from_jalali(1469, 6, 1))
		self.assertEqual(lock.fill_missing_locks(COMPANY), {}, "nothing is permanent yet")
		self.permanent(first)
		self.assertEqual(lock.fill_missing_locks(COMPANY), {(COMPANY, YEAR): from_jalali(1469, 3, 1)})
		self.clear()
		self.permanent(second)
		self.assertEqual(lock.fill_missing_locks(COMPANY), {(COMPANY, YEAR): from_jalali(1469, 6, 1)})
		self.assertEqual(_entry(from_jalali(1469, 7, 1)).docstatus, 1)

	def test_a_date_that_exists_or_was_moved_back_stays(self):
		self.permanent(_entry(from_jalali(1469, 3, 1)))
		lock.advance_lock(COMPANY, YEAR, from_jalali(1469, 4, 1))
		self.assertEqual(lock.fill_missing_locks(COMPANY), {})
		self.assertEqual(lock.lock_date(COMPANY, YEAR), from_jalali(1469, 4, 1))
		lock.move_lock_back(COMPANY, YEAR, None, "the quarter is corrected")
		self.assertEqual(lock.fill_missing_locks(COMPANY), {})
		self.assertIsNone(lock.lock_date(COMPANY, YEAR))

	def test_the_backfill_locks_a_year_it_numbers_as_closed(self):
		frappe.db.set_single_value("Voucher Register Settings", "enabled", 0)
		_entry(from_jalali(1469, 3, 1))
		_entry(YEAR_END, voucher_type="Account Closing Entry")
		backfill(COMPANY)
		self.assertEqual(lock.lock_date(COMPANY, YEAR), YEAR_END)
