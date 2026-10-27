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
			// Only the years that apply to the company: global ones and its own.
			get_query: () => ({
				query: "rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger.fiscal_year_query",
				filters: { company: frappe.query_report.get_filter_value("company") },
			}),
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
				{ value: "Tafsili Account", label: __("Tafsili Account") },
			],
			default: "Moein",
			reqd: 1,
			on_change(query_report) {
				const is_tafsili =
					query_report.get_filter_value("report_level") === "Tafsili Account";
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
			// The year's closing document (اختتامیه) zeroes every balance on its last day.
			fieldname: "exclude_closing_documents",
			label: __("Leave Out the Year's Closing Document"),
			fieldtype: "Check",
			default: 0,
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
	formatter(value, row, column, data, default_formatter) {
		if (!data || !["account", "tafsili_leaf"].includes(column.fieldname)) {
			return default_formatter(value, row, column, data);
		}
		const title = frappe.utils.escape_html(data.account_title || value || "");
		if (data.is_total_row || !value) return title;

		const filters = frappe.query_report.get_filter_values();
		let report;
		let next_filters;
		if (column.fieldname === "tafsili_leaf") {
			report = "Iranian Accounting Ledger";
			next_filters = {
				company: filters.company,
				from_date: filters.from_date,
				to_date: filters.to_date,
				tafsili_group: filters.tafsili_group,
				tafsili_leaf: data.tafsili_leaf,
			};
		} else if (filters.report_level === "Moein") {
			report = "Iranian Accounting Ledger";
			next_filters = {
				company: filters.company,
				from_date: filters.from_date,
				to_date: filters.to_date,
				account: [data.account],
				cost_center: filters.cost_center,
				project: filters.project,
				finance_book: filters.finance_book,
				include_default_book_entries: filters.include_default_book_entries,
			};
		} else {
			report = "Iranian Trial Balance";
			next_filters = {
				...filters,
				report_level: filters.report_level === "Group" ? "Kol" : "Moein",
				account: data.account,
				tafsili_group: "",
			};
		}

		const params = new URLSearchParams();
		for (const [key, filter_value] of Object.entries(next_filters)) {
			if (filter_value !== undefined && filter_value !== null) {
				params.set(
					key,
					typeof filter_value === "string" ? filter_value : JSON.stringify(filter_value)
				);
			}
		}
		const path = frappe.router.make_url(["query-report", report]);
		const href = `${path}?${params.toString()}`;
		return `<a href="${frappe.utils.escape_html(href)}">${title}</a>`;
	},
};

// Accounting dimensions are filters of their own; Tafsili is selected by group and account.
frappe.call({
	method: "erpnext.accounts.doctype.accounting_dimension.accounting_dimension.get_dimensions",
	callback: ({ message }) => {
		for (const dimension of message?.[0] || []) {
			frappe.query_reports["Iranian Trial Balance"].filters.splice(15, 0, {
				fieldname: dimension.fieldname,
				label: __(dimension.label),
				fieldtype: "MultiSelectList",
				get_data: (txt) => frappe.db.get_link_options(dimension.document_type, txt),
			});
		}
	},
});
