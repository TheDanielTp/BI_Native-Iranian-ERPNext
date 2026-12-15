"""Statement of cash flows (HK-A10): the split rule, items and overrides, look-through cheque accounts, the exchange-rate line,
the unclassified line, closing documents, and inheritance of the item. Synthetic books; run with
``bench --site <site> run-tests --module rahparvaz.financial_reporting.test_cash_flow``; everything is rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days

from rahparvaz.financial_reporting import cash_flow as cf
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.setup.property_setters import ensure_voucher_types
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year

COMPANY = "_Test Rahparvaz Cash Flow"
ABBR = "_TRCF"
PRIOR, CURRENT = "_Test RP CF 1467", "_Test RP CF 1468"
PPE = "Property, Plant and Equipment"


def _root(root_type):
	return frappe.db.get_value(
		"Account",
		{"company": COMPANY, "is_group": 1, "root_type": root_type, "parent_account": ("in", ("", None))},
	)


def _account(name, root_type, item=None, **values):
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": name,
				"parent_account": values.pop("parent_account", None) or _root(root_type),
				cf.ITEM_FIELD: item,
				**values,
			}
		)
		.insert()
		.name
	)


def _post(day, rows, voucher_type="Journal Entry"):
	"""A submitted Journal Entry; ``rows`` are (account, amount) or (account, amount, {row values}), positive for a debit."""
	cost_center = frappe.get_cached_value("Company", COMPANY, "cost_center")
	entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": COMPANY,
			"voucher_type": voucher_type,
			"is_opening": "Yes" if voucher_type == "Opening Entry" else "No",
			"posting_date": day,
			"accounts": [
				{
					"account": row[0],
					"cost_center": cost_center,
					"debit_in_account_currency": max(row[1], 0),
					"credit_in_account_currency": max(-row[1], 0),
					**(row[2] if len(row) > 2 else {}),
				}
				for row in rows
			],
		}
	).insert()
	entry.submit()
	return entry.name


def _amounts(run, column=0):
	"""{row key: amount} of one column, without the headings."""
	return {row.key: row.amounts[column] for row in run.rows if not row.is_heading}


class TestStatementOfCashFlows(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		make_company(COMPANY, ABBR)
		for name, year in ((PRIOR, 1467), (CURRENT, 1468)):
			if not frappe.db.exists("Fiscal Year", name):
				make_jalali_year(name, year, [COMPANY])
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		cls.bank = _account("_Test CF Bank", "Asset", account_type="Bank")
		cls.sales = _account("_Test CF Sales", "Income", cf.OPERATIONS)
		cls.wages = _account("_Test CF Wages", "Expense", cf.OPERATIONS)
		cls.fee = _account("_Test CF Bank Fee", "Expense", cf.OPERATIONS)
		cls.equipment = _account("_Test CF Equipment", "Asset", PPE)
		cls.loan = _account("_Test CF Loan", "Liability", "Borrowings")
		cls.interest = _account("_Test CF Interest", "Expense", "Interest Paid")
		cls.capital = _account("_Test CF Capital", "Equity", "Share Capital")
		cls.dividends = _account("_Test CF Dividends Payable", "Liability", "Dividends Paid")
		cls.tax = _account("_Test CF Tax Payable", "Liability", "Income Tax")
		cls.supplier = _account("_Test CF Asset Supplier", "Liability", cf.OPERATIONS)
		cls.untagged = _account("_Test CF Untagged", "Liability")
		cls.gain = _account("_Test CF Exchange Gain", "Income", cf.OPERATIONS)
		cls.prior_start, cls.current_start = from_jalali(1467, 1, 1), from_jalali(1468, 1, 1)
		cls.prior_end = add_days(cls.current_start, -1)

		def day(month):
			return from_jalali(1468, month, 1)

		_post(cls.prior_start, [(cls.cash, 2000), (cls.capital, -2000)], "Opening Entry")
		_post(from_jalali(1467, 6, 1), [(cls.cash, 100), (cls.sales, -100)])
		_post(day(1), [(cls.bank, 1000), (cls.capital, -1000)])
		_post(day(2), [(cls.bank, 500), (cls.loan, -500)])
		_post(day(2), [(cls.equipment, 300), (cls.bank, -300)])
		_post(day(3), [(cls.cash, 800), (cls.sales, -800)])
		_post(day(3), [(cls.wages, 200), (cls.cash, -200)])
		_post(day(4), [(cls.loan, 100), (cls.interest, 20), (cls.bank, -120)])
		# A bank fee taken from a receipt is on the same side as the cash: the receipt is the sale's.
		_post(day(4), [(cls.bank, 95), (cls.fee, 5), (cls.sales, -100)])
		_post(day(5), [(cls.bank, 50), (cls.cash, -50)])
		_post(day(5), [(cls.dividends, 60), (cls.bank, -60)])
		_post(day(6), [(cls.tax, 40), (cls.bank, -40)])
		# Paying for equipment through the supplier's account: the row says what the account cannot.
		_post(day(6), [(cls.supplier, 70, {cf.ITEM_FIELD: PPE}), (cls.bank, -70)])
		_post(day(7), [(cls.untagged, 30), (cls.bank, -30)])
		_post(day(8), [(cls.bank, 10), (cls.gain, -10)], "Exchange Rate Revaluation")

	def setUp(self):
		frappe.db.savepoint("cash_flow_statement")

	def tearDown(self):
		frappe.db.rollback(save_point="cash_flow_statement")

	def build(self, **filters):
		# Each run of the report is its own request: the opening dates are cached per request.
		frappe.local.request_cache.clear()
		return cf.build({"company": COMPANY, "fiscal_year": CURRENT, "unit": "Rial", **filters})

	def test_each_flow_lands_on_its_line(self):
		current = _amounts(self.build())
		self.assertEqual(current[f"{cf.OPERATIONS}:net"], 695)
		self.assertEqual(current["Income Tax:net"], -40)
		self.assertEqual(current[f"{PPE}:out"], -370)
		self.assertEqual(current["Borrowings:in"], 500)
		self.assertEqual(current["Borrowings:out"], -100)
		self.assertEqual(current["Interest Paid:out"], -20)
		self.assertEqual(current["Share Capital:in"], 1000)
		self.assertEqual(current["Dividends Paid:out"], -60)
		self.assertEqual(current["net:operating"], 655)
		self.assertEqual(current["net:investing"], -370)
		self.assertEqual(current["net:financing"], 1320)
		self.assertEqual(current["before_financing"], 285)

	def test_the_change_in_cash_ties_to_the_balances(self):
		run = self.build()
		current, prior = _amounts(run), _amounts(run, 1)
		self.assertEqual(current["opening_cash"], 2100)
		self.assertEqual(current["closing_cash"], 3685)
		self.assertEqual(current[cf.EXCHANGE], 10)
		self.assertEqual(current[cf.UNCLASSIFIED], -30)
		self.assertEqual(
			current["net_change"] + current["opening_cash"] + current[cf.EXCHANGE], current["closing_cash"]
		)
		self.assertEqual(prior["opening_cash"], 2000)
		self.assertEqual(prior["closing_cash"], 2100)
		self.assertEqual(prior[f"{cf.OPERATIONS}:net"], 100)
		self.assertEqual(prior[cf.UNCLASSIFIED], 0)

	def test_an_untagged_account_is_named(self):
		run = self.build()
		self.assertTrue(any("_Test CF Untagged" in warning for warning in run.warnings), run.warnings)
		# Tagging it takes it out of the unclassified line.
		frappe.db.set_value("Account", self.untagged, cf.ITEM_FIELD, cf.OPERATIONS)
		current = _amounts(self.build())
		self.assertNotIn(cf.UNCLASSIFIED, current)
		self.assertEqual(current[f"{cf.OPERATIONS}:net"], 665)

	def test_a_closed_year_shows_the_same_flows(self):
		before = _amounts(self.build())
		# The year-end documents, posted by hand: the result to equity, the closing, and the next year's opening.
		_post(self.prior_end, [(self.sales, 100), (self.capital, -100)], "Account Closing Entry")
		_post(self.prior_end, [(self.cash, -2100), (self.capital, 2100)], "Closing Entry")
		_post(self.current_start, [(self.cash, 2100), (self.capital, -2100)], "Opening Entry")
		self.assertEqual(_amounts(self.build()), before)

	def test_a_payment_entry_follows_its_own_item(self):
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "_Test CF Customer", "customer_type": "Company"}
		).insert()
		receivable = frappe.get_cached_value("Company", COMPANY, "default_receivable_account")
		frappe.db.set_value("Account", receivable, cf.ITEM_FIELD, cf.OPERATIONS)
		entry = frappe.get_doc(
			{
				"doctype": "Payment Entry",
				"company": COMPANY,
				"payment_type": "Receive",
				"posting_date": from_jalali(1468, 9, 1),
				"party_type": "Customer",
				"party": customer.name,
				"paid_from": receivable,
				"paid_to": self.bank,
				"paid_amount": 150,
				"received_amount": 150,
				"source_exchange_rate": 1,
				"target_exchange_rate": 1,
				"reference_no": "1",
				"reference_date": from_jalali(1468, 9, 1),
				cf.ITEM_FIELD: PPE,
			}
		).insert()
		entry.submit()
		current = _amounts(self.build())
		self.assertEqual(current[f"{PPE}:in"], 150)
		self.assertEqual(current[f"{cf.OPERATIONS}:net"], 695)

	def test_a_look_through_account_follows_the_cheque_s_first_step(self):
		notes = _account("_Test CF Notes In Collection", "Asset", cf.OPERATIONS)
		frappe.db.set_value("Account", notes, cf.LOOK_THROUGH_FIELD, 1)
		step = frappe.get_doc(
			{
				"doctype": "Payment Entry",
				"name": "_Test CF First Step",
				"company": COMPANY,
				"payment_type": "Receive",
				"paid_from": self.equipment,
				"paid_to": notes,
				"docstatus": 1,
			}
		)
		step.db_insert()
		cheque = frappe.get_doc(
			{
				"doctype": "Cheque",
				"name": "_Test CF Cheque",
				"company": COMPANY,
				"cheque_type": "Received",
				"amount": 400,
				"opening_voucher_type": "Payment Entry",
				"opening_voucher": step.name,
				"docstatus": 1,
			}
		)
		cheque.db_insert()
		classifier = cf.Classifier(COMPANY)
		# The asset sold for the cheque, not the notes account, says where its cash goes.
		self.assertEqual(classifier.item(notes, cheque=cheque.name), PPE)
		self.assertEqual(classifier.item(notes), cf.OPERATIONS)
		# The first step's own item comes first.
		frappe.db.set_value("Payment Entry", step.name, cf.ITEM_FIELD, "Long-term Investments")
		self.assertEqual(cf.Classifier(COMPANY).item(notes, cheque=cheque.name), "Long-term Investments")
		# A row's own item comes before both.
		self.assertEqual(cf.Classifier(COMPANY).item(notes, "Borrowings", cheque.name), "Borrowings")

	def test_a_moein_follows_its_kol_s_item_and_keeps_its_own(self):
		kol = _account("_Test CF Kol", "Asset", PPE, is_group=1)
		follows = _account("_Test CF Moein", "Asset", parent_account=kol)
		own = _account("_Test CF Own Moein", "Asset", "Long-term Investments", parent_account=kol)
		self.assertEqual(frappe.db.get_value("Account", follows, cf.ITEM_FIELD), PPE)
		self.assertEqual(frappe.db.get_value("Account", own, cf.OWN_FIELD), 1)
		doc = frappe.get_doc("Account", kol)
		doc.set(cf.ITEM_FIELD, "Intangible Assets")
		doc.save()
		self.assertEqual(frappe.db.get_value("Account", follows, cf.ITEM_FIELD), "Intangible Assets")
		self.assertEqual(frappe.db.get_value("Account", own, cf.ITEM_FIELD), "Long-term Investments")

	def test_the_review_lists_the_accounts_without_an_item(self):
		from rahparvaz.rah_parvaz.report.account_classification_review import (
			account_classification_review as review,
		)

		columns, rows, *_rest = review.execute(
			{"company": COMPANY, "classification": review.CASH_FLOW, "only_issues": 1}
		)
		listed = {row["account"]: row for row in rows}
		self.assertIn(self.untagged, listed)
		self.assertEqual(listed[self.untagged]["status"], review.NO_CASH_FLOW_ITEM)
		self.assertNotIn(self.sales, listed)
		self.assertNotIn(self.bank, listed, "cash and bank accounts need no item")
		self.assertIn("cash_flow_item", [column["fieldname"] for column in columns])
		review.assign_classification([self.untagged], cash_flow_item="Borrowings")
		self.assertEqual(frappe.db.get_value("Account", self.untagged, cf.ITEM_FIELD), "Borrowings")
		_columns, rows, *_rest = review.execute(
			{"company": COMPANY, "classification": review.CASH_FLOW, "level": "Kol"}
		)
		self.assertTrue(rows)
		self.assertTrue(all("moein_accounts" in row for row in rows))

	def test_the_report_shows_both_years(self):
		from rahparvaz.rah_parvaz.report.iranian_statement_of_cash_flows.iranian_statement_of_cash_flows import (
			execute,
		)

		columns, data, message = execute({"company": COMPANY, "fiscal_year": CURRENT, "unit": "Rial"})
		self.assertEqual([column["fieldname"] for column in columns], ["label", "period_0", "period_1"])
		self.assertEqual(sum(1 for row in data if row["is_heading"]), 3)
		self.assertIn(cf.TITLE, message)
