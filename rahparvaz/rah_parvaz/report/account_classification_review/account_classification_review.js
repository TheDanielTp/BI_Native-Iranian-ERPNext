const CLASSIFICATION_REVIEW = "Account Classification Review";
const EXPENSE_NATURES = [
	"Changes in Inventories of Finished Goods and Work in Progress",
	"Materials and Supplies Consumed",
	"Employee Benefits",
	"Depreciation of Property, Plant and Equipment",
	"Amortisation of Intangible Assets",
	"Other Expenses",
];
// financial_reporting/cash_flow.py ITEMS, in order.
const CASH_FLOW_ITEMS = [
	"Operations",
	"Income Tax",
	"Property, Plant and Equipment",
	"Assets Held for Sale",
	"Intangible Assets",
	"Investment Property",
	"Long-term Investments",
	"Short-term Investments",
	"Loans Granted",
	"Dividends Received",
	"Interest Received",
	"Share Capital",
	"Share Premium",
	"Treasury Shares",
	"Borrowings",
	"Interest Paid",
	"Lease Liabilities",
	"Dividends Paid",
];

frappe.query_reports[CLASSIFICATION_REVIEW] = {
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
			default: erpnext.utils.get_fiscal_year(frappe.datetime.get_today(), true)[1],
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: erpnext.utils.get_fiscal_year(frappe.datetime.get_today(), true)[2],
		},
		{
			// Classify the Kol accounts; their Moein accounts take it.
			fieldname: "level",
			label: "سطح",
			fieldtype: "Select",
			options: [
				{ value: "Moein", label: "حساب معین" },
				{ value: "Kol", label: "حساب کل" },
			],
			default: "Moein",
		},
		{
			// The performance statements' category and nature, or the cash-flow statement's item.
			fieldname: "classification",
			label: "طبقه‌بندی",
			fieldtype: "Select",
			options: [
				{ value: "", label: "صورت‌های عملکرد مالی" },
				{ value: "Cash Flow", label: "صورت جریان‌های نقدی" },
			],
		},
		{
			fieldname: "only_issues",
			label: __("Only Accounts Needing Attention"),
			fieldtype: "Check",
			default: 1,
		},
	],

	get_datatable_options(options) {
		return Object.assign(options, { checkboxColumn: true });
	},

	onload(report) {
		report.page.add_inner_button(__("Assign Classification"), () =>
			assign_classification(report)
		);
		report.page.add_inner_button(__("Take Kol Classification"), () =>
			inherit_classification(report)
		);
	},

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "status_label" && data) {
			const ok = data.status === "Classified";
			value = `<span class="indicator-pill ${ok ? "green" : "red"}">${value}</span>`;
		}
		if (column.fieldname === "expense_nature" && data?.expense_nature) {
			value = __(data.expense_nature);
		}
		if (column.fieldname === "cash_flow_item" && data?.cash_flow_item) {
			value = __(data.cash_flow_item);
		}
		return value;
	},
};

function checked_accounts(report) {
	const checked = report.datatable?.rowmanager.getCheckedRows() || [];
	const accounts = checked.map((index) => report.data[index]?.account).filter(Boolean);
	if (!accounts.length) frappe.msgprint(__("Select one or more accounts first."));
	return accounts;
}

function inherit_classification(report) {
	const accounts = checked_accounts(report);
	if (!accounts.length) return;
	frappe.call({
		method: "rahparvaz.rah_parvaz.report.account_classification_review.account_classification_review.inherit_classification",
		args: { accounts, classification: report.get_filter_value("classification") },
		freeze: true,
		callback: () => report.refresh(),
	});
}

function assign_classification(report) {
	const accounts = checked_accounts(report);
	if (!accounts.length) return;
	const cash_flow = report.get_filter_value("classification") === "Cash Flow";
	const dialog = new frappe.ui.Dialog({
		title: __("Assign Classification"),
		fields: cash_flow
			? [
					{
						fieldname: "cash_flow_item",
						label: __("Cash Flow Item"),
						fieldtype: "Select",
						reqd: 1,
						options: CASH_FLOW_ITEMS.map((item) => ({ value: item, label: __(item) })),
					},
			  ]
			: [
					{
						fieldname: "account_category",
						label: __("Account Category"),
						fieldtype: "Link",
						options: "Account Category",
					},
					{
						fieldname: "expense_nature",
						label: __("Expense Nature"),
						fieldtype: "Select",
						options: [{ value: "", label: "" }].concat(
							EXPENSE_NATURES.map((nature) => ({ value: nature, label: __(nature) }))
						),
					},
			  ],
		primary_action_label: __("Assign"),
		primary_action(values) {
			frappe.call({
				method: "rahparvaz.rah_parvaz.report.account_classification_review.account_classification_review.assign_classification",
				args: { accounts, ...values },
				freeze: true,
				callback() {
					dialog.hide();
					report.refresh();
				},
			});
		},
	});
	dialog.show();
}
