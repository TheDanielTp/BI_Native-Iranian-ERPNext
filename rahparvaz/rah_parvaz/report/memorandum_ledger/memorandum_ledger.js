// دفتر حساب‌های انتظامی. The only report that shows memorandum entries.
const LABEL_ROWS = ["opening", "account_total", "closing", "grand_total"];

frappe.query_reports["Memorandum Ledger"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			reqd: 1,
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.year_start(),
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.get_today(),
		},
		{
			fieldname: "account",
			label: __("Account"),
			fieldtype: "Link",
			options: "Account",
			get_query: () => ({
				filters: {
					company: frappe.query_report.get_filter_value("company"),
					is_memorandum: 1,
				},
			}),
		},
		{
			fieldname: "tafsili_leaf",
			label: __("Tafsili Account"),
			fieldtype: "Link",
			options: "Tafsili Leaf",
			get_query: () => ({
				filters: { company: frappe.query_report.get_filter_value("company") },
			}),
		},
		{
			fieldname: "source_voucher_number",
			label: __("Source Voucher Number"),
			fieldtype: "Data",
		},
		{
			fieldname: "exclude_opening_documents",
			label: "نادیده گرفتن اسناد افتتاحیه",
			fieldtype: "Check",
			default: 0,
		},
		{
			fieldname: "exclude_closing_documents",
			label: "نادیده گرفتن اسناد اختتامیه",
			fieldtype: "Check",
			default: 0,
		},
		{
			fieldname: "exclude_account_closing_documents",
			label: "نادیده گرفتن اسناد بستن حساب‌ها",
			fieldtype: "Check",
			default: 0,
		},
	],
	formatter(value, row, column, data, default_formatter) {
		const formatted = default_formatter(value, row, column, data);
		return data && LABEL_ROWS.includes(data.ledger_row_type)
			? `<strong>${formatted}</strong>`
			: formatted;
	},
};
