// صورت تغییرات در حقوق مالکانه: amounts in the Iranian style of the other statements
// (public/js/performance_statements.js): negatives in parentheses, zero as a dash, Persian digits.
frappe.query_reports["Iranian Statement of Changes in Equity"] = {
	// Chooses its own year, like the other Iranian statements: report_fiscal_year.js leaves it alone, and the load fills the
	// company's latest ended year (performance_statements.js).
	rahparvaz_statement: true,
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
			// A company from a link keeps the link's year (performance_statements.js).
			on_change: (report) => rahparvaz.performance_statements.company_changed(report),
		},
		{
			fieldname: "fiscal_year",
			label: __("Fiscal Year"),
			fieldtype: "Link",
			options: "Fiscal Year",
			reqd: 1,
		},
		{
			fieldname: "comparative",
			label: "مقایسه با سال قبل",
			fieldtype: "Check",
			default: 1,
		},
		{
			fieldname: "unit",
			label: "واحد مبالغ",
			fieldtype: "Select",
			options: [
				{ value: "", label: "طبق پروفایل شرکت" },
				{ value: "Rial", label: "ریال" },
				{ value: "Thousand Rial", label: "هزار ریال" },
				{ value: "Million Rial", label: "میلیون ریال" },
			],
		},
	],
	onload(report) {
		// The «صورت‌های مالی» menu of the Iranian statements (statement_switcher.js).
		globalThis.rahparvaz?.statement_switcher?.add(report);
		// The year is required: the load waits for the default year (performance_statements.js).
		if (!report.get_filter_value("fiscal_year")) {
			return rahparvaz.performance_statements.set_default_year(report);
		}
	},
	formatter(value, row, column, data, default_formatter) {
		if (!data) return default_formatter(value, row, column, data);
		const statements = rahparvaz.performance_statements;
		if (column.fieldname.startsWith("component_") || column.fieldname === "total") {
			if (data.is_heading) return "";
			const text = statements.amount(value);
			return data.bold ? `<b>${text}</b>` : text;
		}
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "label") {
			const text = statements.persian(value);
			return data.bold || data.is_heading ? `<b>${text}</b>` : text;
		}
		return value;
	},
};
