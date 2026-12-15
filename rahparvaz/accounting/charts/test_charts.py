"""Chart templates and the company made from one (HK-A11)."""

import inspect

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase

from rahparvaz.accounting import charts
from rahparvaz.accounting.charts import setup

COMPANY = "_Test Rahparvaz Chart"
ABBR = "_TRCH"
TRADING = "سرفصل حساب‌های ایرانی - بازرگانی"


def make_company(name, abbr, chart, country="Iran", currency="IRR"):
	if frappe.db.exists("Company", name):
		return frappe.get_doc("Company", name)
	return frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": name,
			"abbr": abbr,
			"country": country,
			"default_currency": currency,
			"enable_perpetual_inventory": 1,
			"create_chart_of_accounts_based_on": "Standard Template",
			"chart_of_accounts": chart,
		}
	).insert()


def numbered(company):
	return dict(
		frappe.get_all(
			"Account",
			filters={"company": company},
			fields=["account_number", "name"],
			as_list=True,
			limit_page_length=0,
		)
	)


def roles_of(template):
	return {
		role: account["number"]
		for account in charts.walk(template["accounts"])
		for role in account.get("roles") or ()
	}


class TestTemplates(IntegrationTestCase):
	def test_every_template_is_sound(self):
		self.assertEqual(len(charts.template_names("Iran")), 4)
		for name in charts.template_names():
			with self.subTest(template=name):
				self.assertEqual(charts.problems(charts.get_template(name)), [])

	def test_every_template_has_the_roles_creation_needs(self):
		needed = {
			"default_receivable_account",
			"default_payable_account",
			"default_cash_account",
			"default_income_account",
			"default_expense_account",
			"round_off_account",
			"write_off_account",
			"exchange_gain_loss_account",
			"default_inventory_account",
			"stock_received_but_not_billed",
			"stock_adjustment_account",
			"default_payroll_payable_account",
			"default_employee_advance_account",
			*charts.CHEQUE_ROLES,
			# Without it HRMS would make its own «Expense Claims» account (L-19).
			charts.EXPENSE_CLAIM_ROLE,
			*charts.STORED_ROLES,
		}
		for name in charts.template_names():
			with self.subTest(template=name):
				template = charts.get_template(name)
				self.assertEqual(needed - set(roles_of(template)), set())
				# ERPNext's wizard puts the bank account it is given under the one Bank-type group of an asset root.
				banks = [
					account["number"]
					for account, _parent, values in charts.effective(template["accounts"])
					if charts.is_group(account) and account.get("account_type") == "Bank"
				]
				self.assertEqual(len(banks), 1)

	def test_the_list_offers_ours_first_and_erpnexts_after(self):
		from erpnext.accounts.doctype.account.chart_of_accounts.chart_of_accounts import (
			get_charts_for_country as erpnext_charts,
		)

		offered = setup.get_charts_for_country("Iran", with_standard=True)
		self.assertEqual(offered[:4], charts.template_names("Iran"))
		# The wizard selects the first: the general one.
		self.assertEqual(offered[0], TRADING)
		self.assertEqual(offered[4:], erpnext_charts("Iran", True))
		self.assertEqual(setup.get_charts_for_country("Germany"), erpnext_charts("Germany"))

	def test_the_preview_shows_our_tree(self):
		roots = setup.get_coa("Account", _("All Accounts"), chart=TRADING)
		self.assertEqual(
			[root["value"] for root in roots][:2], ["1 - دارایی‌های غیرجاری", "2 - دارایی‌های جاری"]
		)
		self.assertEqual(len(roots), 9)
		# The dialog expands a node without naming the chart again.
		kols = setup.get_coa("Account", roots[1]["value"])
		self.assertIn("201 - موجودی نقد", [kol["value"] for kol in kols])
		self.assertTrue(setup.get_coa("Account", _("All Accounts"), chart="Standard"))


class TestCompanyFromTemplate(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = make_company(COMPANY, ABBR, TRADING)
		cls.template = charts.get_template(TRADING)
		cls.accounts = numbered(COMPANY)

	def test_the_chart_is_the_templates(self):
		rows = charts.effective(self.template["accounts"])
		self.assertEqual(set(self.accounts), {account["number"] for account, _parent, _values in rows})
		for account, parent, values in rows:
			stored = frappe.db.get_value(
				"Account",
				self.accounts[account["number"]],
				["is_group", "account_type", "root_type", "parent_account", "account_currency"],
				as_dict=True,
			)
			with self.subTest(account=account["number"]):
				self.assertEqual(stored.is_group, int(charts.is_group(account)))
				self.assertEqual(stored.account_type or None, account.get("account_type"))
				self.assertEqual(stored.root_type, values["root_type"])
				self.assertEqual(stored.parent_account, self.accounts.get(parent))
				self.assertEqual(stored.account_currency, "IRR")

	def test_each_account_carries_the_templates_settings(self):
		meta = frappe.get_meta("Account")
		for number, values in setup.settings_of(self.template).items():
			fields = [field for field in values if meta.has_field(field)]
			stored = frappe.db.get_value("Account", self.accounts[number], fields, as_dict=True)
			with self.subTest(account=number):
				self.assertEqual(
					{field: stored[field] or None for field in fields}, {f: values[f] or None for f in fields}
				)

	def test_group_9_is_memorandum_and_nothing_else_is(self):
		flagged = set(
			frappe.get_all("Account", {"company": COMPANY, "is_memorandum": 1}, pluck="account_number")
		)
		self.assertEqual(flagged, {number for number in self.accounts if number.startswith("9")})

	def test_the_classification_review_is_empty(self):
		from rahparvaz.financial_reporting.classification import NATURE_FIELD

		for row in frappe.get_all(
			"Account",
			filters={"company": COMPANY, "is_group": 0, "root_type": ("in", ("Income", "Expense"))},
			fields=["account_number", "root_type", "account_category", NATURE_FIELD],
		):
			with self.subTest(account=row.account_number):
				self.assertTrue(row.account_category)
				if row.root_type == "Expense":
					self.assertTrue(row[NATURE_FIELD])

	def test_every_account_cash_can_move_against_has_a_cash_flow_item(self):
		from rahparvaz.financial_reporting import cash_flow

		missing = frappe.get_all(
			"Account",
			filters={
				"company": COMPANY,
				"is_group": 0,
				"is_memorandum": 0,
				"account_type": ("not in", cash_flow.CASH_ACCOUNT_TYPES),
				cash_flow.ITEM_FIELD: ("is", "not set"),
			},
			pluck="account_number",
		)
		self.assertEqual(missing, [])

	def test_nothing_of_erpnexts_seed(self):
		for name in (_("Expense Claims"), "Expense Claims", "VAT", _("Duties and Taxes"), "Duties and Taxes"):
			self.assertFalse(frappe.db.exists("Account", {"company": COMPANY, "account_name": name}), name)
		for doctype in (
			"Sales Taxes and Charges Template",
			"Purchase Taxes and Charges Template",
			"Item Tax Template",
		):
			self.assertFalse(frappe.db.exists(doctype, {"company": COMPANY}), doctype)

	def test_the_defaults_come_from_the_roles(self):
		company = frappe.get_doc("Company", COMPANY)
		for role, number in roles_of(self.template).items():
			if role not in charts.COMPANY_ROLES or not company.meta.has_field(role):
				continue
			with self.subTest(role=role):
				self.assertEqual(company.get(role), self.accounts[number])
		self.assertEqual(company.cost_center, f"{_('Main')} - {ABBR}")

	def test_the_cash_mode_of_payment_has_the_cash_account(self):
		cash = frappe.db.get_value("Mode of Payment", {"type": "Cash"}, "name")
		if not cash:
			self.skipTest("no Cash mode of payment")
		self.assertEqual(
			frappe.db.get_value(
				"Mode of Payment Account", {"parent": cash, "company": COMPANY}, "default_account"
			),
			self.accounts["20101"],
		)

	def test_cheque_settings_and_expense_claim_types_use_the_template(self):
		rows = {
			row.role: row.account
			for row in frappe.get_single("Cheque Settings").accounts
			if row.company == COMPANY
		}
		self.assertEqual(
			rows,
			{
				"Notes Receivable": self.accounts["20302"],
				"Notes In Collection": self.accounts["20303"],
				"Returned Cheques": self.accounts["20304"],
				"Notes Payable": self.accounts["50102"],
			},
		)
		if frappe.db.exists("DocType", "Expense Claim Type"):
			for claim_type in frappe.get_all("Expense Claim Type", pluck="name"):
				self.assertEqual(
					frappe.db.get_value(
						"Expense Claim Account", {"parent": claim_type, "company": COMPANY}, "default_account"
					),
					self.accounts["80218"],
				)

	def test_warehouses_are_made(self):
		self.assertEqual(frappe.db.count("Warehouse", {"company": COMPANY}), 5)
		self.assertTrue(frappe.get_cached_value("Company", COMPANY, "default_warehouse"))

	def test_erpnexts_flag_is_restored(self):
		self.assertFalse(frappe.local.flags.ignore_chart_of_accounts)

	def test_hrms_hooks_after_ours_change_nothing(self):
		if "hrms" not in frappe.get_installed_apps():
			self.skipTest("HRMS is not installed")
		from hrms.overrides.company import set_default_hr_accounts, set_expense_claim_type_accounts

		before = frappe.db.count("Account", {"company": COMPANY})
		company = frappe.get_doc("Company", COMPANY)
		set_default_hr_accounts(company)
		set_expense_claim_type_accounts(company)
		self.assertEqual(frappe.db.count("Account", {"company": COMPANY}), before)
		self.assertEqual(company.default_payroll_payable_account, self.accounts["50201"])

	def test_the_wizards_bank_account_lands_in_the_bank_group(self):
		from erpnext.setup.setup_wizard.operations.install_fixtures import create_bank_account

		frappe.db.savepoint("chart_bank")
		try:
			account = create_bank_account({"company_name": COMPANY, "bank_account": "بانک آزمایشی"})
			self.assertEqual(account.parent_account, self.accounts["20103"])
		finally:
			frappe.db.rollback(save_point="chart_bank")

	def test_stored_roles_are_kept_once_per_company(self):
		doc = frappe.get_doc("Account", self.accounts["30902"])
		doc.set(charts.ROLE_FIELD, "Retained Earnings")
		self.assertRaises(frappe.ValidationError, doc.save)
		frappe.clear_messages()


class TestOtherCompanies(IntegrationTestCase):
	def test_every_template_builds_its_chart(self):
		for index, name in enumerate(charts.template_names("Iran")):
			if name == TRADING:
				continue
			with self.subTest(template=name):
				frappe.db.savepoint("chart_other")
				try:
					company = make_company(f"_Test Rahparvaz Chart {index}", f"_TRC{index}", name)
					template = charts.get_template(name)
					self.assertEqual(
						set(numbered(company.name)),
						{account["number"] for account in charts.walk(template["accounts"])},
					)
					self.assertFalse(frappe.local.flags.ignore_chart_of_accounts)
				finally:
					frappe.db.rollback(save_point="chart_other")

	def test_a_company_with_an_erpnext_chart_after_ours_still_gets_it(self):
		make_company(COMPANY, ABBR, TRADING)
		frappe.db.savepoint("chart_standard")
		try:
			company = make_company("_Test Rahparvaz Chart Standard", "_TRCS", "Standard")
			self.assertTrue(frappe.db.count("Account", {"company": company.name}) > 20)
			self.assertTrue(company.default_receivable_account)
		finally:
			frappe.db.rollback(save_point="chart_standard")


class TestContract(IntegrationTestCase):
	"""What the creation relies on in ERPNext and HRMS. A failure here after an upgrade says which assumption broke."""

	def test_create_charts_still_takes_a_custom_chart(self):
		from erpnext.accounts.doctype.account.chart_of_accounts import chart_of_accounts as coa

		self.assertIn("custom_chart", inspect.signature(coa.create_charts).parameters)
		self.assertTrue(
			{"account_number", "account_type", "root_type", "is_group"}
			<= set(coa.get_chart_metadata_fields()),
			"create_charts no longer reads the keys our tree gives it",
		)

	def test_the_overridden_methods_keep_their_signatures(self):
		from erpnext.accounts.doctype.account.chart_of_accounts import chart_of_accounts as coa
		from erpnext.accounts.utils import get_coa

		for theirs, ours in (
			(coa.get_charts_for_country, setup.get_charts_for_country),
			(get_coa, setup.get_coa),
		):
			self.assertEqual(
				list(inspect.signature(theirs).parameters),
				list(inspect.signature(ours).parameters),
				theirs.__name__,
			)

	def test_company_creation_still_honours_the_flag(self):
		from erpnext.setup.doctype.company.company import Company

		source = inspect.getsource(Company.on_update)
		self.assertGreaterEqual(
			source.count("ignore_chart_of_accounts"),
			2,
			"Company.on_update no longer gates the chart and the defaults",
		)
		for method in ("create_default_warehouses", "set_default_accounts", "set_mode_of_payment_account"):
			self.assertTrue(callable(getattr(Company, method, None)), method)

	def test_hrms_hooks_still_honour_the_flag_or_a_filled_field(self):
		if "hrms" not in frappe.get_installed_apps():
			self.skipTest("HRMS is not installed")
		from hrms.overrides import company

		for hook in (company.set_default_hr_accounts, company.set_expense_claim_type_accounts):
			self.assertIn("ignore_chart_of_accounts", inspect.getsource(hook), hook.__name__)
		self.assertIn(
			"if not doc.default_payroll_payable_account", inspect.getsource(company.set_default_hr_accounts)
		)
		self.assertIn(
			'frappe.db.exists("Expense Claim Account"',
			inspect.getsource(company.set_expense_claim_type_accounts),
		)
