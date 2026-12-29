"""H-9 (the review's R-32): cancelling a Tafsili Correction puts back exactly the rows it changed, also after ERPNext
reposted the voucher, and is refused when the voucher was cancelled since.

Run with ``bench --site <site> run-tests --module rahparvaz.tafsili.test_correction_reverse``; everything is rolled back.
ERPNext reposts in the foreground in tests.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_correction import World, _correction, _ledger
from rahparvaz.tafsili.test_layers import _leaf


def voucher_cells(voucher, account):
	return [
		row[0]
		for row in frappe.db.sql(
			"select tafsili_1 from `tabJournal Entry Account` where parent = %s and account = %s order by idx",
			(voucher, account),
		)
	]


class TestCorrectionReversal(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.w = World()

	def tearDown(self):
		frappe.flags.through_repost_accounting_ledger = False  # ERPNext never clears it
		super().tearDown()

	def applied(self, kind="Replace", from_leaf=None, to_leaf=None):
		doc = _correction(self.w, kind, from_leaf, to_leaf)
		doc.insert()
		doc.build_preview()
		doc.submit()
		return doc

	def test_a_merge_restores_only_the_rows_it_changed(self):
		a = _leaf(COMPANY, self.w.group.name, "20", "merged away").name
		b = _leaf(COMPANY, self.w.group.name, "21", "survivor").name
		voucher = frappe.new_doc("Journal Entry")
		voucher.update({"company": COMPANY, "posting_date": nowdate(), "voucher_type": "Journal Entry"})
		voucher.append("accounts", {"account": self.w.asset, "debit_in_account_currency": 40, "tafsili_1": a})
		voucher.append("accounts", {"account": self.w.asset, "debit_in_account_currency": 60, "tafsili_1": b})
		voucher.append("accounts", {"account": self.w.cash, "credit_in_account_currency": 100})
		voucher.insert()
		voucher.submit()
		merge = self.applied("Merge", a, b)
		self.assertEqual(voucher_cells(voucher.name, self.w.asset), [b, b])
		merge.cancel()
		# The row that carried the survivor before the merge keeps it, in the voucher and in the ledger.
		self.assertEqual(voucher_cells(voucher.name, self.w.asset), [a, b])
		self.assertEqual({row[1]: row[2] for row in _ledger(voucher.name, self.w.asset)}, {a: 40, b: 60})

	def test_a_correction_reverses_after_a_repost(self):
		voucher = self.w.journal(self.w.wrong, 70)
		correction = self.applied()
		repost = frappe.get_doc(
			{
				"doctype": "Repost Accounting Ledger",
				"company": COMPANY,
				"delete_cancelled_entries": 1,
				"vouchers": [{"voucher_type": "Journal Entry", "voucher_no": voucher.name}],
			}
		).insert()
		repost.submit()
		self.assertEqual([row[1] for row in _ledger(voucher.name, self.w.asset)], [self.w.right])
		correction.cancel()
		self.assertEqual([row[1] for row in _ledger(voucher.name, self.w.asset)], [self.w.wrong])
		self.assertEqual(voucher_cells(voucher.name, self.w.asset), [self.w.wrong])

	def test_a_person_reads_codes_and_titles(self):
		voucher = self.w.journal(self.w.wrong, 25)
		correction = self.applied()
		wrong, right = "9631/1 - wrong person", "9631/2 - right person"
		shown = frappe.get_doc("Tafsili Correction", correction.name)
		shown.run_method("onload")
		self.assertEqual(shown.get_onload("leaf_texts"), {self.w.wrong: wrong, self.w.right: right})
		comment = frappe.db.get_value("Comment", {"reference_name": voucher.name}, "content")
		self.assertIn(f"{wrong} replaced by {right}", comment)
		frappe.db.set_value(
			"Journal Entry Account",
			{"parent": voucher.name, "account": self.w.asset},
			"tafsili_1",
			self.w.other,
		)
		with self.assertRaisesRegex(
			frappe.ValidationError, f"now carries 9631/3 - another person, not {right}"
		):
			correction.cancel()

	def test_a_cancelled_voucher_stops_the_reversal(self):
		voucher = self.w.journal(self.w.wrong, 30)
		correction = self.applied()
		frappe.get_doc("Journal Entry", voucher.name).cancel()
		with self.assertRaisesRegex(frappe.ValidationError, "cannot be reversed"):
			correction.cancel()
