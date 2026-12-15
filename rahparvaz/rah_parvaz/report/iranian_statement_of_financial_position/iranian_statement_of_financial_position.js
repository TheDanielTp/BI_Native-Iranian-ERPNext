const POSITION_REPORT = "Iranian Statement of Financial Position";
const position_settings = $.extend(true, {}, erpnext.financial_statements);
const POSITION_PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹";

function format_position_axis_number(value) {
	const number = Number(value);
	if (!Number.isFinite(number)) return value;
	const magnitude = Math.abs(number);
	const units = [
		[1e12, "تریلیون"],
		[1e9, "میلیارد"],
		[1e6, "میلیون"],
		[1e3, "هزار"],
	];
	const unit = units.find(([threshold]) => magnitude >= threshold);
	const scaled = unit ? number / unit[0] : number;
	const formatted = new Intl.NumberFormat("fa-IR", { maximumFractionDigits: 1 }).format(scaled);
	return unit ? `${formatted} ${unit[1]}` : formatted;
}

function parse_position_level(value) {
	const normalized = String(value ?? "").replace(/[۰-۹٠-٩]/g, (digit) => {
		const persian = POSITION_PERSIAN_DIGITS.indexOf(digit);
		return String(persian >= 0 ? persian : "٠١٢٣٤٥٦٧٨٩".indexOf(digit));
	});
	return Number.parseInt(normalized, 10) || 1;
}

function show_position_level(report, level) {
	report.$tree_footer
		?.find("#tree-level")
		.val(String(level).replace(/[0-9]/g, (digit) => POSITION_PERSIAN_DIGITS[Number(digit)]));
}

frappe.query_reports[POSITION_REPORT] = position_settings;
// The statement opens on the same year as the Iranian P&L and comprehensive income: the
// company's latest ended year, or else its current one (report_fiscal_year.js).
position_settings.rahparvaz_statement_year = true;
erpnext.utils.add_dimensions(POSITION_REPORT, 10);

// Keep the standard Balance Sheet's filters and interactions. The account tree
// itself provides the rows; only its code and title are displayed separately.
position_settings.filters.push(
	{
		fieldname: "group_by_dimension",
		label: __("Group by Dimension"),
		fieldtype: "Select",
		options: erpnext.financial_statements.get_accounting_dimension_options(),
		depends_on: "eval: !doc.report_template",
	},
	{
		fieldname: "report_template",
		label: __("Report Template"),
		fieldtype: "Link",
		options: "Financial Report Template",
		get_query: { filters: { report_type: "Balance Sheet", disabled: 0 } },
	},
	{
		fieldname: "show_account_details",
		label: __("Account Detail Level"),
		fieldtype: "Select",
		options: ["Summary", "Account Breakdown"],
		default: "Summary",
		depends_on: "eval:doc.report_template",
	},
	{
		fieldname: "selected_view",
		label: __("Select View"),
		fieldtype: "Select",
		options: [
			{ value: "Report", label: __("Report View") },
			{ value: "Growth", label: __("Growth View") },
		],
		default: "Report",
		reqd: 1,
	},
	{
		fieldname: "accumulated_values",
		label: __("Accumulated Values"),
		fieldtype: "Check",
		default: 1,
	},
	{
		fieldname: "include_default_book_entries",
		label: __("Include Default FB Entries"),
		fieldtype: "Check",
		default: 1,
	},
	// Iranian books close the permanent accounts with a closing document dated on the
	// last day of the year, so a statement for that day starts without it by default.
	{
		fieldname: "exclude_opening_documents",
		label: "نادیده گرفتن اسناد افتتاحیه",
		fieldtype: "Check",
		default: 0,
	},
	{
		fieldname: "exclude_closing_documents",
		label: "نادیده گرفتن اسناد اختتامیه",
		fieldtype: "Check",
		default: 1,
	},
	{
		fieldname: "exclude_account_closing_documents",
		label: "نادیده گرفتن اسناد بستن حساب‌ها",
		fieldtype: "Check",
		default: 0,
	},
	{
		fieldname: "show_zero_values",
		label: __("Show zero values"),
		fieldtype: "Check",
		depends_on: "eval:!doc.report_template",
	},
	{
		fieldname: "show_parent_levels",
		label: __("Show Parent Levels"),
		fieldtype: "Check",
		default: 1,
		on_change: () => apply_position_level(frappe.query_report),
	},
	{
		fieldname: "show_lower_levels",
		label: __("Show Lower Levels"),
		fieldtype: "Check",
		default: 0,
		on_change: () => apply_position_level(frappe.query_report),
	}
);

position_settings.export_hidden_cols = true;
const stock_formatter = position_settings.formatter;
position_settings.formatter = function (value, row, column, data, default_formatter, filter) {
	if (data?.statement_separator) {
		column.link_onclick = null;
		column.is_tree = false;
		return column.fieldname === "account_title"
			? '<span class="iranian-position-separator" aria-hidden="true"></span>'
			: "";
	}
	if (column.fieldname === "account_title" && data?.statement_total) {
		// ERPNext's totals and provisional rows are not Account documents.
		column.link_onclick = null;
		column.is_tree = false;
		const title = frappe.utils.escape_html(data.account_title || "");
		return `<span class="iranian-position-heading">${title}</span>`;
	}
	if (column.fieldname === "account_title" && data?.statement_account) {
		// Render the Account master's exact title, while retaining ledger drilldown.
		column.link_onclick = null;
		column.is_tree = true;
		const title = frappe.utils.escape_html(data.account_title || "");
		const action = frappe.utils.escape_html(
			`erpnext.financial_statements.open_general_ledger(${JSON.stringify(
				data
			)}); return false;`
		);
		return `<a href="#" onclick="${action}"${
			data.is_group ? ' class="iranian-position-heading"' : ""
		}>${title}</a>`;
	}
	if (
		frappe.query_report.get_filter_value("selected_view") === "Growth" &&
		!frappe.query_report.get_filter_value("report_template")
	) {
		// ERPNext detects growth columns by numeric position. Splitting Account
		// into code and title shifts the first period into that position, so use
		// period fieldnames instead. The first period remains a currency baseline.
		const periods = (frappe.query_report.columns || []).filter(
			(item) => item.fieldtype === "Currency" && item.fieldname !== "total"
		);
		if (periods.slice(1).some((item) => item.fieldname === column.fieldname)) {
			return erpnext.financial_statements._format_special_view(
				value,
				row,
				column,
				data,
				default_formatter
			);
		}
		return erpnext.financial_statements._format_standard_report(
			value,
			row,
			column,
			data,
			default_formatter,
			filter
		);
	}
	return stock_formatter.call(this, value, row, column, data, default_formatter, filter);
};

// ERPNext's onload fills empty period dates only after the report has loaded, from today's
// year of the user's default company, and that change runs the report a second time. They are
// filled here first, from the selected years, while the load still holds the report back.
function fill_position_period(report) {
	const value = (name) => report.get_filter_value(name);
	const from_year = value("from_fiscal_year") || value("to_fiscal_year");
	const to_year = value("to_fiscal_year") || from_year;
	if (!to_year || (value("period_start_date") && value("period_end_date"))) {
		return Promise.resolve();
	}
	const year = (name) =>
		frappe.model.with_doc("Fiscal Year", name).then(() => frappe.model.get_doc("Fiscal Year", name));
	return Promise.all([year(from_year), year(to_year)])
		.then(async ([from, to]) => {
			if (!value("period_start_date") && from?.year_start_date) {
				await report.get_filter("period_start_date").set_value(from.year_start_date);
			}
			if (!value("period_end_date") && to?.year_end_date) {
				await report.get_filter("period_end_date").set_value(to.year_end_date);
			}
		})
		.catch(() => {});
}

const stock_onload = position_settings.onload;
position_settings.onload = function (report) {
	return fill_position_period(report).then(() => position_onload.call(this, report));
};

function position_onload(report) {
	// The «صورت‌های مالی» menu opens the Iranian statements, not ERPNext's (statement_switcher.js).
	const switcher = globalThis.rahparvaz?.statement_switcher;
	if (switcher) switcher.without_stock_menu(report, () => stock_onload.call(this, report));
	else stock_onload.call(this, report);
	switcher?.add(report);
	if (report._iranian_position_wrapped) return;
	report._iranian_position_wrapped = true;
	report._iranian_position_level = position_settings.initial_depth + 1;
	const stock_get_chart_options = report.get_chart_options.bind(report);
	report.get_chart_options = function (data) {
		const options = stock_get_chart_options(data);
		if (options?.axisOptions)
			options.axisOptions.numberFormatter = format_position_axis_number;
		return options;
	};

	if (!document.getElementById("iranian-position-level-style")) {
		$(`<style id="iranian-position-level-style">
			.iranian-position-heading { font-weight: 600; }
		</style>`).appendTo(document.head);
	}

	const stock_set_tree_level = report.set_tree_level.bind(report);
	report.set_tree_level = function (...args) {
		stock_set_tree_level(...args);
		this._iranian_position_level = parse_position_level(
			this.$tree_footer?.find("#tree-level").val()
		);
		apply_position_level(this);
	};
	const stock_expand_all = report.expand_all_rows.bind(report);
	report.expand_all_rows = function (...args) {
		stock_expand_all(...args);
		this._iranian_position_level = parse_position_level(
			this.$tree_footer?.find("#tree-level").val()
		);
		apply_position_level(this);
	};
	const stock_collapse_all = report.collapse_all_rows.bind(report);
	report.collapse_all_rows = function (...args) {
		stock_collapse_all(...args);
		this._iranian_position_level = 1;
		apply_position_level(this);
	};
	const stock_show_footer = report.show_footer_message.bind(report);
	report.show_footer_message = function (...args) {
		stock_show_footer(...args);
		show_position_level(this, this._iranian_position_level);
		apply_position_level(this);
	};
}

position_settings.after_datatable_render = function () {
	const report = frappe.query_report;
	if (report.datatable && report._iranian_position_sort_datatable !== report.datatable) {
		report.datatable.on("onSortColumn", () => apply_position_level(report));
		report._iranian_position_sort_datatable = report.datatable;
	}
	apply_position_level(report);
};

function renumber_position_rows(report, datamanager) {
	const serial_index = datamanager.getColumnIndexById("_rowIndex");
	if (serial_index < 0) return serial_index;
	let number = 0;
	for (const index of datamanager.rowViewOrder ||
		datamanager.getRows().map((row) => row.meta.rowIndex)) {
		const row = datamanager.getRow(index);
		if (!row?.[serial_index]) continue;
		const content = report.data?.[index]?.statement_separator ? "" : String(++number);
		if (row[serial_index].content !== content) {
			row[serial_index].content = content;
			// DataTable caches formatted cell HTML across tree-level redraws.
			row[serial_index].html = null;
		}
	}
	return serial_index;
}

function apply_position_level(report) {
	if (!report?.datatable?.rowmanager?.datamanager || !report.$report) return;
	const manager = report.datatable.rowmanager;
	const rows = manager.datamanager.getRows();
	const serial_index = renumber_position_rows(report, manager.datamanager);
	const max_depth = rows.reduce((max, row) => Math.max(max, Number(row.meta.indent) || 0), 0);
	const level = Math.min(
		max_depth + 1,
		Math.max(1, parse_position_level(report._iranian_position_level))
	);
	report._iranian_position_level = level;
	show_position_level(report, level);
	const depth = level - 1;
	const show_parents = [1, "1", true].includes(report.get_filter_value("show_parent_levels"));
	const show_lower = [1, "1", true].includes(report.get_filter_value("show_lower_levels"));
	report.$report.addClass("iranian-position-report");
	report.$report.toggleClass("iranian-position-no-expand", !show_lower);
	if (show_parents && !show_lower) {
		// Retain ERPNext's native tree behavior for the default view.
		manager.setTreeDepth(depth);
	} else {
		// A selected level is always visible. Each checkbox independently adds
		// ancestors or descendants; totals and separators are always retained.
		// Filter the virtualized table's row set rather than hiding DOM nodes.
		rows.forEach((row) => {
			if (!row.meta.isLeaf) {
				row.meta.isTreeNodeClose = !show_lower && row.meta.indent >= depth;
			}
		});
		manager.showRows(
			rows
				.filter(
					(row) =>
						row.meta.indent === depth ||
						(show_parents && row.meta.indent < depth) ||
						(show_lower && row.meta.indent > depth) ||
						report.data?.[row.meta.rowIndex]?.statement_total ||
						report.data?.[row.meta.rowIndex]?.statement_separator
				)
				.map((row) => row.meta.rowIndex)
		);
	}
	// Parent rows above the shown depth are bold; their background comes from the shared
	// table style (table_rows.js), in the theme's total colours by depth.
	const style_depth = show_lower ? max_depth : depth;
	const parent_styles = Array.from(
		{ length: style_depth },
		(_, index) =>
			`.iranian-position-report .dt-row[data-indent="${index}"] .dt-cell__content { font-weight: 600; }`
	);
	const separator_style = `.iranian-position-report .dt-row:has(.iranian-position-separator) .dt-cell {
		background: var(--dt-cell-bg) !important;
	}
	${
		serial_index < 0
			? ""
			: `.iranian-position-report .dt-row:has(.iranian-position-separator) .dt-cell--col-${serial_index} .dt-cell__content {
		visibility: hidden;
	}`
	}`;
	document.getElementById("iranian-position-level-style").textContent = `
		.iranian-position-heading { font-weight: 600; }
		.iranian-position-report.iranian-position-no-expand .dt-tree-node__toggle {
			display: none !important;
		}
		${parent_styles.join("\n")}
		${separator_style}
	`;
}
