"""M-10: a memorandum-only Journal Entry is numbered by the register and follows the period rules of a GL posting.

Run with ``bench --site <site> run-tests --module rahparvaz.register.test_memorandum_vouchers``; everything is rolled back.
"""

from unittest.mock import patch

import frappe
from frappe.utils import now_datetime

from rahparvaz.register import backfill, check, core
from rahparvaz.register.core import ENTRY
from rahparvaz.register.test_register_guards import COMPANY, RegisterCompany


class MemorandumCompany(RegisterCompany):
	"""The register's company with two memorandum accounts."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		root = frappe.get_all(
			"Account",
			filters={
				"company": COMPANY,
				"is_group": 1,
				"parent_account": ("in", ("", None)),
				"root_type": "Asset",
			},
			pluck="name",
			limit=1,
		)[0]
		group = cls.account(root, "_Test RP Memorandum", is_group=1)
		cls.guarantees = cls.account(group, "_Test RP Guarantees")
		cls.guarantors = cls.account(group, "_Test RP Guarantors")

	@classmethod
	def account(cls, parent, name, is_group=0):
		return (
			frappe.get_doc(
				{
					"doctype": "Account",
					"company": COMPANY,
					"account_name": name,
					"parent_account": parent,
					"is_group": is_group,
					"is_memorandum": 1,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def memorandum_entry(self, date=None):
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": date or self.date,
				"memorandum_accounts": [
					{"account": self.guarantees, "debit": 5},
					{"account": self.guarantors, "credit": 5},
				],
			}
		)
		entry.insert()
		entry.submit()
		return entry


class TestMemorandumOnlyVouchers(MemorandumCompany):
	"""M-10: a memorandum-only Journal Entry is numbered, and follows the period rules a GL posting follows."""

	def test_it_is_numbered_on_submit(self):
		entry = self.memorandum_entry()
		self.assertFalse(frappe.db.exists("GL Entry", {"voucher_no": entry.name}))
		self.assertTrue(core.entry_of("Journal Entry", entry.name).register_number)

	def test_it_is_checked_against_period_closing(self):
		with patch("erpnext.accounts.general_ledger.validate_against_pcv") as validate_against_pcv:
			entry = self.memorandum_entry()
		validate_against_pcv.assert_called_once_with(False, entry.posting_date, COMPANY)

	def test_existing_ones_are_numbered_and_checked(self):
		entry = self.memorandum_entry()
		frappe.db.delete(ENTRY, {"voucher_type": "Journal Entry", "voucher_no": entry.name})
		self.assertIn(
			entry.name, [row["voucher_no"] for row in check.run(COMPANY) if row["check"] == "unnumbered"]
		)
		self.assertEqual(backfill.backfill(COMPANY)[COMPANY]["numbered"], 1)
		numbered_on = frappe.db.get_value(
			ENTRY, core.entry_of("Journal Entry", entry.name).name, "numbered_on"
		)
		# The site's time, even where the database's clock runs in another time zone.
		self.assertLess(abs((now_datetime() - numbered_on).total_seconds()), 300)
		self.assertFalse([row for row in check.run(COMPANY) if row["voucher_no"] == entry.name])
