frappe.query_reports["Tafsili Ledger"] = {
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
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -1),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "account",
			label: __("Account"),
			fieldtype: "Link",
			options: "Account",
			get_query: () => ({ filters: { company: frappe.query_report.get_filter_value("company") } }),
		},
		{
			fieldname: "tafsili_group",
			label: __("Tafsili Group"),
			fieldtype: "Link",
			options: "Tafsili Group",
			get_query: () => ({ filters: { company: frappe.query_report.get_filter_value("company") } }),
		},
		{
			fieldname: "tafsili_leaf",
			label: __("Tafsili Leaf"),
			fieldtype: "Link",
			options: "Tafsili Leaf",
			get_query: () => ({
				filters: {
					company: frappe.query_report.get_filter_value("company"),
					tafsili_group: frappe.query_report.get_filter_value("tafsili_group"),
				},
			}),
		},
	],
};
