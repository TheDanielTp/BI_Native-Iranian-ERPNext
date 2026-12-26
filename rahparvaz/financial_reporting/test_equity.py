"""Statement of changes in equity (HK-A24): rows by movement, columns by component, ties to the balances, the same figures for a
closed year as for an open one, and restatement. Synthetic books; run with
``bench --site <site> run-tests --module rahparvaz.financial_reporting.test_equity``; everything is rolled back.
"""

import frappe
from erpnext.accounts.doctype.account_category.account_category import import_account_categories
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days

from rahparvaz.financial_reporting import equity
from rahparvaz.financial_reporting.classification import categories_path
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.setup.property_setters import ensure_voucher_types
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year

COMPANY = "_Test Rahparvaz Equity"
ABBR = "_TREQ"
PRIOR, CURRENT = "_Test RP EQ 1467", "_Test RP EQ 1468"
REVALUATION = "مازاد تجدید ارزیابی دارایی‌ها"


def _account(name, root_type, category=None):
	parent = frappe.db.get_value(
		"Account",
		{"company": COMPANY, "is_group": 1, "root_type": root_type, "parent_account": ("in", ("", None))},
	)
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": name,
				"parent_account": parent,
				"account_category": category,
			}
		)
		.insert()
		.name
	)


def _post(day, rows, voucher_type="Journal Entry"):
	"""A submitted Journal Entry; ``rows`` are (account, amount), positive for a debit."""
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
					"account": account,
					"cost_center": cost_center,
					"debit_in_account_currency": max(amount, 0),
					"credit_in_account_currency": max(-amount, 0),
				}
				for account, amount in rows
			],
		}
	).insert()
	entry.submit()
	return entry.name


def _equity_category(name):
	if not frappe.db.exists("Account Category", name):
		frappe.get_doc(
			{"doctype": "Account Category", "account_category_name": name, "root_type": "Equity"}
		).insert()


def _figures(run):
	"""{(fiscal year, row key): {component: exact amount}} of the rows shown, without zeros."""
	return {
		(row.year, row.key): {
			component: amount for component, amount in row.exact.items() if abs(amount) >= 0.5
		}
		for row in run.rows
	}


class TestStatementOfChangesInEquity(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		import_account_categories(categories_path())
		make_company(COMPANY, ABBR)
		for name, year in ((PRIOR, 1467), (CURRENT, 1468)):
			if not frappe.db.exists("Fiscal Year", name):
				make_jalali_year(name, year, [COMPANY])
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		cls.income = ledger_account(COMPANY, root_type="Income")
		cls.expense = ledger_account(COMPANY, root_type="Expense")
		cls.land = _account("_Test EQ Land", "Asset")
		cls.payable = _account("_Test EQ Dividends Payable", "Liability")
		cls.capital = _account("_Test EQ Capital", "Equity", equity.CAPITAL)
		cls.treasury = _account("_Test EQ Treasury Shares", "Equity", equity.TREASURY)
		cls.legal = _account("_Test EQ Legal Reserve", "Equity", equity.LEGAL_RESERVE)
		cls.retained = _account("_Test EQ Retained Earnings", "Equity", equity.RETAINED)
		cls.revaluation = _account("_Test EQ Revaluation Surplus", "Equity", REVALUATION)
		cls.prior_end = add_days(from_jalali(1468, 1, 1), -1)
		cls.current_start = from_jalali(1468, 1, 1)
		# The prior year: the opening of the books, a profit and a revaluation.
		_post(from_jalali(1467, 1, 1), [(cls.cash, 1000), (cls.capital, -1000)], "Opening Entry")
		_post(from_jalali(1467, 3, 1), [(cls.cash, 300), (cls.income, -300)])
		_post(from_jalali(1467, 5, 1), [(cls.land, 200), (cls.revaluation, -200)])
		# The current year: a capital issue, treasury shares, dividends, the legal reserve and a profit.
		_post(from_jalali(1468, 2, 1), [(cls.cash, 500), (cls.capital, -500)])
		_post(from_jalali(1468, 3, 1), [(cls.treasury, 50), (cls.cash, -50)])
		_post(from_jalali(1468, 4, 1), [(cls.retained, 100), (cls.payable, -100)])
		_post(from_jalali(1468, 4, 2), [(cls.retained, 30), (cls.legal, -30)])
		_post(from_jalali(1468, 5, 1), [(cls.cash, 400), (cls.income, -400)])
		_post(from_jalali(1468, 6, 1), [(cls.expense, 150), (cls.cash, -150)])

	def setUp(self):
		frappe.db.savepoint("equity_statement")

	def tearDown(self):
		frappe.db.rollback(save_point="equity_statement")

	def build(self, **filters):
		# Each run of the report is its own request: the opening dates are cached per request.
		frappe.local.request_cache.clear()
		return equity.build({"company": COMPANY, "fiscal_year": CURRENT, "unit": "Rial", **filters})

	def test_each_movement_lands_on_its_row(self):
		figures = _figures(self.build())
		self.assertEqual(figures[(PRIOR, equity.OPENING)], {equity.CAPITAL: 1000})
		self.assertEqual(figures[(PRIOR, equity.PROFIT)], {equity.RETAINED: 300})
		self.assertEqual(figures[(PRIOR, equity.OCI)], {REVALUATION: 200})
		self.assertEqual(figures[(PRIOR, equity.COMPREHENSIVE)], {equity.RETAINED: 300, REVALUATION: 200})
		self.assertEqual(figures[(CURRENT, equity.PROFIT)], {equity.RETAINED: 250})
		self.assertEqual(figures[(CURRENT, equity.ISSUE)], {equity.CAPITAL: 500})
		self.assertEqual(figures[(CURRENT, equity.TREASURY_ROW)], {equity.TREASURY: -50})
		self.assertEqual(figures[(CURRENT, equity.DIVIDENDS)], {equity.RETAINED: -100})
		self.assertEqual(
			figures[(CURRENT, equity.TRANSFERS)], {equity.RETAINED: -30, equity.LEGAL_RESERVE: 30}
		)
		self.assertNotIn((CURRENT, equity.OTHER), figures)
		self.assertNotIn((PRIOR, equity.OTHER), figures)

	def test_capital_from_retained_earnings_is_a_capital_increase(self):
		bonus = _post(from_jalali(1468, 9, 1), [(self.retained, 80), (self.capital, -80)])
		frappe.get_doc(
			{
				"doctype": "Share Capital Movement",
				"company": COMPANY,
				"movement_date": from_jalali(1468, 9, 1),
				"movement_type": "Bonus Issue",
				"number_of_shares": 80,
				"reference_journal_entry": bonus,
			}
		).insert()
		# Without a Share Capital Movement too: capital credited from other equity is an increase.
		_post(from_jalali(1468, 9, 2), [(self.retained, 20), (self.capital, -20)])
		figures = _figures(self.build())
		self.assertEqual(figures[(CURRENT, equity.ISSUE)], {equity.CAPITAL: 600, equity.RETAINED: -100})
		self.assertEqual(
			figures[(CURRENT, equity.TRANSFERS)], {equity.RETAINED: -30, equity.LEGAL_RESERVE: 30}
		)
		self.assertNotIn((CURRENT, equity.OTHER), figures)

	def test_every_column_ties_to_the_balances(self):
		run = self.build()
		figures = _figures(run)
		expected = {
			equity.CAPITAL: 1500,
			equity.TREASURY: -50,
			equity.LEGAL_RESERVE: 30,
			REVALUATION: 200,
			equity.RETAINED: 420,
		}
		self.assertEqual(figures[(CURRENT, equity.CLOSING)], expected)
		self.assertEqual(
			figures[(PRIOR, equity.CLOSING)], {equity.CAPITAL: 1000, REVALUATION: 200, equity.RETAINED: 300}
		)
		closing = next(row for row in run.rows if row.year == CURRENT and row.key == equity.CLOSING)
		self.assertEqual(closing.total, 2100)
		self.assertEqual(run.columns[0], equity.CAPITAL)
		self.assertEqual(run.columns[-1], equity.RETAINED)
		self.assertFalse(run.warnings)

	def test_a_closed_year_shows_the_same_figures_as_an_open_one(self):
		before = _figures(self.build())
		# The year-end documents, posted by hand: income and expense to retained earnings, the closing and the opening.
		_post(self.prior_end, [(self.income, 300), (self.retained, -300)], "Account Closing Entry")
		balances = [
			(self.capital, 1000),
			(self.revaluation, 200),
			(self.retained, 300),
			(self.cash, -1300),
			(self.land, -200),
		]
		_post(self.prior_end, balances, "Closing Entry")
		_post(self.current_start, [(account, -amount) for account, amount in balances], "Opening Entry")
		self.assertEqual(_figures(self.build()), before)

	def test_a_restatement_moves_the_comparative_and_keeps_the_current_closing(self):
		accrued = _account("_Test EQ Accrued Liability", "Liability")
		correction = _post(from_jalali(1468, 7, 1), [(self.retained, 60), (accrued, -60)])
		frappe.get_doc(
			{
				"doctype": "Comparative Restatement",
				"company": COMPANY,
				"fiscal_year": PRIOR,
				"reason": "Correction of an Error",
				"correction_journal_entry": correction,
				"lines": [{"account": self.expense, "amount": -40}],
			}
		).insert().submit()
		run = self.build()
		figures = _figures(run)
		fix = next(row for row in run.rows if row.key.startswith("restatement:"))
		self.assertEqual(fix.label, "اصلاح اشتباهات")
		self.assertEqual(figures[(PRIOR, fix.key)], {equity.RETAINED: -20})
		self.assertEqual(figures[(PRIOR, equity.RESTATED)], {equity.CAPITAL: 1000, equity.RETAINED: -20})
		self.assertEqual(figures[(PRIOR, equity.PROFIT)], {equity.RETAINED: 260})
		self.assertEqual(figures[(PRIOR, equity.CLOSING)][equity.RETAINED], 240)
		# The correction is the comparative's now, not a dividend of the current year.
		self.assertEqual(figures[(CURRENT, equity.DIVIDENDS)], {equity.RETAINED: -100})
		self.assertEqual(figures[(CURRENT, equity.CLOSING)][equity.RETAINED], 360)
		self.assertNotIn((CURRENT, equity.OTHER), figures)

	def test_without_the_comparative_the_restatement_restates_the_opening(self):
		accrued = _account("_Test EQ Accrued Liability", "Liability")
		correction = _post(from_jalali(1468, 7, 1), [(self.retained, 60), (accrued, -60)])
		frappe.get_doc(
			{
				"doctype": "Comparative Restatement",
				"company": COMPANY,
				"fiscal_year": PRIOR,
				"reason": "Change in Accounting Policy",
				"correction_journal_entry": correction,
				"lines": [{"account": self.expense, "amount": -40}],
			}
		).insert().submit()
		figures = _figures(self.build(comparative=0))
		self.assertEqual(figures[(CURRENT, equity.RESTATED)][equity.RETAINED], 240)
		self.assertEqual(figures[(CURRENT, equity.CLOSING)][equity.RETAINED], 360)
		self.assertNotIn((CURRENT, equity.OTHER), figures)

	def test_an_unclassified_equity_account_has_its_own_column_and_a_warning(self):
		loose = _account("_Test EQ Loose Equity", "Equity")
		_post(from_jalali(1468, 8, 1), [(self.cash, 70), (loose, -70)])
		run = self.build()
		self.assertIn(equity.UNCLASSIFIED, run.columns)
		self.assertEqual(_figures(run)[(CURRENT, equity.OTHER)], {equity.UNCLASSIFIED: 70})
		self.assertTrue(any("_Test EQ Loose Equity" in warning for warning in run.warnings))

	def test_erpnexts_share_capital_is_capital(self):
		_equity_category(equity.ERPNEXT_CAPITAL)
		shares = _account("_Test EQ ERPNext Capital", "Equity", equity.ERPNEXT_CAPITAL)
		_post(from_jalali(1468, 8, 1), [(self.cash, 70), (shares, -70)])
		_post(from_jalali(1468, 8, 2), [(self.retained, 20), (shares, -20)])
		run = self.build()
		self.assertNotIn(equity.ERPNEXT_CAPITAL, run.columns)
		# With the issue of 500 on our own category: one capital column, and both increases on the capital increase row.
		self.assertEqual(_figures(run)[(CURRENT, equity.ISSUE)], {equity.CAPITAL: 590, equity.RETAINED: -20})

	def test_erpnexts_reserves_keep_a_persian_column_and_a_warning(self):
		from rahparvaz.rah_parvaz.report.iranian_statement_of_changes_in_equity.iranian_statement_of_changes_in_equity import (
			get_columns,
		)

		_equity_category(equity.ERPNEXT_RESERVES)
		mixed = _account("_Test EQ ERPNext Reserves", "Equity", equity.ERPNEXT_RESERVES)
		self.assertNotIn(equity.ERPNEXT_RESERVES, self.build().columns)
		_post(from_jalali(1468, 8, 1), [(self.retained, 40), (mixed, -40)])
		run = self.build()
		self.assertEqual(
			_figures(run)[(CURRENT, equity.TRANSFERS)],
			{equity.RETAINED: -70, equity.LEGAL_RESERVE: 30, equity.ERPNEXT_RESERVES: 40},
		)
		labels = [column["label"] for column in get_columns(run)]
		self.assertIn(equity.ERPNEXT_RESERVES_LABEL, labels)
		self.assertNotIn(equity.ERPNEXT_RESERVES, labels)
		self.assertTrue(any("_Test EQ ERPNext Reserves" in warning for warning in run.warnings))

	def test_each_closing_is_the_sum_of_its_rounded_rows(self):
		# In thousands most amounts here round to 0 or 1: the closing must still be its rows' sum, not a separate rounding.
		running = None
		for row in self.build(unit="Thousand Rial").rows:
			if row.key == equity.OPENING and running is None:
				running = dict(row.amounts)
			elif row.key in (equity.RESTATED, equity.CLOSING):
				self.assertEqual(row.amounts, running, row.label)
			elif row.key != equity.COMPREHENSIVE:
				running = {component: running[component] + row.amounts[component] for component in running}
			self.assertEqual(sum(row.amounts.values()), row.total, row.label)

	def test_the_report_heads_each_year_and_names_the_components(self):
		from rahparvaz.rah_parvaz.report.iranian_statement_of_changes_in_equity.iranian_statement_of_changes_in_equity import (
			execute,
		)

		columns, data, message = execute({"company": COMPANY, "fiscal_year": CURRENT, "unit": "Rial"})
		labels = [column["label"] for column in columns]
		self.assertEqual(labels[0], "شرح")
		self.assertIn(equity.CAPITAL, labels)
		self.assertEqual(labels[-1], "جمع کل")
		self.assertEqual(sum(1 for row in data if row.get("is_heading")), 2)
		self.assertIn(equity.TITLE, message)
