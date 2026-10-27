"""The permission checks added in step 4 of the cleanup (H-10, H-12, M-6, M-7, M-9).

Run with ``bench --site <site> run-tests --module rahparvaz.tests.test_security_checks``;
everything is created inside the test and rolled back.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt

from rahparvaz.accounting.document_kinds import (
	ACCOUNT_CLOSING_ENTRY,
	CLOSING_ENTRY,
	validate_closing_type,
)
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.rah_parvaz.report.iranian_trial_balance.iranian_trial_balance import execute
from rahparvaz.tafsili import api
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year, make_journal
from rahparvaz.utils.permissions import match_condition

COMPANY = "_Test Rahparvaz Permissions"
YEAR = "_Test RP Perm 1469"


class TestTrialBalanceAppliesUserPermissions(IntegrationTestCase):
	"""H-10: a raw GL query must carry the user's permission condition."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, "_TRPM")
		make_jalali_year(YEAR, 1469, [COMPANY])
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		cls.equity = ledger_account(COMPANY, root_type="Equity")
		cls.first, cls.second = from_jalali(1469, 2, 1), from_jalali(1469, 5, 1)
		make_journal(COMPANY, cls.first, cls.cash, cls.equity, 100)
		make_journal(COMPANY, cls.second, cls.cash, cls.equity, 20)

	def period_debit(self):
		filters = frappe._dict(
			company=COMPANY,
			fiscal_year=YEAR,
			from_date=from_jalali(1469, 1, 1),
			to_date=add_days(from_jalali(1470, 1, 1), -1),
			column_format="8",
			report_level="Moein",
		)
		row = next(row for row in execute(filters)[1] if row.get("account") == self.cash)
		return flt(row["period_debit"])

	def test_everything_without_a_restriction(self):
		self.assertEqual(self.period_debit(), 120)

	def test_a_restricted_user_sees_only_permitted_rows(self):
		# A user permission condition as Frappe writes it, standing in for e.g. a cost center one.
		condition = f"`tabGL Entry`.`posting_date` <= '{self.first}'"
		with patch("rahparvaz.utils.permissions.build_match_conditions", return_value=condition):
			self.assertEqual(match_condition("GL Entry", "gle"), f"gle.`posting_date` <= '{self.first}'")
			self.assertEqual(self.period_debit(), 100)


class TestTightenedSchema(IntegrationTestCase):
	def test_cheque_status_and_history_are_not_editable_after_submit(self):
		meta = frappe.get_meta("Cheque")
		for fieldname in ("status", "history", "opening_voucher_type", "opening_voucher"):
			self.assertFalse(meta.get_field(fieldname).allow_on_submit, fieldname)

	def test_only_a_system_manager_writes_register_and_tafsili_settings(self):
		for doctype in ("Voucher Register Settings", "Tafsili Settings"):
			writers = {p.role for p in frappe.get_meta(doctype).permissions if p.write}
			self.assertEqual(writers, {"System Manager"}, doctype)


class TestUploadedSheetPermission(IntegrationTestCase):
	"""M-6: an import reads only a file the user may read."""

	def test_a_file_the_user_cannot_read_is_refused(self):
		with (
			patch.object(api.frappe, "get_all", return_value=["file-1"]),
			patch.object(api.frappe, "has_permission", return_value=False),
		):
			with self.assertRaises(frappe.PermissionError):
				api._read_uploaded_sheet("/private/files/salaries.xlsx")

	def test_a_readable_file_is_read(self):
		with (
			patch.object(api.frappe, "get_all", return_value=["file-1"]),
			patch.object(api.frappe, "has_permission", return_value=True),
			patch("frappe.utils.xlsxutils.read_xlsx_file_from_attached_file", return_value=[["a"]]),
		):
			self.assertEqual(api._read_uploaded_sheet("/private/files/mine.xlsx"), [["a"]])

	def test_a_missing_file_is_refused(self):
		with patch.object(api.frappe, "get_all", return_value=[]):
			with self.assertRaises(frappe.DoesNotExistError):
				api._read_uploaded_sheet("/private/files/none.xlsx")


class TestClosingTypeRole(IntegrationTestCase):
	"""M-9: only an Accounts Manager may post a closing-type document."""

	def check(self, voucher_type, roles):
		with patch("rahparvaz.accounting.document_kinds.frappe.get_roles", return_value=roles):
			validate_closing_type(frappe._dict(voucher_type=voucher_type))

	def test_an_accounts_user_cannot_post_closing_types(self):
		for voucher_type in (CLOSING_ENTRY, ACCOUNT_CLOSING_ENTRY):
			with self.assertRaises(frappe.PermissionError):
				self.check(voucher_type, ["Accounts User"])

	def test_an_accounts_manager_can(self):
		self.check(CLOSING_ENTRY, ["Accounts User", "Accounts Manager"])

	def test_other_types_are_untouched(self):
		self.check("Journal Entry", ["Accounts User"])
