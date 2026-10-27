frappe.query_reports["Cheque Cash Forecast"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
		{
			fieldname: "bucket",
			label: __("Group By"),
			fieldtype: "Select",
			options: ["Day", "Week", "Month"],
			default: "Week",
		},
		{
			fieldname: "own_bank_account",
			label: __("Company Bank Account"),
			fieldtype: "Link",
			options: "Bank Account",
		},
	],
};
