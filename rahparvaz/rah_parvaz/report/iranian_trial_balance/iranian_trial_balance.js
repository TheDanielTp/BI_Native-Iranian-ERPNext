frappe.query_reports["Iranian Trial Balance"] = {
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
			default: erpnext.utils.get_fiscal_year(frappe.datetime.get_today()),
			reqd: 1,
			on_change(query_report) {
				const fiscal_year = query_report.get_values().fiscal_year;
				if (!fiscal_year) return;
				frappe.model.with_doc("Fiscal Year", fiscal_year, () => {
					const doc = frappe.model.get_doc("Fiscal Year", fiscal_year);
					frappe.query_report.set_filter_value({
						from_date: doc.year_start_date,
						to_date: doc.year_end_date,
					});
				});
			},
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: erpnext.utils.get_fiscal_year(frappe.datetime.get_today(), true)[1],
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: erpnext.utils.get_fiscal_year(frappe.datetime.get_today(), true)[2],
			reqd: 1,
		},
		{
			fieldname: "column_format",
			label: __("Trial Balance Columns"),
			fieldtype: "Select",
			options: [
				{ value: "2", label: __("2 Columns") },
				{ value: "4", label: __("4 Columns") },
				{ value: "6", label: __("6 Columns") },
				{ value: "8", label: __("8 Columns") },
			],
			default: "8",
			reqd: 1,
		},
		{
			fieldname: "report_level",
			label: __("Report Level"),
			fieldtype: "Select",
			options: [
				{ value: "Group", label: __("Group Account") },
				{ value: "Kol", label: __("Kol Account") },
				{ value: "Moein", label: __("Moein Account") },
				{ value: "Tafsili Group", label: __("Tafsili Group") },
				{ value: "Tafsili Account", label: __("Tafsili Account") },
			],
			default: "Moein",
			reqd: 1,
			on_change(query_report) {
				const is_tafsili = ["Tafsili Group", "Tafsili Account"].includes(
					query_report.get_filter_value("report_level"),
				);
				query_report.toggle_filter_display("tafsili_group", !is_tafsili);
				if (!is_tafsili) query_report.set_filter_value("tafsili_group", "");
			},
		},
		{
			fieldname: "tafsili_group",
			label: __("Tafsili Group"),
			fieldtype: "Link",
			options: "Tafsili Group",
			hidden: 1,
			get_query: () => ({
				filters: { company: frappe.query_report.get_filter_value("company") },
			}),
		},
		{
			fieldname: "account",
			label: __("Account Subtree"),
			fieldtype: "Link",
			options: "Account",
			get_query: () => ({
				filters: { company: frappe.query_report.get_filter_value("company") },
			}),
		},
		{
			fieldname: "cost_center",
			label: __("Cost Center"),
			fieldtype: "MultiSelectList",
			get_data: (txt) =>
				frappe.db.get_link_options("Cost Center", txt, {
					company: frappe.query_report.get_filter_value("company"),
				}),
		},
		{
			fieldname: "project",
			label: __("Project"),
			fieldtype: "MultiSelectList",
			get_data: (txt) =>
				frappe.db.get_link_options("Project", txt, {
					company: frappe.query_report.get_filter_value("company"),
				}),
		},
		{
			fieldname: "finance_book",
			label: __("Finance Book"),
			fieldtype: "Link",
			options: "Finance Book",
		},
		{
			fieldname: "include_default_book_entries",
			label: __("Include Default Finance Book Entries"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "with_period_closing_entry_for_opening",
			label: __("Include Period Closing Entries Before Report Period"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "with_period_closing_entry_for_current_period",
			label: __("Include Period Closing Entries In Report Period"),
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "show_unclosed_fy_pl_balances",
			label: __("Show Unclosed Prior Fiscal Year P&L Balances"),
			fieldtype: "Check",
		},
		{
			fieldname: "show_zero_values",
			label: __("Show Zero Values"),
			fieldtype: "Check",
		},
	],
};

// Tafsili is selected by group/leaf, never by its internal allocation ID.
frappe.call({
	method: "erpnext.accounts.doctype.accounting_dimension.accounting_dimension.get_dimensions",
	callback: ({ message }) => {
		for (const dimension of message?.[0] || []) {
			if (dimension.fieldname === "tafsili_allocation") continue;
			frappe.query_reports["Iranian Trial Balance"].filters.splice(15, 0, {
				fieldname: dimension.fieldname,
				label: __(dimension.label),
				fieldtype: "MultiSelectList",
				get_data: (txt) => frappe.db.get_link_options(dimension.document_type, txt),
			});
		}
	},
});
