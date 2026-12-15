// The «صورت‌های مالی» menu of the Iranian statements. ERPNext's statement script adds a menu of
// that name that opens its own Balance Sheet, Profit and Loss and Cash Flow, and the Iranian
// Statement of Financial Position inherits it. In the Iranian statements the menu opens the
// Iranian statements instead, carrying the company, year, book, cost centre and project.
// ERPNext's own reports keep their menu.
(() => {
	"use strict";

	const POSITION = "Iranian Statement of Financial Position";
	const STATEMENTS = [
		POSITION,
		"Iranian Profit and Loss Statement",
		"Iranian Statement of Comprehensive Income",
		"Iranian Statement of Changes in Equity",
		"Iranian Statement of Cash Flows",
	];
	const SHARED = ["company", "finance_book", "cost_center", "project"];

	function route_filters(report, target) {
		// An empty multi-select (cost centre, project) comes back as an empty list.
		const value = (name) => {
			const given = report.get_filter_value(name);
			return Array.isArray(given) && !given.length ? null : given;
		};
		const filters = {};
		for (const name of SHARED) if (value(name)) filters[name] = value(name);

		// The position statement names a range of years; the performance statements one year.
		const year = value("fiscal_year") || value("to_fiscal_year");
		if (target === POSITION) {
			if (value("to_fiscal_year")) {
				for (const name of ["filter_based_on", "period_start_date", "period_end_date"])
					if (value(name)) filters[name] = value(name);
				filters.from_fiscal_year = value("from_fiscal_year") || year;
				filters.to_fiscal_year = value("to_fiscal_year");
			} else if (year) {
				Object.assign(filters, {
					filter_based_on: "Fiscal Year",
					from_fiscal_year: year,
					to_fiscal_year: year,
				});
			}
		} else if (year) {
			filters.fiscal_year = year;
		}
		return filters;
	}

	function add(report) {
		const page = report?.page;
		if (!page) return;
		const menu = page.add_custom_button_group(__("Financial Statements"));
		for (const target of STATEMENTS) {
			page.add_custom_menu_item(menu, __(target), () =>
				frappe.set_route("query-report", target, route_filters(report, target))
			);
		}
		return menu;
	}

	// Run ERPNext's onload without the menu it adds; every other part of it stays.
	function without_stock_menu(report, run) {
		const page = report?.page;
		if (!page) return run();
		const label = __("Financial Statements");
		const stock_menu = {};
		const own = ["add_custom_button_group", "add_custom_menu_item"].filter((name) =>
			Object.prototype.hasOwnProperty.call(page, name)
		);
		const add_group = page.add_custom_button_group;
		const add_item = page.add_custom_menu_item;
		page.add_custom_button_group = function (name, ...rest) {
			return name === label ? stock_menu : add_group.call(this, name, ...rest);
		};
		page.add_custom_menu_item = function (parent, ...rest) {
			return parent === stock_menu ? null : add_item.call(this, parent, ...rest);
		};
		try {
			return run();
		} finally {
			page.add_custom_button_group = add_group;
			page.add_custom_menu_item = add_item;
			if (!own.includes("add_custom_button_group")) delete page.add_custom_button_group;
			if (!own.includes("add_custom_menu_item")) delete page.add_custom_menu_item;
		}
	}

	frappe.provide("rahparvaz.statement_switcher");
	Object.assign(rahparvaz.statement_switcher, { STATEMENTS, route_filters, add, without_stock_menu });
})();
