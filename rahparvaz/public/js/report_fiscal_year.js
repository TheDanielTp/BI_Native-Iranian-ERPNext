// Reports with a company and a fiscal-year filter (ERPNext's Trial Balance among them) take
// their default year from frappe.boot.current_fiscal_year, which ERPNext fills for the user's
// default company and today only, and keep it when the company changes. A company without a
// year covering today got an empty filter ("سال مالی None الزامی است"), and switching company
// kept the previous company's year. Here the year follows the selected company: the year
// covering today, or else the company's latest one. The Iranian statements choose their own
// year (performance_statements.js) and are left alone.
(() => {
	"use strict";
	const proto = frappe.views.QueryReport?.prototype;
	if (!proto || proto.rahparvazFiscalYear) return;
	proto.rahparvazFiscalYear = true;

	function company_year(company) {
		return frappe
			.xcall("erpnext.accounts.utils.get_fiscal_year", {
				date: frappe.datetime.get_today(),
				company,
				raise_on_missing: false,
			})
			.then(
				(year) =>
					year?.[0] ||
					frappe.xcall("rahparvaz.financial_reporting.statements.default_fiscal_year", {
						company,
					})
			)
			.catch(() => null);
	}

	// Setting the year runs the report's own fiscal-year handler (the Trial Balance fills
	// its dates from it), which refreshes the report; otherwise refresh here after a change.
	// The control is set directly: report.set_filter_value does not wait for the value.
	function set_year(report, after_change) {
		const company = report.get_filter_value("company");
		if (!company) return after_change ? report.refresh() : null;
		return company_year(company).then((year) => {
			if (year && year !== report.get_filter_value("fiscal_year")) {
				return report.get_filter("fiscal_year").set_value(year);
			}
			if (after_change) report.refresh();
		});
	}

	const setup_filters = proto.setup_filters;
	proto.setup_filters = function (...args) {
		const result = setup_filters.apply(this, args);
		const company = this.get_filter("company");
		const fiscal_year = this.get_filter("fiscal_year");
		if (
			!company ||
			(fiscal_year?.df?.options || fiscal_year?.options) !== "Fiscal Year" ||
			this.report_settings?.rahparvaz_statement
		)
			return result;
		if (!company.on_change) company.on_change = (report) => set_year(report, true);
		if (fiscal_year.get_value()) return result;
		// The report runs as soon as the filters are set up, so the year is filled first.
		return Promise.resolve(result).then(() => set_year(this, false));
	};
})();
