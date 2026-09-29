frappe.query_reports["Iranian Statement of Financial Position"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
		{ fieldname: "as_of_date", label: __("Statement Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "comparison_date", label: __("Comparison Date"), fieldtype: "Date" },
		{ fieldname: "account_level", label: __("Account Level"), fieldtype: "Int", default: 3, reqd: 1 },
		{ fieldname: "finance_book", label: __("Finance Book"), fieldtype: "Link", options: "Finance Book" },
		{ fieldname: "include_default_book_entries", label: __("Include Default Finance Book Entries"), fieldtype: "Check", default: 1 },
		{ fieldname: "show_zero_values", label: __("Show Zero Values"), fieldtype: "Check", default: 0 },
	],
};
