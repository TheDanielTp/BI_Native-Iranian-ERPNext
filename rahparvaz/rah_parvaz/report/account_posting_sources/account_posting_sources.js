const posting_sources_period = (report) => [
	report.get_filter_value("from_date"),
	report.get_filter_value("to_date"),
];

// Open on this fiscal year or, for a company with nothing in it yet, on its latest year with postings, so that the report
// doesn't open empty. Dates that the user or a link gave stay.
async function posting_sources_open_period(report) {
	const company = report.get_filter_value("company");
	const own = () => String(posting_sources_period(report)) === String(report.period_of_its_own);
	if (!company || !own()) return;
	const period = await frappe
		.xcall(
			"rahparvaz.rah_parvaz.report.account_posting_sources.account_posting_sources.opening_period",
			{ company }
		)
		.catch(() => null);
	// Another company or other dates may have been chosen meanwhile.
	if (!period || !own() || company !== report.get_filter_value("company")) return;
	const no_refresh = report._no_refresh;
	report._no_refresh = true;
	try {
		await report.get_filter("from_date").set_value(period[0]);
		await report.get_filter("to_date").set_value(period[1]);
	} finally {
		report._no_refresh = no_refresh;
	}
	report.period_of_its_own = posting_sources_period(report);
}

frappe.query_reports["Account Posting Sources"] = {
	// After a link's filters are set and before the first run.
	onload(report) {
		report.period_of_its_own = ["from_date", "to_date"].map(
			(name) => report.get_filter(name).df.default
		);
		return posting_sources_open_period(report);
	},
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
			on_change: async (report) => {
				// While the report loads, ``onload`` sets the period.
				if (report._no_refresh) return;
				await posting_sources_open_period(report);
				report.refresh(true);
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
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "view",
			label: __("View"),
			fieldtype: "Select",
			options: [
				{ value: "Accounts", label: __("Accounts") },
				{ value: "Outside the Sources", label: __("Outside the Sources") },
			],
			default: "Accounts",
		},
		{
			fieldname: "account",
			label: __("Account"),
			fieldtype: "Link",
			options: "Account",
			get_query: () => ({
				filters: {
					company: frappe.query_report.get_filter_value("company"),
					is_memorandum: 0,
				},
			}),
		},
	],
};
