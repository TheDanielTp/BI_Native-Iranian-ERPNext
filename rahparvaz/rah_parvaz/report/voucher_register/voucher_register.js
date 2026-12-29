frappe.query_reports["Voucher Register"] = {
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
			fieldname: "fiscal_year",
			label: __("Fiscal Year"),
			fieldtype: "Link",
			options: "Fiscal Year",
		},
		{ fieldname: "from_number", label: __("From Number"), fieldtype: "Int" },
		{ fieldname: "to_number", label: __("To Number"), fieldtype: "Int" },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date" },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
		{
			fieldname: "voucher_type",
			label: __("Voucher Type"),
			fieldtype: "Link",
			options: "DocType",
		},
		{
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: ["", "Temporary", "Reviewed", "Permanent", "Final"],
		},
		{
			fieldname: "reviewed_by",
			label: __("Reviewed By"),
			fieldtype: "Link",
			options: "User",
		},
		{
			fieldname: "state",
			label: __("State"),
			fieldtype: "Select",
			options: ["", "Live", "Cancelled"],
		},
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && data.state === "Cancelled" && column.fieldname !== "state")
			value = `<span class="text-muted" style="text-decoration:line-through">${value}</span>`;
		return value;
	},
};
