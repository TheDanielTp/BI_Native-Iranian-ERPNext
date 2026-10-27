"""Targeted Frappe Report extension for Jalali calculation adapters."""


class JalaliReportExtension:
	def get_module_method(self, method):
		if method == "execute":
			from rahparvaz.localization.fixed_asset_register import execute as execute_fixed_asset_register
			from rahparvaz.localization.forecasting import execute as execute_forecasting
			from rahparvaz.localization.issue_analytics import execute as execute_issue_analytics
			from rahparvaz.localization.manufacturing_summaries import (
				execute_job_card,
				execute_work_order,
			)
			from rahparvaz.localization.production_analytics import execute as execute_production_analytics
			from rahparvaz.localization.standard_reports import (
				execute_balance_sheet,
				execute_cash_flow,
				execute_financial_ratios,
				execute_gross_and_net_profit,
				execute_profit_and_loss,
			)
			from rahparvaz.localization.stock_analytics import execute as execute_stock_analytics
			from rahparvaz.localization.transaction_analytics import (
				execute_purchase,
				execute_sales,
			)

			adapters = {
				"Balance Sheet": execute_balance_sheet,
				"Cash Flow": execute_cash_flow,
				"Financial Ratios": execute_financial_ratios,
				"Gross and Net Profit Report": execute_gross_and_net_profit,
				"Profit and Loss Statement": execute_profit_and_loss,
				"Sales Analytics": execute_sales,
				"Purchase Analytics": execute_purchase,
				"Stock Analytics": execute_stock_analytics,
				"Production Analytics": execute_production_analytics,
				"Work Order Summary": execute_work_order,
				"Job Card Summary": execute_job_card,
				"Issue Analytics": execute_issue_analytics,
				"Fixed Asset Register": execute_fixed_asset_register,
				"Exponential Smoothing Forecasting": execute_forecasting,
			}
			if adapter := adapters.get(self.name):
				return adapter
		return super().get_module_method(method)
