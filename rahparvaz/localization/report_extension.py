"""Targeted Frappe Report extension for Jalali calculation adapters.

Only the adapter of the report being run is imported. The adapters build on ERPNext
internals, so an upgrade can break one: its report then runs as ERPNext ships it, with a
notice and an Error Log entry, and no other report is affected.
"""

import frappe
from frappe import _

ADAPTERS = {
	"Balance Sheet": "rahparvaz.localization.standard_reports.execute_balance_sheet",
	"Cash Flow": "rahparvaz.localization.standard_reports.execute_cash_flow",
	"Financial Ratios": "rahparvaz.localization.standard_reports.execute_financial_ratios",
	"Gross and Net Profit Report": "rahparvaz.localization.standard_reports.execute_gross_and_net_profit",
	"Profit and Loss Statement": "rahparvaz.localization.standard_reports.execute_profit_and_loss",
	"Sales Analytics": "rahparvaz.localization.transaction_analytics.execute_sales",
	"Purchase Analytics": "rahparvaz.localization.transaction_analytics.execute_purchase",
	"Stock Analytics": "rahparvaz.localization.stock_analytics.execute",
	"Production Analytics": "rahparvaz.localization.production_analytics.execute",
	"Work Order Summary": "rahparvaz.localization.manufacturing_summaries.execute_work_order",
	"Job Card Summary": "rahparvaz.localization.manufacturing_summaries.execute_job_card",
	"Issue Analytics": "rahparvaz.localization.issue_analytics.execute",
	"Fixed Asset Register": "rahparvaz.localization.fixed_asset_register.execute",
	"Exponential Smoothing Forecasting": "rahparvaz.localization.forecasting.execute",
}


# ERPNext's financial statements that the app adapts run live, like the app's own reports (whose JSON switches the
# automation off): Frappe would otherwise turn one into a background report for good after a single run over 15 seconds.
# Only that automatic switch is prevented, while the report runs; an administrator can still make one a prepared report.
LIVE_STATEMENTS = frozenset(
	(
		"Profit and Loss Statement",
		"Balance Sheet",
		"Cash Flow",
		"Gross and Net Profit Report",
		"Financial Ratios",
	)
)


class JalaliReportExtension:
	def execute_script_report(self, filters):
		if self.name in LIVE_STATEMENTS:
			self.disable_prepared_report_automation = 1
		return super().execute_script_report(filters)

	def get_module_method(self, method):
		if method == "execute" and (path := ADAPTERS.get(self.name)):
			if adapter := load_adapter(self.name, path):
				return adapter
		return super().get_module_method(method)


def load_adapter(report, path):
	"""The adapter at ``path``, or None (logged) when it can no longer be imported."""
	try:
		return frappe.get_attr(path)
	except Exception:
		# The plain traceback: rendering every frame's locals takes about a minute here.
		frappe.log_error(title=f"Jalali adapter of {report} unavailable", message=frappe.get_traceback())
		frappe.msgprint(
			_("The Jalali version of this report is unavailable; it is shown as ERPNext computes it."),
			indicator="orange",
			alert=True,
		)
		return None
