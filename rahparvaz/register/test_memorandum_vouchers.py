"""M-10: a memorandum-only Journal Entry is numbered by the register and follows the period rules of a GL posting; the
accounting document print shows memorandum rows in a table of their own.

Run with ``bench --site <site> run-tests --module rahparvaz.register.test_memorandum_vouchers``; everything is rolled back.
"""

import json
from pathlib import Path
from unittest.mock import patch

import frappe
from bs4 import BeautifulSoup
from frappe.utils import now_datetime

from rahparvaz.localization.display_digits import to_persian
from rahparvaz.localization.number_words import amount_in_words
from rahparvaz.register import backfill, check, core
from rahparvaz.register.core import ENTRY
from rahparvaz.register.test_register_guards import COMPANY, RegisterCompany
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.leaves import leaf_labels
from rahparvaz.tafsili.test_layers import _set_layers, _world

PRINT_FORMAT = (
	Path(__file__).parents[1] / "rah_parvaz/print_format/accounting_document/accounting_document.json"
)
MEMORANDUM = "حساب‌های انتظامی"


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

	def memorandum_entry(self, date=None, ledger_amount=0, description=None, **guarantee):
		"""A submitted voucher with two memorandum rows, and two ledger rows of ``ledger_amount`` if one is given. ``guarantee``
		holds more fields of the first memorandum row."""
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": date or self.date,
				"user_remark": description,
				"memorandum_accounts": [
					{"account": self.guarantees, "debit": 5, **guarantee},
					{"account": self.guarantors, "credit": 5},
				],
			}
		)
		if ledger_amount:
			entry.append("accounts", {"account": self.cash, "debit_in_account_currency": ledger_amount})
			entry.append("accounts", {"account": self.equity, "credit_in_account_currency": ledger_amount})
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


def texts(row):
	return [cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"])]


class TestMemorandumPrint(MemorandumCompany):
	"""The accounting document print (سند حسابداری) shows the memorandum rows in their own table, outside the ledger totals."""

	def page(self, voucher):
		"""The print of a voucher, in Persian."""
		template = json.loads(PRINT_FORMAT.read_text(encoding="utf-8"))["html"]
		entry = frappe.get_doc(ENTRY, core.entry_of("Journal Entry", voucher.name).name)
		with patch.object(frappe.local, "lang", "fa"):
			return BeautifulSoup(frappe.render_template(template, {"doc": entry}), "html.parser")

	def printed(self, voucher):
		"""What its print shows: the tables of rows as (title, rows, total row), and the amounts in words."""
		page = self.page(voucher)
		tables = []
		for table in page.select("table.rows"):
			*title, _labels = [texts(row) for row in table.select("thead tr")]
			tables.append(
				(
					title[0][0] if title else None,
					# The account, the Tafsili accounts, the debit and the credit.
					[tuple(texts(row)[index] for index in (2, 3, 5, 6)) for row in table.select("tbody tr")],
					tuple(texts(table.select_one("tfoot tr"))[1:]),
				)
			)
		return tables, [words.get_text(strip=True) for words in page.select(".words")]

	def rows(self, debit_account, credit_account, amount, tafsili=""):
		names = [
			frappe.db.get_value("Account", name, "account_name") for name in (debit_account, credit_account)
		]
		amount = to_persian(str(amount))
		return [(names[0], tafsili, amount, ""), (names[1], "", "", amount)], (amount, amount)

	def test_both_kinds_of_rows(self):
		tables, words = self.printed(self.memorandum_entry(ledger_amount=70))
		self.assertEqual(
			tables,
			[
				(None, *self.rows(self.cash, self.equity, 70)),
				(MEMORANDUM, *self.rows(self.guarantees, self.guarantors, 5)),
			],
		)
		self.assertEqual(words, [amount_in_words(70)])

	def test_memorandum_rows_only(self):
		tables, words = self.printed(self.memorandum_entry())
		self.assertEqual(tables, [(MEMORANDUM, *self.rows(self.guarantees, self.guarantors, 5))])
		self.assertEqual(words, [amount_in_words(5)])

	def test_ledger_rows_only(self):
		tables, words = self.printed(self.journal(amount=70))
		self.assertEqual(tables, [(None, *self.rows(self.cash, self.equity, 70))])
		self.assertEqual(words, [amount_in_words(70)])

	def test_a_cancelled_voucher_prints_what_it_posted(self):
		for ledger_amount in (70, 0):
			with self.subTest(ledger_amount=ledger_amount):
				entry = self.memorandum_entry(ledger_amount=ledger_amount)
				before = self.printed(entry)
				entry.cancel()
				self.assertEqual(self.printed(entry), before)

	def test_its_tafsili_accounts(self):
		groups, leaves = _world(COMPANY)
		_set_layers(self.guarantees, {1: (0, [(groups["x"], rules.ALL, [])])})
		tables, _words = self.printed(self.memorandum_entry(tafsili_1=leaves["n"]))
		leaf = leaf_labels([leaves["n"]])[leaves["n"]]
		label = f"{to_persian(leaf.code)} - {leaf.title}"
		self.assertEqual(tables, [(MEMORANDUM, *self.rows(self.guarantees, self.guarantors, 5, label))])

	def test_its_description(self):
		"""The voucher's own description is in the header, as it was typed; without one, the header has no line for it."""
		for ledger_amount in (70, 0):
			with self.subTest(ledger_amount=ledger_amount):
				entry = self.memorandum_entry(
					ledger_amount=ledger_amount, description="ضمانت‌نامه & سفته\nقرارداد ۱۲"
				)
				(label, text) = self.page(entry).select(".head tr")[-1].find_all("td")
				self.assertEqual(label.get_text(), "شرح سند")
				self.assertEqual(text.get_text(), "ضمانت‌نامه & سفته\nقرارداد ۱۲")
		self.assertEqual(len(self.page(self.memorandum_entry()).select(".head tr")), 2)
