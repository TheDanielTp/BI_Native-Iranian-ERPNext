// Reports with a company and fiscal-year filters (ERPNext's Trial Balance and financial
// statements among them) take their default year from frappe.boot.current_fiscal_year, which
// ERPNext fills for the user's default company and today only, and keep it when the company
// changes. Another company then got an empty year or one that is not its own, and an error.
// Here the year follows the selected company: the year covering today, or else the company's
// latest one. Filters that a link or a bookmark gives win over that.
// Reports whose dates follow the year (those with a handler on it) get year and dates
// together, so that they never ask the server for one year with the dates of another.
// The Iranian performance statements choose their own year (performance_statements.js); the
// Iranian statement of financial position (rahparvaz_statement_year) takes that same year, the
// company's latest ended one, so that the three statements open on one year.
(() => {
	"use strict";
	const proto = frappe.views.QueryReport?.prototype;
	if (!proto || proto.rahparvazFiscalYear) return;
	proto.rahparvazFiscalYear = true;

	const YEARS = ["fiscal_year", "from_fiscal_year", "to_fiscal_year"];

	const filter = (report, name) =>
		(report.filters || []).find((field) => (field.df?.fieldname || field.fieldname) === name);

	function year_filters(report) {
		if (report.report_settings?.rahparvaz_statement || !filter(report, "company")) return [];
		return YEARS.map((name) => filter(report, name)).filter(
			(field) => (field?.df?.options || field?.options) === "Fiscal Year"
		);
	}

	const dates_follow_year = (report) =>
		!!(
			filter(report, "fiscal_year")?.on_change &&
			filter(report, "from_date") &&
			filter(report, "to_date")
		);

	// The statement of financial position keeps a date range for its «بازه تاریخ» mode; it
	// follows the year, so that switching to that mode shows the selected company's year.
	const period_follows_year = (report) =>
		!!(
			report.report_settings?.rahparvaz_statement_year &&
			filter(report, "period_start_date") &&
			filter(report, "period_end_date")
		);

	function company_year(company, report) {
		if (report?.report_settings?.rahparvaz_statement_year) {
			return frappe
				.xcall("rahparvaz.financial_reporting.statements.default_fiscal_year", { company })
				.catch(() => null);
		}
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

	// Change filters without their handlers and without running the report.
	async function quietly(report, fields, change) {
		const no_refresh = report._no_refresh;
		const handlers = fields.map((field) => field.on_change);
		report._no_refresh = true;
		fields.forEach((field) => (field.on_change = () => {}));
		try {
			return await change();
		} finally {
			fields.forEach((field, i) => (field.on_change = handlers[i]));
			report._no_refresh = no_refresh;
		}
	}

	async function set_dates(report, year, given = {}) {
		const doc = await frappe.model.with_doc("Fiscal Year", year);
		if (!doc) return;
		if (!given.from_date) await filter(report, "from_date").set_value(doc.year_start_date);
		if (!given.to_date) await filter(report, "to_date").set_value(doc.year_end_date);
	}

	async function follow_company(report) {
		const company = report.get_filter_value("company");
		const year = company && (await company_year(company, report));
		// Another company may have been chosen meanwhile; its own change sets the year.
		if (!year || company !== report.get_filter_value("company")) return;
		const years = year_filters(report);
		const with_dates = dates_follow_year(report);
		const with_period = period_follows_year(report);
		await quietly(report, years, async () => {
			for (const field of years) await field.set_value(year);
			if (with_dates) await set_dates(report, year);
			if (with_period) {
				const doc = await frappe.model.with_doc("Fiscal Year", year);
				if (doc) {
					await filter(report, "period_start_date").set_value(doc.year_start_date);
					await filter(report, "period_end_date").set_value(doc.year_end_date);
				}
			}
		});
	}

	function after_setup(report, result, year_given) {
		const years = year_filters(report);
		if (!years.length) return result;
		const company = filter(report, "company");
		if (!company.on_change) {
			company.on_change = (report) =>
				follow_company(report).then(() => report._no_refresh || report.refresh());
			company.on_change.rahparvazYear = true;
		}
		if (year_given || years.every((field) => field.get_value())) return result;
		// The report runs as soon as the filters are set up, so the year is filled first.
		return Promise.resolve(result).then(() => follow_company(report));
	}

	// The statements' year replaces ERPNext's default of today's year. It is looked up before
	// the filters are built and becomes their default: changing a filter once it is built runs
	// the report, since the load does not hold it back yet. A link's year still wins, since its
	// filters are applied after this.
	function statement_year_defaults(report) {
		const fields = report.report_settings.filters || [];
		const company = fields.find((df) => df.fieldname === "company")?.default;
		if (!company) return Promise.resolve(false);
		return company_year(company, report).then((year) => {
			if (!year) return false;
			for (const df of fields) {
				if (YEARS.includes(df.fieldname) && df.options === "Fiscal Year") df.default = year;
			}
			return true;
		});
	}

	const setup_filters = proto.setup_filters;
	proto.setup_filters = function (...args) {
		if (this.report_settings?.rahparvaz_statement_year) {
			return statement_year_defaults(this).then((given) =>
				after_setup(this, setup_filters.apply(this, args), given)
			);
		}
		return after_setup(this, setup_filters.apply(this, args), false);
	};

	const set_route_filters = proto.set_route_filters;
	proto.set_route_filters = async function (route_options) {
		const given = { ...(route_options || frappe.route_options) };
		const apply = () => set_route_filters.call(this, route_options);
		const years = year_filters(this);
		if (!years.length) return apply();

		const company = filter(this, "company");
		const follows = company.on_change?.rahparvazYear;
		const with_dates = dates_follow_year(this);
		const held = [...(follows ? [company] : []), ...(with_dates ? years : [])];
		const result = await quietly(this, held, async () => {
			const applied = await apply();
			if (with_dates && given.fiscal_year) await set_dates(this, given.fiscal_year, given);
			return applied;
		});
		if (follows && given.company && !YEARS.some((name) => given[name])) {
			// Dates without a year are the link's own choice; the year must not replace them.
			if (!given.from_date && !given.to_date) await follow_company(this);
		}
		return result;
	};
})();
