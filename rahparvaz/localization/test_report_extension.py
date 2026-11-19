"""H-3: a report loads only its own Jalali adapter, and a broken adapter never breaks a report.

L-5: the ERPNext statements it adapts never switch themselves to background reports.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from rahparvaz.localization import report_extension, standard_reports
from rahparvaz.localization.report_extension import ADAPTERS, LIVE_STATEMENTS


def execute_of(report):
	return frappe.get_doc("Report", report).get_module_method("execute")


class TestReportAdapters(IntegrationTestCase):
	def test_every_adapter_resolves(self):
		for report, path in ADAPTERS.items():
			self.assertTrue(frappe.db.exists("Report", report), report)
			self.assertTrue(callable(frappe.get_attr(path)), path)

	def test_a_report_imports_only_its_own_adapter(self):
		with patch.object(report_extension.frappe, "get_attr", wraps=frappe.get_attr) as get_attr:
			self.assertIs(execute_of("Balance Sheet"), standard_reports.execute_balance_sheet)
		self.assertEqual([call.args[0] for call in get_attr.call_args_list], [ADAPTERS["Balance Sheet"]])

	def test_other_reports_are_untouched(self):
		self.assertEqual(
			execute_of("General Ledger").__module__, "erpnext.accounts.report.general_ledger.general_ledger"
		)

	def test_a_broken_adapter_falls_back_to_the_erpnext_report(self):
		broken = {"Stock Analytics": "rahparvaz.localization.no_such_adapter.execute"}
		with patch.dict(ADAPTERS, broken), patch.object(report_extension.frappe, "log_error") as log_error:
			method = execute_of("Stock Analytics")
			self.assertEqual(method.__module__, "erpnext.stock.report.stock_analytics.stock_analytics")
			# Every other report keeps its adapter.
			self.assertIs(execute_of("Balance Sheet"), standard_reports.execute_balance_sheet)
			self.assertEqual(execute_of("General Ledger").__name__, "execute")
		log_error.assert_called_once()
		self.assertIn("ModuleNotFoundError", log_error.call_args.kwargs["message"])


class TestLiveStatements(IntegrationTestCase):
	def _watched(self, name):
		report = frappe.get_doc("Report", name)
		report.prepared_report = 0
		report.disable_prepared_report_automation = 0
		with (
			patch.object(type(report), "execute_module", return_value=([], [])),
			patch("frappe.core.doctype.report.report.threading.Timer") as watcher,
		):
			report.execute_script_report({})
		return watcher.called

	def test_an_adapted_statement_never_switches_itself_to_a_background_report(self):
		for name in LIVE_STATEMENTS:
			self.assertFalse(self._watched(name), name)

	def test_other_reports_keep_frappes_automation(self):
		self.assertTrue(self._watched("General Ledger"))
