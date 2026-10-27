import frappe

# ERPNext's financial statements that this app runs through its Jalali adapters
# (rahparvaz.localization.standard_reports). They are kept live like the app's own reports.
ADAPTED_FINANCIAL_STATEMENTS = (
	"Profit and Loss Statement",
	"Balance Sheet",
	"Cash Flow",
	"Gross and Net Profit Report",
	"Financial Ratios",
)


def app_script_reports():
	return frappe.get_all(
		"Report",
		filters={"module": ("in", frappe.get_module_list("rahparvaz")), "report_type": "Script Report"},
		pluck="name",
	)


def interactive_reports():
	"""The app's Script Reports and the ERPNext financial statements it adapts."""
	adapted = [name for name in ADAPTED_FINANCIAL_STATEMENTS if frappe.db.exists("Report", name)]
	return sorted(set(app_script_reports()) | set(adapted))


def keep_reports_interactive():
	"""Keep these reports live, out of Frappe's background "prepared report" mode.

	Frappe permanently turns a Script Report into a prepared report the first time a
	run takes longer than 15 seconds, unless automation is disabled on the report.
	The app's report JSON files disable it; ERPNext's own report files do not, and its
	sync can reset the flags, so this runs after every migrate and also repairs a site
	where the switch already happened.
	"""
	for name in interactive_reports():
		frappe.db.set_value(
			"Report",
			name,
			{"prepared_report": 0, "disable_prepared_report_automation": 1},
			update_modified=False,
		)
