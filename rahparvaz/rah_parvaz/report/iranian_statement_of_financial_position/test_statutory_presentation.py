"""The statutory statement of financial position (Iranian Accounting Standard 1), on synthetic books.

Two Jalali years far from any real data, 1471 and 1472. 1471 is closed the Iranian way on
its last day: its income and expense into retained earnings (account-closing documents),
then every balance to zero (closing documents), and 1472 is opened again. 1472 is left open,
so its result is still in the income and expense accounts.

Run with ``bench --site <site> run-tests --module`` and this module's dotted path.
Everything is created inside the test and rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt

from rahparvaz.accounting.document_kinds import (
	ACCOUNT_CLOSING_ENTRY,
	CLOSING_ENTRY,
	OPENING_ENTRY,
	ensure_voucher_types,
)
from rahparvaz.financial_reporting import layouts
from rahparvaz.financial_reporting.classification import shipped_balance_sheet_categories
from rahparvaz.financial_reporting.setup import sync_account_categories
from rahparvaz.financial_reporting.statements import (
	UNITS,
	_apportion,
	_formula_value,
	_jalali,
	run_statement,
)
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.rah_parvaz.report.iranian_statement_of_financial_position import (
	iranian_statement_of_financial_position as report,
)
from rahparvaz.tests.fixtures import make_company, make_jalali_year, make_journal

COMPANY = "_Test Rahparvaz Statutory Position"
FIRST_YEAR, SECOND_YEAR = "_Test RP 1471", "_Test RP 1472"

# (key, root type, category): the synthetic chart; None leaves an account unclassified.
ACCOUNTS = (
	("cash", "Asset", "موجودی نقد"),
	("building", "Asset", "دارایی‌های ثابت مشهود"),
	("depreciation", "Asset", "دارایی‌های ثابت مشهود"),
	("capital", "Equity", "سرمایه"),
	("retained", "Equity", "سود (زیان) انباشته"),
	("loan", "Liability", "تسهیلات مالی بلندمدت"),
	("payable", "Liability", "پرداختنی‌های تجاری و سایر پرداختنی‌ها"),
	("sales", "Income", None),
	("expenses", "Expense", None),
	("unclassified", "Asset", None),
)

# Balances in Rial at each year end, current year (1472) first, closing documents left out.
CASH = [10_802_422_221, 10_301_200_000]
BUILDING = [3_000_300_000, 3_000_300_000]
DEPRECIATION = [-300_450_000, -300_450_000]
CAPITAL = [10_000_400_000, 10_000_400_000]
LOAN = [2_500_600_000, 2_500_600_000]
PAYABLE = [999_999, 0]
# 1471's result closed into retained earnings, and 1472's result not yet closed.
RETAINED = [500_050_000 + 500_222_222, 500_050_000]
TOTAL_ASSETS = [13_502_272_221, 13_001_050_000]


def _jalali_end(year):
	return add_days(from_jalali(year + 1, 1, 1), -1)


def _account(key, root_type, category):
	root = frappe.db.get_value(
		"Account", {"company": COMPANY, "root_type": root_type, "is_group": 1}, "name", order_by="lft"
	)
	doc = frappe.get_doc(
		{
			"doctype": "Account",
			"company": COMPANY,
			"account_name": f"_Test SoFP {key}",
			"parent_account": root,
			"is_group": 0,
			"account_category": category,
		}
	).insert()
	return doc.name


class StatutoryPositionCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		sync_account_categories()
		layouts.sync_layouts()
		make_company(COMPANY, "_TRSP")
		make_jalali_year(FIRST_YEAR, 1471, [COMPANY])
		make_jalali_year(SECOND_YEAR, 1472, [COMPANY])
		cls.accounts = {key: _account(key, root, category) for key, root, category in ACCOUNTS}
		a = cls.accounts
		day = from_jalali
		# 1471
		make_journal(COMPANY, day(1471, 1, 10), a["cash"], a["capital"], 10_000_400_000)
		make_journal(COMPANY, day(1471, 2, 1), a["building"], a["cash"], 3_000_300_000)
		make_journal(COMPANY, day(1471, 3, 1), a["cash"], a["loan"], 2_500_600_000)
		make_journal(COMPANY, day(1471, 6, 1), a["cash"], a["sales"], 1_200_700_000)
		make_journal(COMPANY, day(1471, 9, 1), a["expenses"], a["cash"], 400_200_000)
		make_journal(COMPANY, day(1471, 12, 1), a["expenses"], a["depreciation"], 300_450_000)
		# The Iranian year end: the result into retained earnings, then every balance closed.
		end = _jalali_end(1471)
		make_journal(COMPANY, end, a["sales"], a["retained"], 1_200_700_000, ACCOUNT_CLOSING_ENTRY)
		make_journal(COMPANY, end, a["retained"], a["expenses"], 700_650_000, ACCOUNT_CLOSING_ENTRY)
		closing = (
			(a["capital"], a["cash"], 10_000_400_000),
			(a["loan"], a["building"], 2_500_600_000),
			(a["retained"], a["cash"], 300_800_000),
			(a["depreciation"], a["building"], 300_450_000),
			(a["retained"], a["building"], 199_250_000),
		)
		for debit, credit, amount in closing:
			make_journal(COMPANY, end, debit, credit, amount, CLOSING_ENTRY)
		for debit, credit, amount in closing:
			make_journal(COMPANY, day(1472, 1, 1), credit, debit, amount, OPENING_ENTRY)
		# 1472, left open.
		make_journal(COMPANY, day(1472, 4, 1), a["cash"], a["sales"], 600_333_333)
		make_journal(COMPANY, day(1472, 7, 1), a["expenses"], a["cash"], 100_111_111)
		make_journal(COMPANY, day(1472, 10, 1), a["cash"], a["payable"], 999_999)

	def filters(self, **extra):
		return frappe._dict(
			{
				"company": COMPANY,
				"fiscal_year": SECOND_YEAR,
				"unit": "Rial",
				"exclude_closing_documents": 1,
				**extra,
			}
		)

	def statement(self, **extra):
		columns, data, message, *_rest = report.execute(self.filters(**extra))
		return columns, {row["reference_code"]: row for row in data if row.get("reference_code")}, message

	def _with_profile(self, **values):
		if not frappe.get_meta("Financial Reporting Profile").has_field("bs_template"):
			self.skipTest(
				"Financial Reporting Profile has no layout field for the financial position yet (migrate)"
			)
		frappe.get_doc({"doctype": "Financial Reporting Profile", "company": COMPANY, **values}).insert(
			ignore_permissions=True
		)
		frappe.clear_document_cache("Financial Reporting Profile", COMPANY)

	@staticmethod
	def amounts(row, width=2):
		return [row.get(f"period_{index}") for index in range(width)]


class TestStatutoryFinancialPosition(StatutoryPositionCase):
	def test_balances_current_year_first(self):
		columns, rows, _message = self.statement()
		self.assertEqual(
			[column["label"] for column in columns],
			["شرح", "یادداشت", _jalali(_jalali_end(1472)), _jalali(_jalali_end(1471))],
		)
		self.assertEqual(columns[2]["label"], "۱۴۷۲/۱۲/۲۹")
		self.assertEqual(self.amounts(rows["CASH"]), CASH)
		self.assertEqual(
			self.amounts(rows["PPE"]), [b + d for b, d in zip(BUILDING, DEPRECIATION, strict=True)]
		)
		self.assertEqual(self.amounts(rows["TA"]), TOTAL_ASSETS)
		self.assertEqual(self.amounts(rows["SHARE_CAPITAL"]), CAPITAL)
		self.assertEqual(self.amounts(rows["LT_BORROWINGS"]), LOAN)
		self.assertEqual(self.amounts(rows["PAYABLES"]), PAYABLE)
		self.assertEqual(self.amounts(rows["TL"]), [l + p for l, p in zip(LOAN, PAYABLE, strict=True)])
		self.assertEqual(self.amounts(rows["TLE"]), TOTAL_ASSETS)

	def test_the_years_result_is_in_retained_earnings(self):
		_columns, rows, _message = self.statement()
		self.assertEqual(self.amounts(rows["RETAINED_EARNINGS"]), RETAINED)
		self.assertEqual(self.amounts(rows["TE"]), [c + r for c, r in zip(CAPITAL, RETAINED, strict=True)])
		# No line outside equity for the result, as ERPNext's balance sheet has.
		labels = [row["label"] for row in rows.values()]
		self.assertNotIn("سود (زیان) دوره", labels)

	def test_statutory_order(self):
		_columns, rows, _message = self.statement()
		order = list(rows)
		expected = ["H_NCA", "PPE", "NCA", "H_CA", "CASH", "CA", "TA", "H_EQUITY", "SHARE_CAPITAL"]
		expected += ["RETAINED_EARNINGS", "TE", "H_NCL", "LT_BORROWINGS", "NCL", "H_CL", "PAYABLES"]
		expected += ["CL", "TL", "TLE"]
		self.assertEqual([code for code in order if code in expected], expected)
		# Lines with no balance in either year are left out; their headings too.
		self.assertNotIn("INTANGIBLE", rows)
		self.assertNotIn("UNCL_LIABILITY", rows)

	def test_heading_unit_and_empty_note_column(self):
		columns, rows, message = self.statement(unit="Million Rial")
		for text in (COMPANY, "صورت وضعیت مالی", "به تاریخ ۱۴۷۲/۱۲/۲۹", "(مبالغ به میلیون ریال)"):
			self.assertIn(text, message)
		self.assertNotIn("alert-danger", message)
		self.assertEqual(columns[1]["fieldname"], "note")
		self.assertTrue(all(not row["note"] for row in rows.values()))
		self.assertEqual(self.amounts(rows["CASH"]), [10_802, 10_301])
		self.assertEqual(self.amounts(rows["TA"]), [13_502, 13_001])

	def test_every_unit_foots_and_balances(self):
		for unit, divisor in UNITS.items():
			for comparative in (1, 0):
				with self.subTest(unit=unit, comparative=comparative):
					run = run_statement(self.filters(unit=unit, comparative=comparative), "balance_sheet")
					self.assertEqual(run.issues, [])
					_assert_foots(self, run)
					self.assertEqual(
						[round(value) for value in run.exact["TA"]], TOTAL_ASSETS[: len(run.columns)]
					)
					self.assertEqual(run.divisor, divisor)

	def test_summary_and_chart(self):
		_columns, _data, _message, chart, summary = report.execute(self.filters())
		self.assertEqual(
			[item["label"] for item in summary], ["جمع دارایی‌ها", "جمع بدهی‌ها", "جمع حقوق مالکانه"]
		)
		self.assertEqual(summary[0]["value"], "۱۳٬۵۰۲٬۲۷۲٬۲۲۱")
		# Oldest year first on the chart.
		self.assertEqual(chart["data"]["labels"], ["۱۴۷۱/۱۲/۲۹", "۱۴۷۲/۱۲/۲۹"])
		self.assertEqual(chart["data"]["datasets"][0]["values"], list(reversed(TOTAL_ASSETS)))


class TestYearEndDocuments(StatutoryPositionCase):
	def test_closing_documents_counted(self):
		"""With the closing documents, 1471 ends at zero; 1472 is unchanged (its opening follows)."""
		run = run_statement(self.filters(exclude_closing_documents=0), "balance_sheet")
		self.assertEqual(run.issues, [])
		self.assertEqual([round(value) for value in run.exact["TA"]], [TOTAL_ASSETS[0], 0])

	def test_opening_and_closing_documents_left_out(self):
		"""Without both, each year shows only the movements since the first posting, never twice."""
		run = run_statement(self.filters(exclude_opening_documents=1), "balance_sheet")
		self.assertEqual(run.issues, [])
		self.assertEqual([round(value) for value in run.exact["TA"]], TOTAL_ASSETS)

	def test_account_closing_documents_left_out(self):
		"""1471's result then stays in its income and expense accounts: still retained earnings."""
		run = run_statement(self.filters(exclude_account_closing_documents=1), "balance_sheet")
		self.assertEqual(run.issues, [])
		self.assertEqual([round(value) for value in run.exact["RETAINED_EARNINGS"]], RETAINED)


# Each check that posts or adds a layout has a class of its own: the tests of a class share
# their data.
class TestUnclassifiedBalance(StatutoryPositionCase):
	def test_an_unclassified_balance_is_shown_and_reported(self):
		make_journal(
			COMPANY, from_jalali(1472, 11, 1), self.accounts["unclassified"], self.accounts["cash"], 5_000
		)
		run = run_statement(self.filters(), "balance_sheet")
		self.assertEqual(run.issues, [])
		self.assertEqual(len(run.warnings), 1)
		self.assertIn(self.accounts["unclassified"], run.warnings[0])
		lines = {line.reference_code: line for line in run.lines}
		self.assertEqual(lines["UNCL_ASSET"].amounts, [5_000, 0])
		self.assertEqual(lines["TA"].amounts, TOTAL_ASSETS)
		message = report.get_message(run)
		self.assertIn("alert-warning", message)


class TestAccountInTwoLines(StatutoryPositionCase):
	def test_an_account_in_two_lines_is_an_issue(self):
		template = frappe.copy_doc(
			frappe.get_doc("Financial Report Template", layouts.layout_name(layouts.FINANCIAL_POSITION))
		)
		template.template_name = "_Test SoFP two lines"
		template.module = None
		cash = next(row for row in template.rows if row.reference_code == "CASH")
		cash.calculation_formula = (
			'["account_category", "in", ["موجودی نقد", "پرداختنی‌های تجاری و سایر پرداختنی‌ها"]]'
		)
		template.insert()
		self._with_profile(bs_template=template.name)
		run = run_statement(self.filters(), "balance_sheet")
		self.assertTrue(
			any(self.accounts["payable"] in issue and "more than one line" in issue for issue in run.issues),
			run.issues,
		)


class TestAccountInNoLine(StatutoryPositionCase):
	def test_an_account_in_no_line_is_an_issue(self):
		template = frappe.copy_doc(
			frappe.get_doc("Financial Report Template", layouts.layout_name(layouts.FINANCIAL_POSITION))
		)
		template.template_name = "_Test SoFP no remaining"
		template.module = None
		template.rows = [row for row in template.rows if row.reference_code != "UNCL_ASSET"]
		for row in template.rows:
			if row.reference_code == "TA":
				row.calculation_formula = "NCA + CA"
		template.insert()
		self._with_profile(bs_template=template.name)
		make_journal(
			COMPANY, from_jalali(1472, 11, 1), self.accounts["unclassified"], self.accounts["cash"], 5_000
		)
		run = run_statement(self.filters(), "balance_sheet")
		self.assertEqual(len(run.issues), 1, run.issues)
		self.assertIn(self.accounts["unclassified"], run.issues[0])
		message = report.get_message(run)
		self.assertIn("alert-danger", message)


class TestUnbalancedFilter(StatutoryPositionCase):
	def test_a_ledger_that_does_not_balance_under_a_filter_is_reported(self):
		other = frappe.get_doc(
			{
				"doctype": "Cost Center",
				"cost_center_name": "_Test SoFP other",
				"company": COMPANY,
				"parent_cost_center": frappe.db.get_value(
					"Cost Center", {"company": COMPANY, "is_group": 1}, "name"
				),
			}
		).insert()
		run = run_statement(self.filters(cost_center=[other.name]), "balance_sheet")
		self.assertEqual(run.issues, [])
		entry = make_journal(
			COMPANY, from_jalali(1472, 11, 2), self.accounts["cash"], self.accounts["capital"], 7_000
		)
		frappe.db.set_value("GL Entry", {"voucher_no": entry.name, "debit": 7_000}, "cost_center", other.name)
		run = run_statement(self.filters(cost_center=[other.name]), "balance_sheet")
		self.assertEqual(len(run.issues), 1, run.issues)
		self.assertIn("does not balance with these filters", run.issues[0])


class TestBooksBasis(StatutoryPositionCase):
	def test_books_basis_is_erpnexts_balance_sheet(self):
		from rahparvaz.localization.standard_reports import execute_balance_sheet

		filters = frappe._dict(
			company=COMPANY,
			filter_based_on="Fiscal Year",
			from_fiscal_year=FIRST_YEAR,
			to_fiscal_year=SECOND_YEAR,
			periodicity="Yearly",
			accumulated_values=1,
			include_default_book_entries=1,
			exclude_closing_documents=1,
		)
		books = report.execute(frappe._dict(filters, basis="Books"))
		stock = execute_balance_sheet(frappe._dict(filters))
		accounts = {row["account"]: row for row in books[1] if row.get("statement_account")}
		first_year = next(column for column in books[0] if column.get("fieldtype") == "Currency")
		self.assertEqual(flt(accounts[self.accounts["cash"]][first_year["fieldname"]]), CASH[1])
		self.assertEqual(
			[column["fieldname"] for column in books[0][2:]],
			[
				column["fieldname"]
				for column in stock[0]
				if column["fieldname"] not in ("account", "acc_name", "acc_number")
			],
		)


class TestLayoutAndCategories(IntegrationTestCase):
	def test_shipped_categories_exist(self):
		sync_account_categories()
		for category in shipped_balance_sheet_categories():
			self.assertEqual(
				frappe.db.get_value("Account Category", category["account_category_name"], "root_type"),
				category["root_type"],
			)

	def test_layout_places_every_category_once(self):
		data = layouts.load_layout(layouts.FINANCIAL_POSITION)
		self.assertEqual(data["report_type"], "Balance Sheet")
		placed = []
		for row in data["rows"]:
			if row["data_source"] == "Account Data" and "account_category" in row["calculation_formula"]:
				placed.append(row["calculation_formula"])
		for category in shipped_balance_sheet_categories():
			name = category["account_category_name"]
			self.assertEqual(sum(f'"{name}"' in formula for formula in placed), 1, name)

	def test_profile_layout(self):
		profile = frappe._dict(bs_template=None)
		self.assertEqual(layouts.profile_layout(profile, "balance_sheet"), "صورت وضعیت مالی")
		self.assertEqual(layouts.profile_layout(frappe._dict(bs_template="x"), "balance_sheet"), "x")

	def test_profile_refuses_a_layout_of_another_statement(self):
		layouts.sync_layouts()
		company = frappe.get_all("Company", pluck="name", limit=1)[0]
		doc = frappe.get_doc(
			{
				"doctype": "Financial Reporting Profile",
				"company": company,
				"bs_template": layouts.layout_name(layouts.BY_FUNCTION),
			}
		)
		with self.assertRaises(frappe.ValidationError):
			doc.validate()
		doc.bs_template = layouts.layout_name(layouts.FINANCIAL_POSITION)
		doc.validate()

	def test_apportion(self):
		values = [0.4, 0.4, 0.4, -1.2]
		self.assertEqual(sum(round(value) for value in values), -1)
		rounded = _apportion(values)
		self.assertEqual(sum(rounded), 0)
		self.assertTrue(all(abs(r - v) < 1 for r, v in zip(rounded, values, strict=True)))
		self.assertEqual(_apportion([2.0, -3.0, 1.0]), [2, -3, 1])


def _assert_foots(case, run):
	"""Each line is the sum of its accounts as printed, each total its formula on the printed
	lines, and the two sides are equal in every column."""
	lines = {line.reference_code: line for line in run.lines if line.reference_code and not line.heading}
	width = len(run.columns)
	for line in lines.values():
		if line.get("content") and line.accounts:
			for index in range(width):
				case.assertEqual(line.amounts[index], sum(detail.amounts[index] for detail in line.accounts))
	codes = {row.reference_code for row in run.template.rows if row.reference_code}
	for row in run.template.rows:
		if row.data_source != "Calculated Amount" or row.reference_code not in lines:
			continue
		for index in range(width):
			printed = {code: 0 for code in codes}
			printed.update({code: line.amounts[index] for code, line in lines.items()})
			case.assertEqual(
				_formula_value(row.calculation_formula, printed), lines[row.reference_code].amounts[index]
			)
	for index in range(width):
		case.assertEqual(lines["TA"].amounts[index], lines["TLE"].amounts[index])
		case.assertLessEqual(abs(lines["TA"].amounts[index] - run.exact["TA"][index] / run.divisor), 0.5)
