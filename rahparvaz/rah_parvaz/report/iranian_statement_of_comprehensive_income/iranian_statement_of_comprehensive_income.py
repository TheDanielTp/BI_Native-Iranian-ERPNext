"""صورت سود و زیان جامع in the Iranian statutory layout (Iranian Accounting Standard 1, paras 100-103)."""

from frappe.utils import escape_html

from erpnext.accounts.doctype.financial_report_template.financial_report_engine import (
	get_xlsx_styles,  # noqa: F401 - Frappe report export hook
)

from rahparvaz.financial_reporting import layouts
from rahparvaz.financial_reporting.statements import run_statement
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement.iranian_profit_and_loss_statement import (
	get_columns,
	get_data,
	get_message,
)


def execute(filters=None):
	run = run_statement(filters, "comprehensive_income")
	columns, message = get_columns(run), get_message(run)
	if not has_other_comprehensive_income(run):
		# «چنانچه اجزای صورت سود و زیان جامع محدود به سود خالص باشد، ارائه آن مورد ندارد.»
		result = layouts.line_labels(run.profile, run.template).get("NP", "سود (زیان) خالص")
		notice = f"اجزای {run.title} محدود به {result} است و ارائه آن مورد ندارد."
		return (
			columns,
			[],
			message + f'<div class="alert alert-info" style="text-align:center">{escape_html(notice)}</div>',
		)
	return columns, get_data(run, filters), message


def has_other_comprehensive_income(run):
	"""Whether any item other than the period's result has an amount in any year presented."""
	return any(
		any(abs(value) > 0.5 for value in values)
		for code, values in run.exact.items()
		if code.startswith("OCI_")
	)
