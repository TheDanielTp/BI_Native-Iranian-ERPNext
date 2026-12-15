// آمادگی سرفصل حساب‌ها (accounting/charts/readiness.py).
const CHART_READINESS = "Chart Readiness";
const READINESS_COLOURS = {
	Ready: "green",
	"Not Set": "red",
	"Not Valid": "orange",
	"Not Needed": "gray",
};

frappe.query_reports[CHART_READINESS] = {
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
			fieldname: "only_issues",
			label: __("Only Items Needing Attention"),
			fieldtype: "Check",
		},
	],

	get_datatable_options(options) {
		return Object.assign(options, { checkboxColumn: true });
	},

	onload(report) {
		report.page.add_inner_button(__("Assign Account"), () => assign_account(report));
	},

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "status_label" && data) {
			const colour = READINESS_COLOURS[data.status] || "gray";
			value = `<span class="indicator-pill ${colour}">${value}</span>`;
		}
		return value;
	},
};

function assign_account(report) {
	const checked = report.datatable?.rowmanager.getCheckedRows() || [];
	const rows = checked.map((index) => report.data[index]).filter((row) => row?.role);
	if (rows.length !== 1) {
		frappe.msgprint(__("Select one item that takes an account."));
		return;
	}
	const row = rows[0];
	const company = report.get_filter_value("company");
	const dialog = new frappe.ui.Dialog({
		title: row.requirement_label,
		fields: [
			{
				fieldname: "account",
				label: __("Account"),
				fieldtype: "Link",
				options: "Account",
				reqd: 1,
				default: row.account,
				get_query() {
					const filters = { company, is_group: 0, is_memorandum: 0, disabled: 0 };
					if (row.root_types) filters.root_type = ["in", row.root_types.split(",")];
					if (row.account_type) filters.account_type = row.account_type;
					return { filters };
				},
			},
		],
		primary_action_label: __("Assign"),
		primary_action(values) {
			frappe.call({
				method: "rahparvaz.accounting.charts.readiness.assign_role",
				args: { company, role: row.role, account: values.account },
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
