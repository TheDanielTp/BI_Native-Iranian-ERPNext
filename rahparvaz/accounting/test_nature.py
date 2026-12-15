"""Account nature and its control during the year (HK-A3), on synthetic books.

Run with ``bench --site <site> run-tests --module rahparvaz.accounting.test_nature``; everything is created inside the test
and rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import cint

from rahparvaz.accounting import nature
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.tafsili.convert import set_account_layers
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year

COMPANY = "_Test Rahparvaz Nature"
ABBR = "_TRNA"
YEAR = "_Test RP Nature 1469"


def _group_account(name, parent, **values):
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": name,
				"parent_account": parent,
				"is_group": 1,
				**values,
			}
		)
		.insert()
		.name
	)


def _ledger_account(name, parent, **values):
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": name,
				"parent_account": parent,
				**values,
			}
		)
		.insert()
		.name
	)


def _post(rows, day=10, submit=True, flags=None):
	cost_center = frappe.get_cached_value("Company", COMPANY, "cost_center")
	entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": COMPANY,
			"voucher_type": "Journal Entry",
			"posting_date": from_jalali(1469, 3, day),
			"accounts": [{"cost_center": cost_center, **row} for row in rows],
		}
	)
	for key, value in (flags or {}).items():
		entry.flags[key] = value
	entry.insert()
	if submit:
		entry.submit()
	return entry


def _refused(test, rows, day=10):
	"""Assert that posting ``rows`` is refused. A request rolls a refused submit back; a test does it with a savepoint."""
	frappe.db.savepoint("refused_posting")
	try:
		with test.assertRaises(frappe.ValidationError):
			_post(rows, day=day)
	finally:
		frappe.db.rollback(save_point="refused_posting")


def _dr(account, amount, **extra):
	return {"account": account, "debit_in_account_currency": amount, **extra}


def _cr(account, amount, **extra):
	return {"account": account, "credit_in_account_currency": amount, **extra}


class NatureTestCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, ABBR)
		make_jalali_year(YEAR, 1469, [COMPANY])
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		current_assets = frappe.db.get_value(
			"Account",
			{"company": COMPANY, "is_group": 1, "root_type": "Asset", "account_type": "Current Asset"},
		) or frappe.db.get_value(
			"Account", {"company": COMPANY, "is_group": 1, "root_type": "Asset"}, order_by="lft desc"
		)
		cls.kol = _group_account(
			"_Test Nature Kol",
			current_assets,
			**{nature.NATURE_FIELD: nature.DEBIT, nature.CONTROL_FIELD: nature.BLOCK},
		)
		cls.moein = _ledger_account("_Test Nature Moein", cls.kol)

	def setUp(self):
		frappe.db.savepoint("nature_test")
		nature.clear_cache()
		frappe.local.message_log = []

	def tearDown(self):
		frappe.db.rollback(save_point="nature_test")
		nature.clear_cache()

	def set_control(self, account, **values):
		doc = frappe.get_doc("Account", account)
		doc.update(values)
		doc.save()
		nature.clear_cache()

	def messages(self):
		return " ".join(str(message) for message in frappe.local.message_log or [])


class TestInheritance(NatureTestCase):
	def test_a_change_of_nature_alone_is_not_a_change_of_the_chart(self):
		# ERPNext refuses any change to a child company's account that the parent company lacks; nature settings are not
		# part of the chart, as the category is not.
		from rahparvaz.financial_reporting.inheritance import allow_classification_in_child_company

		doc = frappe.get_doc("Account", self.moein)
		doc._doc_before_save = frappe.get_doc("Account", self.moein)
		doc.set(nature.CONTROL_FIELD, nature.WARN)
		doc.set(nature.OWN_FIELD, 1)
		allow_classification_in_child_company(doc)
		self.assertTrue(doc.flags.ignore_root_company_validation)
		doc.account_name = doc.account_name + " renamed"
		allow_classification_in_child_company(doc)
		self.assertFalse(doc.flags.ignore_root_company_validation)

	def test_a_moein_takes_its_kols_settings(self):
		values = frappe.db.get_value(
			"Account", self.moein, [nature.NATURE_FIELD, nature.CONTROL_FIELD, nature.OWN_FIELD], as_dict=True
		)
		self.assertEqual(values[nature.NATURE_FIELD], nature.DEBIT)
		self.assertEqual(values[nature.CONTROL_FIELD], nature.BLOCK)
		self.assertFalse(cint(values[nature.OWN_FIELD]))

	def test_own_settings_stay_until_unticked(self):
		other = _ledger_account("_Test Nature Own", self.kol)
		self.set_control(other, **{nature.CONTROL_FIELD: nature.WARN})
		self.assertTrue(cint(frappe.db.get_value("Account", other, nature.OWN_FIELD)))
		self.set_control(self.kol, **{nature.CONTROL_FIELD: ""})
		self.assertEqual(frappe.db.get_value("Account", other, nature.CONTROL_FIELD), nature.WARN)
		self.assertFalse(frappe.db.get_value("Account", self.moein, nature.CONTROL_FIELD))
		self.set_control(other, **{nature.OWN_FIELD: 0})
		self.assertFalse(frappe.db.get_value("Account", other, nature.CONTROL_FIELD))
		self.set_control(self.kol, **{nature.CONTROL_FIELD: nature.BLOCK})


class TestControl(NatureTestCase):
	def test_block_refuses_a_contrary_balance(self):
		_refused(self, [_dr(self.cash, 100), _cr(self.moein, 100)])
		self.assertEqual(nature.balance(self.moein, from_jalali(1469, 12, 29)), 0)

	def test_a_posting_that_stays_on_the_right_side_passes(self):
		_post([_dr(self.moein, 300), _cr(self.cash, 300)], day=1)
		_post([_dr(self.cash, 100), _cr(self.moein, 100)], day=2)
		self.assertEqual(nature.balance(self.moein, from_jalali(1469, 12, 29)), 200)

	def test_two_rows_of_one_voucher_are_seen_together(self):
		# Debit and credit on the same account in one voucher: checked once, after both rows exist.
		other = _ledger_account("_Test Nature Same", self.kol)
		_post([_cr(self.moein, 50), _dr(other, 50), _dr(self.moein, 50), _cr(other, 50)])

	def test_warn_posts_with_a_message(self):
		warned = _ledger_account("_Test Nature Warn", self.kol)
		self.set_control(warned, **{nature.CONTROL_FIELD: nature.WARN})
		entry = _post([_dr(self.cash, 70), _cr(warned, 70)])
		self.assertEqual(entry.docstatus, 1)
		self.assertIn("_Test Nature Warn", self.messages())

	def test_a_dry_run_collects_the_warnings_instead_of_showing_them(self):
		warned = _ledger_account("_Test Nature Collected", self.kol)
		self.set_control(warned, **{nature.CONTROL_FIELD: nature.WARN})
		warnings = []
		entry = _post([_dr(self.cash, 70), _cr(warned, 70)], flags={nature.WARNINGS_FLAG: warnings})
		self.assertEqual(entry.docstatus, 1)
		self.assertNotIn("_Test Nature Collected", self.messages())
		self.assertEqual(len(warnings), 1)
		account, leaf, side, amount, message = warnings[0]
		self.assertEqual((account, leaf, side, amount), (warned, None, nature.DEBIT, -70))
		self.assertIn("_Test Nature Collected", message)

	def test_a_dry_run_is_still_refused_by_a_block_and_learns_the_warnings(self):
		warned = _ledger_account("_Test Nature Collected Too", self.kol)
		self.set_control(warned, **{nature.CONTROL_FIELD: nature.WARN})
		warnings = []
		frappe.db.savepoint("refused_dry_run")
		try:
			with self.assertRaises(frappe.ValidationError):
				_post(
					[_dr(self.cash, 150), _cr(self.moein, 100), _cr(warned, 50)],
					flags={nature.WARNINGS_FLAG: warnings},
				)
		finally:
			frappe.db.rollback(save_point="refused_dry_run")
		self.assertEqual([row[0] for row in warnings], [warned])

	def test_no_control_lets_it_pass_silently(self):
		free = _ledger_account("_Test Nature Free", self.kol)
		self.set_control(free, **{nature.CONTROL_FIELD: ""})
		_post([_dr(self.cash, 40), _cr(free, 40)])
		self.assertNotIn("_Test Nature Free", self.messages())


class TestExemptions(NatureTestCase):
	def test_imports_pass(self):
		frappe.flags.in_import = True
		try:
			entry = _post([_dr(self.cash, 20), _cr(self.moein, 20)])
		finally:
			frappe.flags.in_import = False
		self.assertEqual(entry.docstatus, 1)

	def test_the_year_end_tools_own_vouchers_pass(self):
		entry = _post([_dr(self.cash, 30), _cr(self.moein, 30)], flags={"from_year_end": True})
		self.assertEqual(entry.docstatus, 1)

	def test_a_cancel_only_warns(self):
		positive = _ledger_account("_Test Nature Cancel", self.kol)
		self.set_control(positive, **{nature.CONTROL_FIELD: ""})
		first = _post([_dr(positive, 100), _cr(self.cash, 100)], day=1)
		_post([_dr(self.cash, 100), _cr(positive, 100)], day=2)
		self.set_control(positive, **{nature.CONTROL_FIELD: nature.BLOCK})
		frappe.local.message_log = []
		first.cancel()
		self.assertEqual(first.docstatus, 2)
		self.assertIn("_Test Nature Cancel", self.messages())

	def test_a_cancel_collects_into_the_list_when_given_one(self):
		positive = _ledger_account("_Test Nature Cancel Collected", self.kol)
		self.set_control(positive, **{nature.CONTROL_FIELD: ""})
		first = _post([_dr(positive, 100), _cr(self.cash, 100)], day=1)
		_post([_dr(self.cash, 100), _cr(positive, 100)], day=2)
		self.set_control(positive, **{nature.CONTROL_FIELD: nature.BLOCK})
		frappe.local.message_log = []
		warnings = []
		first.flags[nature.WARNINGS_FLAG] = warnings
		first.cancel()
		self.assertEqual(first.docstatus, 2)
		self.assertNotIn("_Test Nature Cancel Collected", self.messages())
		self.assertEqual([row[0] for row in warnings], [positive])


class PerTafsiliCase(NatureTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.group = frappe.get_doc(
			{
				"doctype": "Tafsili Group",
				"company": COMPANY,
				"group_code": "93",
				"group_title": "_Test Nature People",
			}
		).insert()
		cls.leaves = [
			frappe.get_doc(
				{
					"doctype": "Tafsili Leaf",
					"company": COMPANY,
					"tafsili_group": cls.group.name,
					"leaf_title": title,
				}
			)
			.insert()
			.name
			for title in ("_Test Nature A", "_Test Nature B")
		]
		cls.people = _ledger_account("_Test Nature People", cls.kol)
		account = frappe.get_doc("Account", cls.people)
		set_account_layers(
			account,
			[
				{
					"layer_number": 1,
					"mandatory": 0,
					"restriction_type": "Entire Group",
					"tafsili_group": cls.group.name,
				}
			],
		)
		account.update({nature.GROUP_FIELD: cls.group.name})
		account.save()
		nature.clear_cache()


class TestPerTafsili(PerTafsiliCase):
	def test_a_contrary_leaf_is_refused_though_the_account_is_on_its_side(self):
		a, b = self.leaves
		_post([_dr(self.people, 500, tafsili_1=a), _cr(self.cash, 500)], day=1)
		_refused(self, [_dr(self.cash, 100), _cr(self.people, 100, tafsili_1=b)], day=2)
		self.assertEqual(nature.balance(self.people, from_jalali(1469, 12, 29)), 500)

	def test_a_row_without_a_leaf_is_checked_at_the_account(self):
		a = self.leaves[0]
		_post([_dr(self.people, 200, tafsili_1=a), _cr(self.cash, 200)], day=1)
		_post([_dr(self.cash, 150), _cr(self.people, 150)], day=2)
		_refused(self, [_dr(self.cash, 100), _cr(self.people, 100)], day=3)

	def test_the_contrary_rows_name_the_leaf(self):
		a, b = self.leaves
		self.set_control(self.people, **{nature.CONTROL_FIELD: nature.WARN})
		_post([_dr(self.people, 100, tafsili_1=a), _cr(self.cash, 100)], day=1)
		entry = _post([_dr(self.cash, 60), _cr(self.people, 60, tafsili_1=b)], day=2)
		found = nature.contrary_rows(entry)
		self.assertEqual([(row[0], row[1]) for row in found], [(self.people, b)])
		self.set_control(self.people, **{nature.CONTROL_FIELD: nature.BLOCK})


class TestSettingsValidation(NatureTestCase):
	def test_a_counter_account_of_another_company_is_refused(self):
		other_company = make_company("_Test Rahparvaz Nature Other", "_TRNO")
		foreign = ledger_account(other_company, account_type="Cash")
		doc = frappe.get_doc("Account", self.moein)
		doc.set(nature.COUNTER_FIELD, foreign)
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_memorandum_accounts_take_no_nature(self):
		doc = frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": "_Test Nature Memo",
				"parent_account": self.kol,
				"is_memorandum": 1,
			}
		)
		if not frappe.get_meta("Account").has_field("is_memorandum"):
			self.skipTest("no memorandum flag on this site")
		try:
			doc.insert()
		except frappe.ValidationError:
			self.skipTest("a memorandum account cannot sit under this Kol here")
		self.assertFalse(doc.get(nature.NATURE_FIELD))


class TestContraryReport(NatureTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.loose = _ledger_account("_Test Nature Report", cls.kol)
		doc = frappe.get_doc("Account", cls.loose)
		doc.set(nature.CONTROL_FIELD, "")
		doc.save()
		nature.clear_cache()
		# Debit 100 on day 1, credit 150 on day 5, debit 100 on day 10: on the wrong side from day 5 to day 9.
		_post([_dr(cls.loose, 100), _cr(cls.cash, 100)], day=1)
		_post([_dr(cls.cash, 150), _cr(cls.loose, 150)], day=5)
		_post([_dr(cls.loose, 100), _cr(cls.cash, 100)], day=10)

	def run_report(self, **values):
		from rahparvaz.rah_parvaz.report.contrary_nature_balances.contrary_nature_balances import execute

		filters = frappe._dict(company=COMPANY, to_date=from_jalali(1469, 3, 7), account=self.loose)
		filters.update(values)
		return execute(filters)[1]

	def test_the_end_of_period_balance_on_the_wrong_side_is_listed(self):
		rows = self.run_report()
		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0]["credit"], 50)
		self.assertEqual(rows[0]["contrary_amount"], 50)

	def test_a_balance_back_on_its_side_is_not_listed_at_the_end(self):
		self.assertEqual(self.run_report(to_date=from_jalali(1469, 3, 20)), [])

	def test_any_day_finds_the_contrary_days(self):
		rows = self.run_report(
			basis="Any Day", from_date=from_jalali(1469, 3, 1), to_date=from_jalali(1469, 3, 20)
		)
		self.assertEqual(len(rows), 1)
		row = rows[0]
		self.assertEqual(row["first_contrary_date"], from_jalali(1469, 3, 5))
		self.assertEqual(row["largest_contrary"], 50)
		self.assertEqual(row["contrary_days"], 5)
		self.assertEqual(row["contrary_amount"], 0)

	def test_a_restricted_user_sees_only_permitted_rows(self):
		from unittest.mock import patch

		# A user permission condition as Frappe writes it, standing in for e.g. a cost center one: only day 1 is visible,
		# where the balance is on its side.
		condition = f"`tabGL Entry`.`posting_date` <= '{from_jalali(1469, 3, 1)}'"
		with patch("rahparvaz.utils.permissions.build_match_conditions", return_value=condition):
			self.assertEqual(self.run_report(), [])


class TestContraryReportPerTafsili(PerTafsiliCase):
	def test_the_report_lists_the_contrary_leaf(self):
		from rahparvaz.rah_parvaz.report.contrary_nature_balances.contrary_nature_balances import execute

		a, b = self.leaves
		self.set_control(self.people, **{nature.CONTROL_FIELD: ""})
		_post([_dr(self.people, 100, tafsili_1=a), _cr(self.cash, 100)], day=1)
		_post([_dr(self.cash, 60), _cr(self.people, 60, tafsili_1=b)], day=2)
		filters = frappe._dict(company=COMPANY, to_date=from_jalali(1469, 3, 7), account=self.people)
		rows = execute(filters)[1]
		self.assertEqual([(row["account"], row["tafsili"]) for row in rows], [(self.people, b)])
		self.assertEqual(execute(frappe._dict(filters, level="Account Only"))[1], [])
		self.set_control(self.people, **{nature.CONTROL_FIELD: nature.BLOCK})


class TestAccountForm(IntegrationTestCase):
	def test_the_nature_section_holds_the_nature_fields_and_nothing_of_erpnext(self):
		# A collapsed section that takes in ERPNext's own fields hides them; one placed in the wrong spot leaves the nature
		# fields in another section. Hidden fields (the Tafsili tables) may sit anywhere.
		nature_fields = {*nature.INHERITED_FIELDS, nature.OWN_FIELD, "rahparvaz_nature_column"}
		section, found = None, {}
		for field in frappe.get_meta("Account").fields:
			if field.fieldtype == "Section Break":
				section = field.fieldname
			elif not field.hidden:
				found[field.fieldname] = section
		self.assertEqual(
			{name for name, owner in found.items() if owner == "rahparvaz_nature_section"}, nature_fields
		)
		for name in ("account_type", "tax_rate", "freeze_account", "balance_must_be", "include_in_gross"):
			self.assertNotEqual(found.get(name), "rahparvaz_nature_section", name)
