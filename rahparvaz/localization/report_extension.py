"""Targeted Frappe Report extension for Jalali calculation adapters."""


class JalaliReportExtension:
	def get_module_method(self, method):
		if method == "execute":
			from rahparvaz.localization.standard_reports import (
				execute_balance_sheet,
				execute_cash_flow,
				execute_profit_and_loss,
			)

			adapters = {
				"Balance Sheet": execute_balance_sheet,
				"Cash Flow": execute_cash_flow,
				"Profit and Loss Statement": execute_profit_and_loss,
			}
			if adapter := adapters.get(self.name):
				return adapter
		return super().get_module_method(method)
