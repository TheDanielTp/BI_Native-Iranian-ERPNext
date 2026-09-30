const POSITION_REPORT = "Statement of Financial Position";

// Inherit ERPNext's filters, tree, formatter, drill-down, and statement navigation.
frappe.query_reports[POSITION_REPORT] = $.extend(true, {}, erpnext.financial_statements);
erpnext.utils.add_dimensions(POSITION_REPORT, 10);

frappe.query_reports[POSITION_REPORT].filters.push(
	{
		fieldname: "report_template",
		label: __("Report Template"),
		fieldtype: "Link",
		options: "Financial Report Template",
		get_query: { filters: { report_type: "Balance Sheet", disabled: 0 } },
	},
	{
		fieldname: "show_account_details",
		label: __("Account Detail Level"),
		fieldtype: "Select",
		options: ["Summary", "Account Breakdown"],
		default: "Summary",
		depends_on: "eval:doc.report_template",
	},
	{
		fieldname: "selected_view",
		label: __("Select View"),
		fieldtype: "Select",
		options: [
			{ value: "Report", label: __("Report View") },
			{ value: "Growth", label: __("Growth View") },
		],
		default: "Report",
		reqd: 1,
	},
	{
		fieldname: "accumulated_values",
		label: __("Accumulated Values"),
		fieldtype: "Check",
		default: 1,
	},
	{
		fieldname: "include_default_book_entries",
		label: __("Include Default FB Entries"),
		fieldtype: "Check",
		default: 1,
	},
	{
		fieldname: "show_zero_values",
		label: __("Show zero values"),
		fieldtype: "Check",
		depends_on: "eval:!doc.report_template",
	},
	{
		fieldname: "account_level",
		label: __("Account Level"),
		fieldtype: "Select",
		options: [
			{ value: "All Levels", label: __("All Levels") },
			...Array.from({ length: 20 }, (_, i) => String(i + 1)),
		],
		default: "All Levels",
		depends_on: "eval:!doc.report_template",
	},
);

frappe.query_reports[POSITION_REPORT].export_hidden_cols = true;
