"""Checks for the consolidated scope's interface (Iranian Accounting Standard 39).

Run with ``bench --site <site> execute rahparvaz.financial_reporting.test_consolidation.run_all``.
No consolidation module exists yet; the check stands one in for the duration of the check,
inside a savepoint that is rolled back.
"""

from contextlib import contextmanager

import frappe
from frappe.utils import add_days

from rahparvaz.financial_reporting.statements import run_statement
from rahparvaz.financial_reporting.test_foundations import _expect_error
from rahparvaz.financial_reporting.test_layouts import _fixture_target, _post_fixture
from rahparvaz.rah_parvaz.doctype.financial_reporting_profile.financial_reporting_profile import (
	CONSOLIDATION_HOOK,
)
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement.test_iranian_profit_and_loss_statement import (
	_classify_everything,
	_with_profile,
)

STAND_IN = "rahparvaz.financial_reporting.test_consolidation.stand_in_attribution"
NCI_SHARE = 0.25
_broken = {"value": False}


def stand_in_attribution(run):
	"""A quarter of each column's result to non-controlling interests."""
	code = "CI" if run.kind == "comprehensive_income" else "NP"
	results = [float(value or 0) for value in run.exact[code]]
	nci = [value * NCI_SHARE for value in results]
	owners = [
		value - share + (1000 if _broken["value"] else 0) for value, share in zip(results, nci, strict=False)
	]
	return {"owners": owners, "nci": nci}


@contextmanager
def consolidation_module():
	original = frappe.get_hooks

	def get_hooks(hook=None, *args, **kwargs):
		if hook == CONSOLIDATION_HOOK:
			return [STAND_IN]
		return original(hook, *args, **kwargs)

	frappe.get_hooks = get_hooks
	try:
		yield
	finally:
		frappe.get_hooks = original


def check_consolidated_scope():
	year, groups, balancing = _fixture_target()
	frappe.db.savepoint("consolidation")
	try:
		# Without a consolidation module the scope cannot be chosen.
		_expect_error(lambda: _with_profile(year.company, statement_scope="Consolidated"))
		_classify_everything(year.company)
		_post_fixture(year, groups, balancing)
		frappe.db.delete("Share Capital Movement", {"company": year.company})
		frappe.get_doc(
			{
				"doctype": "Share Capital Movement",
				"company": year.company,
				"movement_date": add_days(year.year_start_date, -400),
				"movement_type": "Opening Balance",
				"number_of_shares": 1000,
			}
		).insert(ignore_permissions=True)
		with consolidation_module():
			_with_profile(year.company, statement_scope="Consolidated", reporting_unit="Rial", present_eps=1)
			filters = {"company": year.company, "fiscal_year": year.name, "comparative": 0}
			run = run_statement(filters)
			codes = [line.reference_code for line in run.lines]
			assert codes.index("NP") + 1 == codes.index("H_ATTR") and codes[
				codes.index("H_ATTR") + 1 : codes.index("H_ATTR") + 3
			] == ["ATTR_OWN", "ATTR_NCI"], codes
			lines = {line.reference_code: line for line in run.lines}
			result = run.exact["NP"][0]
			# Shown as whole numbers in the statement unit.
			assert lines["ATTR_OWN"].amounts[0] == round(result * (1 - NCI_SHARE)), lines["ATTR_OWN"].amounts
			assert lines["ATTR_NCI"].amounts[0] == round(result * NCI_SHARE), lines["ATTR_NCI"].amounts
			assert not run.issues, run.issues
			# Earnings per share are the owners' share of the result per share.
			assert lines["EPS"].amounts[0] == round(result * (1 - NCI_SHARE) / 1000), (
				lines["EPS"].amounts,
				result,
			)

			comprehensive = run_statement(filters, "comprehensive_income")
			assert "ATTR_OWN" in [line.reference_code for line in comprehensive.lines]

			# Shares that do not add up to the result are reported.
			_broken["value"] = True
			try:
				broken = run_statement(filters)
				assert any(
					"do not add up" in issue or "منافع فاقد حق کنترل" in issue for issue in broken.issues
				), broken.issues
			finally:
				_broken["value"] = False
	finally:
		frappe.db.rollback(save_point="consolidation")
		frappe.clear_cache()
	return {"company": year.company, "result": result, "owners": lines["ATTR_OWN"].amounts[0]}


def run_all():
	return {"consolidated": check_consolidated_scope()}
