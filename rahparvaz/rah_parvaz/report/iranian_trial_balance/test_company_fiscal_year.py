"""The Iranian Trial Balance only runs on the company's own fiscal year (H-11).

A company that keeps July-June years next to the global March-February ones must not get a
trial balance split on a March date. Run with ``bench --site <site> run-tests --module`` and
this module's dotted path; everything is created inside the test and rolled back.
"""

import frappe
from frappe.tests import IntegrationTestCase

from rahparvaz.localization.calendar import from_jalali
from rahparvaz.rah_parvaz.report.iranian_trial_balance.iranian_trial_balance import validate_filters
from rahparvaz.tests.fixtures import make_company, make_jalali_year

COMPANY = "_Test Rahparvaz Fiscal Years"
GLOBAL_YEAR = "_Test RP Global 1469"
COMPANY_YEAR = "_Test RP July 1469"


class TestCompanyFiscalYear(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_company(COMPANY, "_TRFY")
		make_jalali_year(GLOBAL_YEAR, 1469)
		make_jalali_year(COMPANY_YEAR, 1469, [COMPANY], first_month=4)

	def filters(self, fiscal_year, from_date):
		year = frappe.db.get_value(
			"Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"], as_dict=True
		)
		return frappe._dict(
			company=COMPANY,
			fiscal_year=fiscal_year,
			from_date=from_date or year.year_start_date,
			to_date=year.year_end_date,
			column_format="8",
			report_level="Group",
		)

	def test_the_company_year_is_accepted(self):
		validate_filters(self.filters(COMPANY_YEAR, None))

	def test_a_global_year_where_the_company_keeps_its_own_is_refused(self):
		# 1469/05/01 lies in both years; the company's own (from Tir) is the one its books use.
		with self.assertRaises(frappe.ValidationError):
			validate_filters(self.filters(GLOBAL_YEAR, from_jalali(1469, 5, 1)))

	def test_a_global_year_before_the_company_year_starts_is_accepted(self):
		# 1469/02/01 has no company year, so ERPNext files it under the global one too.
		validate_filters(self.filters(GLOBAL_YEAR, from_jalali(1469, 2, 1)))
