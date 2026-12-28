"""HK-A18: the entry aids of the Journal Entry: the balance panel, standard descriptions, copying, rows from Excel.

Run with ``bench --site <site> run-tests --module rahparvaz.voucher_entry.test_voucher_entry``; everything is rolled back.
"""

import base64
import json
from contextlib import contextmanager
from unittest.mock import patch

import frappe
from erpnext.accounts.doctype.journal_entry.journal_entry import make_reverse_journal_entry
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, nowdate

from rahparvaz.accounting import nature
from rahparvaz.memorandum.test_posting import _memo_pair
from rahparvaz.tafsili.sample_data import COMPANY, INTER_COMPANY
from rahparvaz.tafsili.test_matrix import World
from rahparvaz.voucher_entry import api, balances, copying, descriptions, sheet

PERSIAN = [
	"حساب",
	"تفصیلی ۱",
	"تفصیلی ۲",
	"نوع طرف حساب",
	"طرف حساب",
	"مرکز هزینه",
	"بدهکار",
	"بستانکار",
	"شرح",
]


@contextmanager
def language(code):
	previous = frappe.local.lang
	frappe.local.lang = code
	try:
		yield
	finally:
		frappe.local.lang = previous


class VoucherWorld(World):
	def __init__(self):
		super().__init__()
		self.memo_a, self.memo_b = _memo_pair(COMPANY, "VE")
		self.customer = self.masters["customer"]
		self.person = self.leaves["customer"]
		self.capital = self._account(
			"Zz VE Capital", frappe.db.get_value("Account", self.payable, "parent_account"), {}
		)

	def voucher(self, *rows, memorandum=(), submit=True, **extra):
		"""``rows``: (account, debit, credit[, more values])."""
		doc = frappe.new_doc("Journal Entry")
		doc.update({"company": COMPANY, "posting_date": nowdate(), "voucher_type": "Journal Entry", **extra})
		for account, debit, credit, *more in rows:
			doc.append(
				"accounts",
				{
					"account": account,
					"debit_in_account_currency": debit,
					"credit_in_account_currency": credit,
					**(more[0] if more else {}),
				},
			)
		for account, debit, credit, remark in memorandum:
			doc.append(
				"memorandum_accounts",
				{"account": account, "debit": debit, "credit": credit, "remark": remark},
			)
		doc.insert()
		if submit:
			doc.submit()
		return doc

	def sale(self, amount=1000, **extra):
		"""A customer's debt against income, described, with a memorandum pair."""
		return self.voucher(
			(
				self.receivable,
				amount,
				0,
				{"party_type": "Customer", "party": self.customer, "user_remark": "Zz debt"},
			),
			(self.income, 0, amount, {"cost_center": self.center, "user_remark": "Zz income"}),
			memorandum=[(self.memo_a, 7, 0, "Zz memo"), (self.memo_b, 0, 7, "Zz memo back")],
			user_remark="Zz voucher",
			**extra,
		)


class VoucherCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.w = VoucherWorld()

	def setUp(self):
		frappe.db.savepoint("voucher_entry")

	def tearDown(self):
		frappe.db.rollback(save_point="voucher_entry")
		frappe.clear_messages()

	def refused(self, text, call, *args, **kwargs):
		with self.assertRaisesRegex(frappe.ValidationError, text):
			call(*args, **kwargs)


class TestBalances(VoucherCase):
	def lines(self, account, **kwargs):
		found = balances.row_balances(COMPANY, account, **kwargs)
		return {json.dumps(line["match"], ensure_ascii=False): line for line in found["lines"]}, found

	def test_the_row_is_broken_down_by_party_and_tafsili_account(self):
		w = self.w
		w.sale(1000)
		other = w.masters["customer_b"]
		w.voucher((w.receivable, 300, 0, {"party_type": "Customer", "party": other}), (w.capital, 0, 300))
		_lines, found = self.lines(
			w.receivable, party_type="Customer", party=w.customer, leaves={"1": w.person}
		)
		self.assertEqual([line["balance"] for line in found["lines"]], [1300, 1000, 1000, 1000])
		self.assertEqual(found["lines"][1]["match"], {"party_type": "Customer", "party": w.customer})
		self.assertEqual(
			found["lines"][3]["match"],
			{"party_type": "Customer", "party": w.customer, "tafsili_1": w.person},
		)

	def test_the_voucher_itself_and_later_dates_are_left_out(self):
		w = self.w
		first = w.voucher((w.cash, 500, 0), (w.capital, 0, 500), posting_date=add_days(nowdate(), -1))
		second = w.voucher((w.cash, 200, 0), (w.capital, 0, 200))

		def balance(**kwargs):
			return balances.row_balances(COMPANY, w.capital, **kwargs)["lines"][0]["balance"]

		self.assertEqual(balance(), -700)
		self.assertEqual(balance(voucher=second.name), -500)
		self.assertEqual(balance(posting_date=first.posting_date), -500)
		second.cancel()
		self.assertEqual(balance(), -500)

	def test_an_income_account_counts_from_the_start_of_the_year(self):
		w = self.w
		w.sale(1000)
		start = getdate(add_days(nowdate(), 1))
		with patch.object(balances, "_year_start", return_value=start):
			_lines, found = self.lines(w.income, posting_date=add_days(nowdate(), 2))
			self.assertEqual((found["from_date"], found["lines"][0]["balance"]), (start, 0))
			self.assertIsNone(self.lines(w.receivable)[1]["from_date"])
		self.assertEqual(self.lines(w.income)[1]["lines"][0]["balance"], -1000)

	def test_a_memorandum_account_is_read_from_its_own_ledger(self):
		w = self.w
		voucher = w.sale()
		self.assertEqual(self.lines(w.memo_a)[1]["lines"][0]["balance"], 7)
		self.assertEqual(self.lines(w.memo_b)[1]["lines"][0]["balance"], -7)
		self.assertEqual(self.lines(w.memo_a, voucher=voucher.name)[1]["lines"][0]["balance"], 0)

	def test_the_nature_is_on_the_line_it_is_controlled_on(self):
		w = self.w
		frappe.db.set_value("Account", w.receivable, nature.NATURE_FIELD, "Debit")
		_lines, found = self.lines(w.receivable, leaves={"1": w.person})
		self.assertEqual([line["nature"] for line in found["lines"]], ["Debit", None])
		frappe.db.set_value("Account", w.receivable, nature.GROUP_FIELD, w.group.name)
		_lines, found = self.lines(w.receivable, leaves={"1": w.person})
		self.assertEqual([line["nature"] for line in found["lines"]], [None, "Debit"])
		self.assertIsNone(self.lines(w.receivable)[1]["lines"][0]["nature"])

	def test_who_may_not_read_the_ledger_sees_no_balance(self):
		allowed = frappe.has_permission

		def without_ledger(doctype=None, *args, **kwargs):
			return False if doctype == "GL Entry" else allowed(doctype, *args, **kwargs)

		self.assertTrue(api.get_row_balances(COMPANY, self.w.cash))
		with patch.object(frappe, "has_permission", side_effect=without_ledger):
			self.assertIsNone(api.get_row_balances(COMPANY, self.w.cash))

	def test_an_account_of_another_company_or_a_false_party_type_is_refused(self):
		self.refused("does not belong", balances.row_balances, INTER_COMPANY, self.w.cash)
		self.refused(
			"party type", balances.row_balances, COMPANY, self.w.cash, party_type="User", party="Guest"
		)


class TestDescriptions(VoucherCase):
	def give(self, account, *texts):
		doc = frappe.get_doc("Account", account)
		doc.set(descriptions.FIELD, [{"description": text} for text in texts])
		doc.save(ignore_permissions=True)

	def test_the_accounts_own_come_first_then_its_groups(self):
		parent = frappe.db.get_value("Account", self.w.capital, "parent_account")
		self.give(parent, "From the group", "Shared")
		self.give(self.w.capital, "Own", " Shared ")
		self.assertEqual(api.get_standard_descriptions(self.w.capital), ["Own", "Shared", "From the group"])
		self.assertEqual(api.get_standard_descriptions(self.w.cash), [])

	def test_a_company_made_from_another_gets_them(self):
		self.give(self.w.capital, "One", "Two")
		descriptions.copy_to({self.w.capital: self.w.cash})
		self.assertEqual(api.get_standard_descriptions(self.w.cash), ["One", "Two"])
		# They are ordinary rows of the account's table.
		self.assertEqual(
			[row.description for row in frappe.get_doc("Account", self.w.cash).get(descriptions.FIELD)],
			["One", "Two"],
		)


class TestCopying(VoucherCase):
	def test_a_copy_keeps_the_descriptions_and_can_be_submitted(self):
		original = self.w.sale(1000)
		date = add_days(nowdate(), -3)
		copy = api.copy_voucher(original.name, date)
		self.assertIsNone(copy.name)
		self.assertEqual((copy.posting_date, copy.user_remark), (getdate(date), "Zz voucher"))
		self.assertEqual([row.user_remark for row in copy.accounts], ["Zz debt", "Zz income"])
		self.assertEqual([row.remark for row in copy.memorandum_accounts], ["Zz memo", "Zz memo back"])
		self.assertEqual((copy.total_debit, copy.total_credit, copy.difference), (1000, 1000, 0))
		self.assertEqual(copy.accounts[0].party, self.w.customer)
		copy.insert()
		copy.submit()
		self.assertNotEqual(copy.name, original.name)
		self.assertEqual(copy.accounts[0].tafsili_1, self.w.person)

	def test_the_sides_can_be_swapped_and_the_amounts_left_out(self):
		original = self.w.sale(1000)
		swapped = api.copy_voucher(original.name, swap=1)
		self.assertEqual(
			[(row.debit_in_account_currency, row.credit_in_account_currency) for row in swapped.accounts],
			[(0, 1000), (1000, 0)],
		)
		self.assertEqual([(row.debit, row.credit) for row in swapped.accounts], [(0, 1000), (1000, 0)])
		self.assertEqual([(row.debit, row.credit) for row in swapped.memorandum_accounts], [(0, 7), (7, 0)])
		empty = api.copy_voucher(original.name, keep_amounts=0)
		self.assertFalse(
			any(row.debit or row.credit for row in [*empty.accounts, *empty.memorandum_accounts])
		)
		self.assertFalse(any(row.debit_in_account_currency for row in empty.accounts))

	def test_what_ties_the_original_to_other_documents_is_left_out(self):
		original = self.w.sale()
		original.update({"bill_no": "77", "reversal_of": "X", "custom_remark": 1, "remark": "Own words"})
		original.voucher_type = "Exchange Rate Revaluation"
		original.accounts[0].update(
			{"reference_type": "Sales Invoice", "reference_name": "SI-1", "cheque": "CHQ-1"}
		)
		copy = copying.copy_voucher(original)
		self.assertFalse(copy.bill_no or copy.reversal_of)
		self.assertFalse(copy.accounts[0].reference_name or copy.accounts[0].cheque)
		self.assertEqual((copy.voucher_type, copy.remark), ("Journal Entry", "Own words"))

	def imported(self):
		return self.w.sale(
			accounting_import_fingerprint="f" * 64,
			accounting_import_source_key="k1",
			accounting_import_voucher_number="12",
			accounting_import_fiscal_year="1404",
		)

	def test_a_copy_and_a_reversal_of_an_imported_voucher_are_not_imported(self):
		original = self.imported()
		for copy in (api.copy_voucher(original.name), make_reverse_journal_entry(original.name)):
			self.assertFalse(
				[key for key in copy.as_dict() if key.startswith("accounting_import") and copy.get(key)]
			)
			copy.posting_date = nowdate()
			copy.insert()

	def test_an_imported_voucher_can_be_corrected(self):
		original = self.imported()
		original.cancel()
		amended = frappe.copy_doc(original)
		amended.update({"amended_from": original.name, "docstatus": 0})
		amended.insert()
		self.assertIsNone(amended.accounting_import_fingerprint)
		# Where it came from stays: the number of the source voucher is shown in the ledgers.
		self.assertEqual(amended.accounting_import_voucher_number, "12")
		self.assertEqual(
			frappe.db.get_value("Journal Entry", original.name, "accounting_import_fingerprint"), "f" * 64
		)

	def test_the_importers_own_amendment_keeps_its_mark(self):
		original = self.imported()
		original.cancel()
		again = frappe.copy_doc(original)
		again.update(
			{"amended_from": original.name, "docstatus": 0, "accounting_import_fingerprint": "e" * 64}
		)
		again.insert()
		self.assertEqual(again.accounting_import_fingerprint, "e" * 64)

	def test_rows_of_a_voucher_of_the_same_company(self):
		original = self.w.sale(1000)
		found = api.get_voucher_rows(original.name, COMPANY)
		self.assertEqual([row["user_remark"] for row in found["accounts"]], ["Zz debt", "Zz income"])
		self.assertEqual(len(found["memorandum_accounts"]), 2)
		self.assertIn(self.w.person, found["leaf_labels"])
		self.assertNotIn("name", found["accounts"][0])
		self.refused("another company", api.get_voucher_rows, original.name, INTER_COMPANY)

	def test_copying_needs_the_right_to_read_and_to_create(self):
		original = self.w.sale()
		user = frappe.get_doc(
			{"doctype": "User", "email": "zz-voucher-entry@example.com", "first_name": "Zz", "roles": []}
		).insert(ignore_permissions=True)
		frappe.set_user(user.name)
		try:
			for call in (
				lambda: api.copy_voucher(original.name),
				lambda: api.get_voucher_rows(original.name, COMPANY),
				lambda: api.read_sheet(COMPANY, ""),
				lambda: api.download_sheet(COMPANY),
				lambda: api.get_row_balances(COMPANY, self.w.cash),
				lambda: api.get_standard_descriptions(self.w.cash),
			):
				with self.assertRaises(frappe.PermissionError):
					call()
		finally:
			frappe.set_user("Administrator")


class TestSheet(VoucherCase):
	def good(self):
		w = self.w
		return [
			PERSIAN,
			[w.receivable, "", "", "Customer", w.customer, "", "۱٬۵۰۰", "", "Zz debt"],
			[w.income, "", "", "", "", w.center, "", 1500, "Zz income"],
			[None] * 9,
			[w.memo_a, "", "", "", "", "", 9, "", "Zz memo"],
			[w.memo_b, "", "", "", "", "", "", 9, "Zz memo"],
		]

	def test_rows_are_checked_completed_and_put_in_their_table(self):
		found = sheet.read(COMPANY, self.good())
		self.assertEqual(found["errors"], [])
		self.assertEqual((found["debit"], found["credit"]), (1500, 1500))
		self.assertEqual((found["memorandum_debit"], found["memorandum_credit"]), (9, 9))
		first = found["accounts"][0]
		self.assertEqual(first["tafsili_1"], self.w.person)
		self.assertEqual((first["debit"], first["debit_in_account_currency"]), (1500, 1500))
		self.assertEqual(found["memorandum_accounts"][0]["remark"], "Zz memo")
		# Added to a voucher as they are, they are what saving would make of them.
		doc = frappe.new_doc("Journal Entry")
		doc.update({"company": COMPANY, "posting_date": nowdate(), "voucher_type": "Journal Entry"})
		for table in copying.TABLES:
			for values in found[table]:
				doc.append(table, values)
		doc.insert()
		doc.submit()
		for row, values in zip(doc.accounts, found["accounts"], strict=True):
			self.assertEqual({key: row.get(key) for key in values}, values)

	def test_a_row_with_a_problem_is_named(self):
		w = self.w
		found = sheet.read(
			COMPANY,
			[
				PERSIAN,
				[w.receivable, "", "", "", "", "", 5, "", ""],  # 2: no party
				["999999-none", "", "", "", "", "", 5, "", ""],  # 3: no such account
				[w.capital, "", "", "", "", "", 5, 5, ""],  # 4: both sides
				[w.capital, "", "", "", "", "", "abc", "", ""],  # 5: no number
				[w.capital, "", "", "", "", "", "nan", "", ""],  # 6: no number either
				[w.capital, "", "", "", "", "no center", 5, "", ""],  # 7: no such cost center
				[w.capital, "9601/1", "", "", "", "", 5, "", ""],  # 8: the account has no layer
				[w.memo_a, "", "", "Customer", w.customer, "", 5, "", ""],  # 9: a party on a memorandum row
				[w.capital, "", "", "Zz nobody", "Zz", "", 5, "", ""],  # 10: no such party type
				[w.capital, "", "", "", "", "", 5, "", ""],  # 11: fine
			],
		)
		self.assertEqual([error["row"] for error in found["errors"]], [2, 3, 4, 5, 6, 7, 8, 9, 10])
		self.assertEqual(len(found["accounts"]), 1)

	def test_persian_digits_in_a_name_or_a_description_stay(self):
		w = self.w
		frappe.db.set_value("Customer", w.customer, "customer_name", "Zz مشتری ۲")
		frappe.db.set_value("Cost Center", w.center, "cost_center_name", "Zz انبار ۲")
		found = sheet.read(
			COMPANY,
			[
				PERSIAN,
				[w.receivable, "", "", "Customer", "Zz مشتری ۲", "Zz انبار ۲", 5, "", "بابت فاکتور ۱۲"],
				[w.income, "", "", "", "", "Zz انبار ۲", "", "۵", "بابت فاکتور 12"],
			],
		)
		self.assertEqual(found["errors"], [])
		first, second = found["accounts"]
		self.assertEqual((first["party"], first["cost_center"]), (w.customer, w.center))
		self.assertEqual(first["user_remark"], "بابت فاکتور ۱۲")
		self.assertEqual((second["user_remark"], second["credit"]), ("بابت فاکتور 12", 5))

	def test_a_foreign_currency_account_is_entered_by_hand(self):
		frappe.db.set_value("Account", self.w.capital, "account_currency", "USD")
		found = sheet.read(COMPANY, [PERSIAN, [self.w.capital, "", "", "", "", "", 5, "", ""]])
		self.assertIn("by hand", found["errors"][0]["message"])

	def test_a_vouchers_rows_come_back_as_they_were(self):
		original = self.w.sale(1000)
		for code in ("en", "fa"):
			with self.subTest(language=code), language(code):
				rows = sheet.write(
					COMPANY,
					[row.as_dict() for row in original.accounts],
					[row.as_dict() for row in original.memorandum_accounts],
				)
				found = sheet.read(COMPANY, rows)
				self.assertEqual(found["errors"], [])
				for table in copying.TABLES:
					for row, values in zip(original.get(table), found[table], strict=True):
						for key in (
							"account",
							"debit",
							"credit",
							"user_remark",
							"remark",
							"party",
							"tafsili_1",
						):
							self.assertEqual(values.get(key) or None, row.get(key) or None, (table, key))

	def test_the_file_is_read_without_being_kept(self):
		before = frappe.db.count("File")
		api.download_sheet(
			COMPANY, json.dumps([{"account": self.w.cash, "debit": 12, "user_remark": "=1+1"}])
		)
		content = base64.b64encode(frappe.response["filecontent"]).decode()
		found = api.read_sheet(COMPANY, f"data:application/xlsx;base64,{content}")
		self.assertEqual(found["accounts"][0]["user_remark"], "=1+1")
		self.assertEqual(frappe.db.count("File"), before)
		for wrong in ("not base64!", base64.b64encode(b"a text file").decode()):
			self.refused("cannot be read", api.read_sheet, COMPANY, wrong)
		with patch("frappe.core.api.file.get_max_file_size", return_value=10):
			self.refused("too large", api.read_sheet, COMPANY, content)
