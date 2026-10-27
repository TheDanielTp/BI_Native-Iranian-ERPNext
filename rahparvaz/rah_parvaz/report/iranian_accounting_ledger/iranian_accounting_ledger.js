// Preserve the stock General Ledger's common filters while making the four
// accounting books explicit. A mode switch clears only mode-specific choices.
(() => {
{% include "erpnext/accounts/report/general_ledger/general_ledger.js" %}

const base = frappe.query_reports["General Ledger"];
// These checkboxes only showed or hid columns; the column editor (pencil icon in
// the table header) replaced them.
const column_checkboxes = [
	"show_remarks", "add_values_in_transaction_currency", "include_dimensions",
];
const filters = base.filters
	.filter((filter) => !column_checkboxes.includes(filter.fieldname))
	.map((filter) => ({ ...filter }));
let active_ledger_type = "Journal";
const ledger_type_options = [
	{ label: "دفتر روزنامه", value: "Journal" },
	{ label: "دفتر کل", value: "Kol" },
	{ label: "دفتر معین", value: "Moein" },
	{ label: "دفتر تفصیلی", value: "Tafsili" },
];
function set_account_label(report, ledger_type) {
	const label = ledger_type === "Kol" ? "حساب گروه / کل" :
		ledger_type === "Moein" ? "حساب معین" :
		ledger_type === "Tafsili" || ledger_type === "Journal" ? "حساب (اختیاری)" : __("Account");
	const account = report.get_filter("account");
	if (!account) return;
	account.set_label(label);
	// MultiSelectList displays df.placeholder, independently of its field label.
	account.df.placeholder = label;
	account.update_status();
}
filters.unshift({
	fieldname: "ledger_type", label: "نوع دفتر", fieldtype: "Select",
	options: ledger_type_options, default: "Journal", reqd: 1,
	on_change(report) {
		const next = report.get_filter_value("ledger_type");
		if (!next || next === active_ledger_type) return;
		active_ledger_type = next;
		set_account_label(report, next);
		report.set_filter_value({
			account: [], tafsili_group: "", tafsili_leaf: "", layer_number: "",
			categorize_by: "", remarks_search: "", recorded_by: "", min_amount: "", max_amount: "",
		});
		// An unchanged final cleared field does not fire Frappe's refresh.
		// Refresh explicitly so the old book's rows never remain under a new label.
		report.refresh(true);
	},
});
const account_filter = filters.find((filter) => filter.fieldname === "account");
account_filter.get_data = (txt) => {
	const company = frappe.query_report.get_filter_value("company");
	const ledger_type = frappe.query_report.get_filter_value("ledger_type");
	if (!company) return [];
	if (ledger_type === "Kol") {
		return frappe.call({
			method: "rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger.get_group_account_options",
			args: { company, txt },
		}).then((response) => response.message || []);
	}
	// Memorandum (انتظامی) accounts belong to their own ledger only.
	return frappe.db.get_link_options("Account", txt, {
		company, is_memorandum: 0, ...(ledger_type === "Moein" ? { is_group: 0 } : {}),
	});
};
const category = filters.find((filter) => filter.fieldname === "categorize_by");
category.default = "";
// ERPNext rejects "Categorize by Account" for a single posting account, and only
// the Moein book offers categories, so the choice could never produce a report.
category.options = category.options.filter((option) => option?.value !== "Categorize by Account");
category.depends_on = "eval:doc.ledger_type == 'Moein' && doc.account && doc.account.length";
filters.find((filter) => filter.fieldname === "ignore_err").label = "نادیده گرفتن اسناد تسعیر ارز و سود/زیان ارز";
filters.find((filter) => filter.fieldname === "disable_opening_balance_calculation").label = "عدم محاسبه مانده اول دوره";
filters.find((filter) => filter.fieldname === "disable_opening_balance_calculation").depends_on =
	"eval:doc.ledger_type != 'Journal'";
filters.find((filter) => filter.fieldname === "show_opening_entries").depends_on =
	"eval:doc.ledger_type != 'Journal' && !doc.disable_opening_balance_calculation";
for (const fieldname of ["show_net_values_in_party_account", "show_amount_in_company_currency"]) {
	filters.find((filter) => filter.fieldname === fieldname).depends_on =
		"eval:doc.ledger_type == 'Moein' && doc.account && doc.account.length";
}
filters.find((filter) => filter.fieldname === "voucher_no").on_change = () => {
	const account = frappe.query_report.get_filter_value("account");
	frappe.query_report.set_filter_value("categorize_by",
		frappe.query_report.get_filter_value("ledger_type") === "Moein" && account?.length
			? "Categorize by Voucher (Consolidated)" : "");
};
filters.push(
	{
		fieldname: "remarks_search", label: "جستجو در شرح", fieldtype: "Data",
		depends_on: "eval:doc.ledger_type == 'Journal'",
	},
	{
		fieldname: "recorded_by", label: "ثبت‌کننده", fieldtype: "Link", options: "User",
		depends_on: "eval:doc.ledger_type == 'Journal'",
	},
	{
		fieldname: "min_amount", label: "مبلغ ردیف از", fieldtype: "Float",
		depends_on: "eval:doc.ledger_type == 'Journal'",
	},
	{
		fieldname: "max_amount", label: "مبلغ ردیف تا", fieldtype: "Float",
		depends_on: "eval:doc.ledger_type == 'Journal'",
	},
	{
		fieldname: "tafsili_group", label: __("Tafsili Group"), fieldtype: "Link",
		options: "Tafsili Group",
		depends_on: "eval:doc.ledger_type == 'Tafsili'",
		get_query: () => ({ filters: { company: frappe.query_report.get_filter_value("company") } }),
		on_change: () => {
			frappe.query_report.set_filter_value("tafsili_leaf", "");
			frappe.query_report.set_filter_value("categorize_by", "");
		},
	},
	{
		fieldname: "tafsili_leaf", label: __("Tafsili Leaf"), fieldtype: "Link",
		options: "Tafsili Leaf",
		depends_on: "eval:doc.ledger_type == 'Tafsili'",
		get_query: () => {
			const query_filters = { company: frappe.query_report.get_filter_value("company") };
			const group = frappe.query_report.get_filter_value("tafsili_group");
			if (group) query_filters.tafsili_group = group;
			return { filters: query_filters };
		},
		on_change: () => {
			if (frappe.query_report.get_filter_value("tafsili_leaf")) {
				frappe.query_report.set_filter_value("categorize_by", "");
			}
		},
	},
	{
		fieldname: "layer_number", label: __("Layer Number"), fieldtype: "Int",
		depends_on: "eval:doc.ledger_type == 'Tafsili' && (doc.tafsili_leaf || doc.tafsili_group)",
	},
	// Documents that open or close the books can be left out of every ledger.
	{ fieldname: "exclude_opening_documents", label: "نادیده گرفتن اسناد افتتاحیه", fieldtype: "Check", default: 0 },
	{ fieldname: "exclude_closing_documents", label: "نادیده گرفتن اسناد اختتامیه", fieldtype: "Check", default: 0 },
	{
		fieldname: "exclude_account_closing_documents", label: "نادیده گرفتن اسناد بستن حساب‌ها",
		fieldtype: "Check", default: 0,
	},
	{
		fieldname: "show_voucher_totals", label: "نمایش جمع سند", fieldtype: "Check",
		default: 1,
		depends_on: "eval:doc.ledger_type == 'Journal'",
	},
	{
		fieldname: "show_tafsili_summary_rows", label: "نمایش مانده اول و پایان دوره", fieldtype: "Check",
		default: 1,
		depends_on: "eval:doc.ledger_type == 'Tafsili'",
	},
);

// A fiscal year only fills the two dates; the report itself still runs on them.
const fiscal_year_filter = {
	fieldname: "fiscal_year", label: __("Fiscal Year"), fieldtype: "Link", options: "Fiscal Year",
	get_query: () => ({
		query: "rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger.fiscal_year_query",
		filters: { company: frappe.query_report.get_filter_value("company") },
	}),
	on_change: async (report) => {
		const fiscal_year = report.get_filter_value("fiscal_year");
		if (!fiscal_year) return;
		const response = await frappe.db.get_value(
			"Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"]
		);
		if (!response.message?.year_start_date) return;
		report.set_filter_value({
			from_date: response.message.year_start_date, to_date: response.message.year_end_date,
		});
	},
};
filters.splice(filters.findIndex((filter) => filter.fieldname === "from_date"), 0, fiscal_year_filter);

// Keep all selectors together. The inherited General Ledger checkboxes must
// follow the Tafsili selectors, including when accounting dimensions are added.
const selection_filters = filters.filter((filter) => filter.fieldtype !== "Check");
const check_filters = filters.filter((filter) => filter.fieldtype === "Check");
const ordered_filters = [...selection_filters, ...check_filters];

const LABEL_MARKERS = {
	tafsili_section: ["strong", "rahparvaz-tafsili-section-marker"],
	voucher_total: ["span", "rahparvaz-voucher-total-marker"],
	opening: ["span", "rahparvaz-tafsili-summary-marker"],
	closing: ["span", "rahparvaz-tafsili-summary-marker"],
	account_total: ["span", "rahparvaz-tafsili-summary-marker"],
	grand_total: ["strong", "rahparvaz-ledger-grand-total-marker"],
};

function stripe_visible_rows(datatable) {
	// DataTable virtualizes rows, so DOM nth-child changes as the viewport moves.
	// Use the current report order, including after sorting or filtering.
	const ranks = new Map(
		(datatable.bodyRenderer?.visibleRowIndices || []).map((row_index, rank) => [String(row_index), rank])
	);
	for (const row of datatable.bodyScrollable.querySelectorAll(".dt-row[data-row-index]")) {
		const rank = ranks.get(row.dataset.rowIndex);
		// The first row (rank 0) is shaded: odd rows grey, even rows white.
		row.classList.toggle("rahparvaz-ledger-alt-row", rank !== undefined && rank % 2 === 0);
		const row_number = row.querySelector(".dt-cell--col-0 .dt-cell__content");
		if (row_number) {
			row_number.style.visibility = row.querySelector(".rahparvaz-tafsili-section-marker")
				? "hidden" : "";
		}
	}
}

frappe.query_reports["Iranian Accounting Ledger"] = {
	...base,
	// The stock General Ledger collapses its filters behind an arrow; the Iranian
	// reports show every filter, like the other reports of this app.
	collapsible_filters: false,
	filters: ordered_filters,
	async onload(report) {
		// Keep old report links useful: infer their book from existing selections.
		// This happens while Frappe suppresses refresh during route loading.
		let ledger_type = report.get_filter_value("ledger_type") || "Journal";
		if (!new URLSearchParams(window.location.search).has("ledger_type")) {
			if (report.get_filter_value("tafsili_leaf") || report.get_filter_value("tafsili_group")) {
				ledger_type = "Tafsili";
			} else {
				const accounts = report.get_filter_value("account") || [];
				if (accounts.length === 1) {
					const response = await frappe.db.get_value("Account", accounts[0], "is_group");
					ledger_type = response.message?.is_group ? "Kol" : "Moein";
				}
			}
			if (ledger_type !== report.get_filter_value("ledger_type")) {
				active_ledger_type = ledger_type;
				report.set_filter_value("ledger_type", ledger_type);
			}
		}
		active_ledger_type = ledger_type;
		set_account_label(report, ledger_type);
		// A second way in for when the result is empty and there is no table header.
		report.page.add_menu_item("ویرایش ستون‌ها", () => window.rahparvazLedgerColumns.open(report), true);
	},
	get_datatable_options(options) {
		// Order is chosen in the column editor, so dragging headers must not fight it.
		options.disableReorderColumn = true;
		window.rahparvazReportTables?.fitColumns(
			frappe.query_report.$report[0], options.columns, options.data, options
		);
		return options;
	},
	after_datatable_render(datatable) {
		frappe.query_report.$report.addClass("iranian-accounting-ledger-report");
		window.rahparvazLedgerColumns.install_button(datatable, frappe.query_report);
		if (!datatable.__rahparvazStripeObserver) {
			const observer = new MutationObserver(() => stripe_visible_rows(datatable));
			observer.observe(datatable.bodyScrollable, { childList: true, subtree: true });
			datatable.__rahparvazStripeObserver = observer;
		}
		stripe_visible_rows(datatable);
		if (!datatable.__rahparvazFitRefresh) {
			const originalRefresh = datatable.refresh;
			datatable.refresh = function (data, columns) {
				window.rahparvazReportTables?.fitColumns(
					this.wrapper, columns || this.options.columns, data || this.options.data, this.options
				);
				return originalRefresh.call(this, data, columns);
			};
			datatable.__rahparvazFitRefresh = true;
		}
	},
	formatter(value, row, column, data, default_formatter) {
		const row_type = data?.ledger_row_type;
		if (row_type === "tafsili_section" && [
			"debit", "credit", "balance", "voucher_difference",
			"debit_in_transaction_currency", "credit_in_transaction_currency",
		].includes(column.fieldname)) {
			return "";
		}
		// Section, total, opening and closing labels sit in the description column
		// (account title in the Journal); the style follows the row, not the column.
		if (["remarks", "account_title"].includes(column.fieldname) && LABEL_MARKERS[row_type]) {
			const [tag, marker] = LABEL_MARKERS[row_type];
			return `<${tag} class="${marker}">${frappe.utils.escape_html(value || "")}</${tag}>`;
		}
		if (column.fieldname === "account_title" && data?.gl_entry && data.account) {
			const href = frappe.router.make_url(["account", data.account]);
			return `<a href="${frappe.utils.escape_html(href)}">${frappe.utils.escape_html(data.account_title || "")}</a>`;
		}
		return default_formatter(value, row, column, data);
	},
};
// Accounting dimensions are filters of their own; Tafsili is selected by group and account.
frappe.call({
	method: "erpnext.accounts.doctype.accounting_dimension.accounting_dimension.get_dimensions",
	callback: (response) => {
		let position = selection_filters.length;
		for (const dimension of response.message?.[0] || []) {
			if (ordered_filters.some((filter) => filter.fieldname === dimension.fieldname)) continue;
			ordered_filters.splice(position++, 0, {
				fieldname: dimension.fieldname,
				label: __(dimension.label),
				fieldtype: "MultiSelectList",
				get_data: (txt) => frappe.db.get_link_options(dimension.document_type, txt),
			});
		}
	},
});
})();
