frappe.query_reports["Cheque Statement"] = {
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
			fieldname: "cheque_type",
			label: __("Type"),
			fieldtype: "Select",
			options: ["", "Received", "Issued"],
		},
		{
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: [
				"",
				"In Hand",
				"In Collection",
				"Collected",
				"Returned",
				"In Legal Action",
				"Written Off",
				"Endorsed",
				"Given Back",
				"Issued",
				"Cleared",
				"Cancelled",
			],
		},
		{
			fieldname: "party_type",
			label: __("Party Type"),
			fieldtype: "Select",
			options: ["", "Customer", "Supplier", "Employee", "Shareholder"],
		},
		{
			fieldname: "party",
			label: __("Party"),
			fieldtype: "Dynamic Link",
			get_options: () => frappe.query_report.get_filter_value("party_type"),
		},
		{
			fieldname: "term",
			label: __("Cheque Term"),
			fieldtype: "Select",
			options: ["", "Short-Term", "Long-Term"],
		},
		{
			fieldname: "nature",
			label: __("Cheque Nature"),
			fieldtype: "Select",
			options: ["", "Normal", "Guarantee"],
		},
		{ fieldname: "from_date", label: __("Due From"), fieldtype: "Date" },
		{ fieldname: "to_date", label: __("Due To"), fieldtype: "Date" },
		{
			fieldname: "as_on",
			label: __("As On"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
		},
	],
	onload(report) {
		report.page.add_inner_button(__("Move Long-Term Cheques to Current"), () =>
			move_to_current(report)
		);
	},
	formatter(value, row, column, data, default_formatter) {
		if (["cheque_type", "status", "term", "nature"].includes(column.fieldname))
			value = __(value);
		value = default_formatter(value, row, column, data);
		if (data && data.overdue && ["due_date", "days_to_due"].includes(column.fieldname))
			value = `<span class="text-danger">${value}</span>`;
		return value;
	},
};

// A long-term cheque expected within twelve months after the reporting date is current: each one gets a voucher on that date.
async function move_to_current(report) {
	const { company, as_on } = report.get_values();
	const rows = await frappe.xcall("rahparvaz.cheque.terms.get_due_for_current", {
		company,
		as_on,
	});
	const day = frappe.datetime.str_to_user(as_on);
	if (!rows.length) {
		frappe.msgprint(
			__("No long-term cheque is expected within twelve months after {0}.", [day])
		);
		return;
	}
	const esc = frappe.utils.escape_html;
	const list = rows
		.map(
			(row) =>
				`<tr><td>${esc(row.title)}</td><td>${__(
					row.cheque_type
				)}</td><td>${frappe.datetime.str_to_user(
					row.agreement_date || row.due_date
				)}</td><td class="text-right">${format_currency(row.amount)}</td><td>${
					row.moved_on
						? __("Moved on {0}: undo that step first", [
								frappe.datetime.str_to_user(row.moved_on),
						  ])
						: ""
				}</td></tr>`
		)
		.join("");
	const movable = rows.filter((row) => !row.moved_on).length;
	const dialog = new frappe.ui.Dialog({
		title: __("Move Long-Term Cheques to Current"),
		size: "large",
		fields: [
			{
				fieldtype: "HTML",
				options: `<p>${__(
					"These cheques are expected within twelve months after {0}, so they are current on that date. Each one gets a voucher dated {0}.",
					[day]
				)}</p><table class="table table-bordered"><tbody>${list}</tbody></table>`,
			},
		],
	});
	if (movable) {
		dialog.set_primary_action(__("Move {0} cheques", [movable]), async () => {
			dialog.disable_primary_action();
			const result = await frappe
				.xcall("rahparvaz.cheque.terms.move_to_current", { company, as_on })
				.finally(() => dialog.hide());
			frappe.show_alert({
				message: __("{0} cheques moved to current", [result.moved]),
				indicator: "green",
			});
			report.refresh();
		});
	}
	dialog.show();
}
