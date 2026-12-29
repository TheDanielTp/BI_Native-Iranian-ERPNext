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
		from rahparvaz.accounting.charts import vat

		for name in (_("Expense Claims"), "Expense Claims", "VAT", _("Duties and Taxes"), "Duties and Taxes"):
			self.assertFalse(frappe.db.exists("Account", {"company": COMPANY, "account_name": name}), name)
		# Only our VAT templates (no «Iran Tax» at 7%).
		titles = set(vat.titles(vat.rate_on()).values())
		for doctype in (vat.SALES, vat.PURCHASE, vat.ITEM):
			for title in frappe.get_all(doctype, filters={"company": COMPANY}, pluck="title"):
				self.assertIn(title, titles, doctype)

	def test_the_vat_setup(self):
		from rahparvaz.accounting.charts import vat

		rate = vat.rate_on()
		self.assertEqual(rate, 10)
		title = vat.titles(rate)
		self.assertEqual(
			vat.default_rate(COMPANY, vat.SALES, self.accounts["50204"]), (f"{title['sales']} - {ABBR}", 10)
		)
		self.assertEqual(
			vat.default_rate(COMPANY, vat.PURCHASE, self.accounts["20404"]),
			(f"{title['purchase']} - {ABBR}", 10),
		)
		non_recoverable = frappe.get_doc(vat.PURCHASE, f"{title['non_recoverable']} - {ABBR}")
		self.assertEqual(
			[(row.account_head, row.rate, row.category) for row in non_recoverable.taxes],
			[(self.accounts["80217"], 10, "Total")],
		)
		rules = {
			(rule.tax_type, rule.tax_category): rule.sales_tax_template or rule.purchase_tax_template
			for rule in frappe.get_all(
				"Tax Rule",
				filters={"company": COMPANY},
				fields=["tax_type", "tax_category", "sales_tax_template", "purchase_tax_template"],
			)
		}
		self.assertEqual(
			rules,
			{
				("Sales", vat.FOREIGN): f"{title['export']} - {ABBR}",
				("Purchase", vat.FOREIGN): f"{title['import']} - {ABBR}",
				("Purchase", vat.UNREGISTERED): f"{title['unregistered']} - {ABBR}",
			},
		)
		for name in rules.values():
			doctype = vat.SALES if frappe.db.exists(vat.SALES, name) else vat.PURCHASE
			self.assertFalse(frappe.get_doc(doctype, name).taxes, name)
		exempt = frappe.get_doc(vat.ITEM, {"company": COMPANY, "title": title["exempt"]})
		self.assertEqual(
			sorted((row.tax_type, row.tax_rate) for row in exempt.taxes),
			sorted([(self.accounts["50204"], 0), (self.accounts["20404"], 0)]),
		)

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
				"Cheques in Legal Action": self.accounts["20308"],
				"Written-Off Cheques": self.accounts["80302"],
				"Long-Term Notes Receivable": self.accounts["10601"],
				"Long-Term Notes In Collection": self.accounts["10605"],
				"Long-Term Notes Payable": self.accounts["40101"],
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


class TestReadiness(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, ABBR, TRADING)
		cls.accounts = numbered(COMPANY)

	def setUp(self):
		frappe.db.savepoint("chart_readiness")

	def tearDown(self):
		frappe.db.rollback(save_point="chart_readiness")
		frappe.clear_messages()

	def test_a_company_from_a_template_is_ready(self):
		from rahparvaz.accounting.charts import readiness

		issues = [
			row["requirement"]
			for row in readiness.requirements(COMPANY)
			if row["status"] in (readiness.MISSING, readiness.WRONG)
		]
		# The fiscal year is the wizard's, not the chart's.
		self.assertEqual(set(issues) - {"Fiscal Year"}, set())

	def test_the_report_lists_every_area(self):
		from rahparvaz.rah_parvaz.report.chart_readiness.chart_readiness import execute

		columns, rows, _message, _chart, summary = execute({"company": COMPANY})
		self.assertTrue(columns and summary)
		areas = {row["area"] for row in rows}
		self.assertTrue(
			{"Company Default Accounts", "Chart of Accounts", "Cheque Settings", "Account Roles"} <= areas
		)

	def test_a_stored_role_moves_to_the_account_it_is_given(self):
		from rahparvaz.accounting.charts import readiness

		readiness.assign_role(COMPANY, "Retained Earnings", self.accounts["30902"])
		self.assertEqual(readiness.role_accounts(COMPANY)["Retained Earnings"], self.accounts["30902"])
		self.assertFalse(frappe.db.get_value("Account", self.accounts["30901"], charts.ROLE_FIELD))

	def test_a_company_role_goes_through_erpnexts_validation(self):
		from rahparvaz.accounting.charts import readiness

		self.assertRaises(
			frappe.ValidationError,
			readiness.assign_role,
			COMPANY,
			"default_receivable_account",
			self.accounts["20302"],
		)

	def test_a_cheque_role_updates_cheque_settings(self):
		from rahparvaz.accounting.charts import readiness

		readiness.assign_role(COMPANY, "returned_cheques", self.accounts["20405"])
		rows = {
			row.role: row.account
			for row in frappe.get_single("Cheque Settings").accounts
			if row.company == COMPANY
		}
		self.assertEqual(rows["Returned Cheques"], self.accounts["20405"])

	def test_the_year_end_closing_takes_its_accounts_from_the_roles(self):
		doc = frappe.new_doc("Year End Closing")
		doc.company = COMPANY
		doc.set_role_accounts()
		self.assertEqual(
			(doc.profit_loss_summary_account, doc.retained_earnings_account, doc.closing_opening_account),
			(self.accounts["31001"], self.accounts["30901"], self.accounts["31002"]),
		)


class TestFirstDocuments(IntegrationTestCase):
	"""A company from a template reaches its first invoice, payment and cheque with no account repair (HK-A11, Done when)."""

	def test_first_invoice_payment_and_cheque(self):
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
		from erpnext.setup.setup_wizard.operations.install_fixtures import create_bank_account
		from frappe.utils import add_days, nowdate

		from rahparvaz.accounting.charts import readiness

		make_company(COMPANY, ABBR, TRADING)
		accounts = numbered(COMPANY)
		frappe.db.savepoint("chart_first_documents")
		try:
			self._fiscal_year()
			# What the wizard's last slide and the first day's master data give: a bank account, a customer, an item.
			bank = create_bank_account({"company_name": COMPANY, "bank_account": "بانک نخستین"})
			bank_account = self._bank_account(bank.name)
			customer = self._customer()
			item = self._item()
			issues = [
				row["requirement"]
				for row in readiness.requirements(COMPANY)
				if row["status"] in (readiness.MISSING, readiness.WRONG)
			]
			self.assertEqual(issues, [])

			invoice = self._sales_invoice(customer, item)
			invoice.submit()
			self.assertEqual(invoice.debit_to, accounts["20301"])
			self.assertEqual(invoice.items[0].income_account, accounts["60101"])
			# The default template: 10% VAT on the VAT Output account.
			self.assertEqual(
				[(row.account_head, row.tax_amount) for row in invoice.taxes], [(accounts["50204"], 100)]
			)
			self.assertEqual(invoice.grand_total, 1100)

			payment = get_payment_entry("Sales Invoice", invoice.name, party_amount=400)
			payment.mode_of_payment = "Cash"
			payment.paid_to = frappe.db.get_value(
				"Mode of Payment Account", {"parent": "Cash", "company": COMPANY}, "default_account"
			)
			payment.paid_amount = payment.received_amount = 400
			payment.references[0].allocated_amount = 400
			payment.reference_no = payment.reference_date = None
			payment.insert()
			payment.submit()
			self.assertEqual(payment.paid_to, accounts["20101"])

			cheque = frappe.get_doc(
				{
					"doctype": "Cheque",
					"company": COMPANY,
					"cheque_type": "Received",
					"cheque_number": "100001",
					"amount": 700,
					"issue_date": nowdate(),
					"transaction_date": nowdate(),
					"due_date": add_days(nowdate(), 30),
					"party_type": "Customer",
					"party": customer,
					"own_bank_account": bank_account,
					"invoices": [
						{
							"reference_doctype": "Sales Invoice",
							"reference_name": invoice.name,
							"allocated_amount": 700,
						}
					],
				}
			).insert()
			cheque.submit()
			self.assertEqual(frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount"), 0)
			cheque.reload()
			self.assertEqual(cheque.run_step("deposit", posting_date=nowdate())["status"], "In Collection")
			self.assertEqual(cheque.run_step("collect")["status"], "Collected")
			self.assertEqual(self._balance(accounts["20302"]), 0)
			self.assertEqual(self._balance(accounts["20303"]), 0)
			self.assertEqual(self._balance(bank.name), 700)
			self.assertEqual(self._balance(accounts["20101"]), 400)
			self.assertEqual(self._balance(accounts["60101"]), -1000)
			self.assertEqual(self._balance(accounts["50204"]), -100)
		finally:
			frappe.db.rollback(save_point="chart_first_documents")

	def test_a_long_term_cheque_is_non_current_until_it_is_moved(self):
		"""HK-T2a: the Statement of Financial Position shows it under the non-current assets or liabilities."""
		from erpnext.accounts.utils import get_fiscal_year
		from frappe.utils import add_months, nowdate

		from rahparvaz.financial_reporting import cash_flow
		from rahparvaz.rah_parvaz.report.iranian_statement_of_financial_position import (
			iranian_statement_of_financial_position as report,
		)

		make_company(COMPANY, ABBR, TRADING)
		accounts = numbered(COMPANY)
		frappe.db.savepoint("chart_long_cheque")
		try:
			self._fiscal_year()
			year = get_fiscal_year(nowdate(), company=COMPANY)[0]
			customer = self._customer()

			def statement():
				rows = report.execute(
					{
						"company": COMPANY,
						"filter_based_on": "Fiscal Year",
						"from_fiscal_year": year,
						"to_fiscal_year": year,
						"periodicity": "Yearly",
						"accumulated_values": 1,
						"include_default_book_entries": 1,
					}
				)
				key = next(c["fieldname"] for c in rows[0] if c.get("fieldtype") == "Currency")
				return {row["account_code"]: row.get(key) for row in rows[1] if row.get("statement_account")}

			cheque = frappe.get_doc(
				{
					"doctype": "Cheque",
					"company": COMPANY,
					"cheque_type": "Received",
					"cheque_number": "100002",
					"amount": 900,
					"issue_date": nowdate(),
					"transaction_date": nowdate(),
					"due_date": add_months(nowdate(), 18),
					"party_type": "Customer",
					"party": customer,
				}
			).insert()
			cheque.submit()
			self.assertEqual(cheque.term, "Long-Term")
			shown = statement()
			self.assertEqual((shown.get("1"), shown.get("106"), shown.get("10601")), (900, 900, 900))
			self.assertEqual(
				shown.get("2"), -900, "the current assets hold only the customer's settled account"
			)
			cheque.run_step("change_term")
			shown = statement()
			self.assertFalse(shown.get("1"))
			self.assertEqual((shown.get("2") or 0, shown.get("20302")), (0, 900))
			# Its cash goes to the line of the cheque's first step, whichever cheque account it leaves.
			classifier = cash_flow.Classifier(COMPANY)
			for number in ("10601", "10605", "20308"):
				self.assertEqual(
					classifier.item(accounts[number], cheque=cheque.name), cash_flow.OPERATIONS, number
				)
		finally:
			frappe.db.rollback(save_point="chart_long_cheque")

	def test_vat_follows_the_party_and_the_item(self):
		from frappe.utils import add_days, nowdate

		from rahparvaz.accounting.charts import vat

		make_company(COMPANY, ABBR, TRADING)
		accounts = numbered(COMPANY)
		frappe.db.savepoint("chart_vat")
		try:
			self._fiscal_year()
			exempt = frappe.db.get_value(vat.ITEM, {"company": COMPANY, "title": vat.EXEMPT})
			domestic, foreign = self._customer(), self._customer("_Test Chart Exporter", vat.FOREIGN)
			taxed = self._item()
			free = self._item("_Test Chart Exempt", [{"item_tax_template": exempt}])

			invoice = self._sales_invoice
			self.assertEqual(invoice(domestic, taxed).total_taxes_and_charges, 100)
			export = invoice(foreign, taxed)
			self.assertEqual(export.taxes_and_charges, f"{vat.titles(10)['export']} - {ABBR}")
			self.assertEqual(export.total_taxes_and_charges, 0)
			exempt_sale = invoice(domestic, free)
			self.assertEqual([row.account_head for row in exempt_sale.taxes], [accounts["50204"]])
			self.assertEqual(exempt_sale.total_taxes_and_charges, 0)
		finally:
			frappe.db.rollback(save_point="chart_vat")

	@staticmethod
	def _sales_invoice(customer, item):
		"""A sales invoice with the taxes the desk gives it: the company's default template when the form opens (ERPNext's
		onload), replaced by the party's Tax Rule when the customer is chosen."""
		from erpnext.accounts.party import set_taxes
		from erpnext.controllers.accounts_controller import (
			get_default_taxes_and_charges,
			get_taxes_and_charges,
		)
		from frappe.utils import add_days, nowdate

		from rahparvaz.accounting.charts import vat

		template = set_taxes(
			customer,
			"Customer",
			nowdate(),
			COMPANY,
			tax_category=frappe.db.get_value("Customer", customer, "tax_category"),
		) or get_default_taxes_and_charges(vat.SALES, company=COMPANY).get("taxes_and_charges")
		return frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": customer,
				"posting_date": nowdate(),
				"due_date": add_days(nowdate(), 30),
				"items": [{"item_code": item, "qty": 1, "rate": 1000}],
				"taxes_and_charges": template,
				"taxes": get_taxes_and_charges(vat.SALES, template),
			}
		).insert()

	def _fiscal_year(self):
		from erpnext.accounts.utils import FiscalYearError, get_fiscal_year
		from frappe.utils import add_days, nowdate

		from rahparvaz.localization.calendar import from_jalali, to_jalali

		try:
			get_fiscal_year(nowdate(), company=COMPANY)
			return
		except FiscalYearError:
			frappe.clear_messages()
		year = to_jalali(nowdate()).year
		# The test's rollback takes the year back, but not ERPNext's cached list of years: the next test would find it there.
		self.addCleanup(frappe.cache.delete_value, "fiscal_years")
		frappe.get_doc(
			{
				"doctype": "Fiscal Year",
				"year": f"_Test Chart {year}",
				"year_start_date": from_jalali(year, 1, 1),
				"year_end_date": add_days(from_jalali(year + 1, 1, 1), -1),
				"companies": [{"company": COMPANY}],
			}
		).insert()

	def _bank_account(self, ledger):
		if not frappe.db.exists("Bank", "_Test Chart Bank"):
			frappe.get_doc({"doctype": "Bank", "bank_name": "_Test Chart Bank"}).insert()
		return (
			frappe.get_doc(
				{
					"doctype": "Bank Account",
					"account_name": "_Test Chart Current",
					"bank": "_Test Chart Bank",
					"account": ledger,
					"is_company_account": 1,
					"company": COMPANY,
				}
			)
			.insert()
			.name
		)

	def _customer(self, name="_Test Chart Customer", tax_category=None):
		return (
			frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": name,
					"customer_type": "Company",
					"tax_category": tax_category,
					"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
					"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name"),
				}
			)
			.insert()
			.name
		)

	def _item(self, code="_Test Chart Service", taxes=()):
		return (
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": code,
					"taxes": list(taxes),
					"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
					"is_stock_item": 0,
					"stock_uom": "Nos",
				}
			)
			.insert()
			.name
		)

	@staticmethod
	def _balance(account):
		return frappe.db.sql(
			"select ifnull(sum(debit - credit), 0) from `tabGL Entry` where account = %s and is_cancelled = 0",
			account,
		)[0][0]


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


class TestCompanyFromAnExistingOne(IntegrationTestCase):
	def test_a_copy_keeps_every_field_and_setting(self):
		from rahparvaz.accounting import nature
		from rahparvaz.financial_reporting import cash_flow, inheritance
		from rahparvaz.financial_reporting.classification import NATURE_FIELD

		make_company(COMPANY, ABBR, TRADING)
		source = numbered(COMPANY)
		frappe.db.savepoint("chart_copy")
		try:
			frappe.db.set_value("Account", source["20101"], nature.COUNTER_FIELD, source["20102"])
			child = frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": "_Test Rahparvaz Chart Copy",
					"abbr": "_TRCC",
					"country": "Iran",
					"default_currency": "IRR",
					"create_chart_of_accounts_based_on": "Existing Company",
					"existing_company": COMPANY,
				}
			).insert()
			copied = numbered(child.name)
			self.assertEqual(set(copied), set(source))
			fields = [
				"is_group",
				"root_type",
				"account_type",
				"account_category",
				"is_memorandum",
				NATURE_FIELD,
				inheritance.OWN_FIELD,
				nature.NATURE_FIELD,
				nature.CONTROL_FIELD,
				nature.OWN_FIELD,
				cash_flow.ITEM_FIELD,
				cash_flow.LOOK_THROUGH_FIELD,
				cash_flow.OWN_FIELD,
				charts.ROLE_FIELD,
			]

			def values(account):
				# An empty Select is stored as "" by an insert and as NULL by set_value.
				row = frappe.db.get_value("Account", account, fields, as_dict=True)
				return {field: row[field] if row[field] != "" else None for field in fields}

			for number, name in source.items():
				with self.subTest(account=number):
					self.assertEqual(values(copied[number]), values(name))
			self.assertEqual(
				frappe.db.get_value("Account", copied["20101"], nature.COUNTER_FIELD), copied["20102"]
			)
			for name in (_("Expense Claims"), "Expense Claims", "VAT"):
				self.assertFalse(
					frappe.db.exists("Account", {"company": child.name, "account_name": name}), name
				)
			self.assertFalse(
				frappe.db.exists(
					"Sales Taxes and Charges Template", {"company": child.name, "title": ("like", "%Iran%")}
				)
			)
			from rahparvaz.accounting.charts import vat

			self.assertEqual(vat.default_rate(child.name, vat.SALES, copied["50204"])[1], 10)
			child.reload()
			self.assertEqual(child.default_receivable_account, copied["20301"])
			self.assertEqual(child.default_payroll_payable_account, copied["50201"])
			rows = {
				row.role: row.account
				for row in frappe.get_single("Cheque Settings").accounts
				if row.company == child.name
			}
			self.assertEqual(rows.get("Notes Receivable"), copied["20302"])
			self.assertFalse(frappe.local.flags.ignore_chart_of_accounts)
		finally:
			frappe.db.rollback(save_point="chart_copy")


class TestWizardYear(IntegrationTestCase):
	def test_the_jalali_name_of_a_year(self):
		from rahparvaz.accounting.charts.fiscal_year import jalali_name

		self.assertEqual(jalali_name("2026-03-21", "2027-03-20"), "1405")
		self.assertEqual(jalali_name("2026-06-22", "2027-06-21"), "1405-1406")

	def test_only_the_wizard_names_an_iranian_year(self):
		from rahparvaz.accounting.charts.fiscal_year import name_wizard_year

		doc = frappe._dict(year="2026-2027", year_start_date="2026-03-21", year_end_date="2027-03-20")
		name_wizard_year(doc)
		self.assertEqual(doc.year, "2026-2027")
		previous = frappe.flags.in_setup_wizard
		frappe.flags.in_setup_wizard = True
		try:
			name_wizard_year(doc)
		finally:
			frappe.flags.in_setup_wizard = previous
		expected = "1405" if frappe.db.get_default("country") == charts.COUNTRY else "2026-2027"
		self.assertEqual(doc.year, expected)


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
