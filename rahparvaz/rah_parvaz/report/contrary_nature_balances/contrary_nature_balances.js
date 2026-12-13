frappe.query_reports["Contrary Nature Balances"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date" },
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "basis",
			label: __("Basis"),
			fieldtype: "Select",
			options: [
				{ value: "End of Period", label: __("End of Period") },
				{ value: "Any Day", label: __("Any Day") },
			],
			default: "End of Period",
		},
		{
			fieldname: "level",
			label: __("Level"),
			fieldtype: "Select",
			options: [
				{ value: "As Set on the Account", label: __("As Set on the Account") },
				{ value: "Account Only", label: __("Account Only") },
			],
			default: "As Set on the Account",
		},
		{
			fieldname: "account",
			label: __("Account"),
			fieldtype: "Link",
			options: "Account",
			get_query: () => ({
				filters: { company: frappe.query_report.get_filter_value("company") },
			}),
		},
		{
			fieldname: "include_root_type",
			label: __("Judge Accounts Without a Nature by Their Root Type"),
			fieldtype: "Check",
		},
	],
};
