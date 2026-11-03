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
erpnext.utils.add_dimensions(POSITION_REPORT, 10);

// Two bases share this page. The statutory statement (the default) is the company's layout
// as Iranian Accounting Standard 1 presents it, with the page behaviour of the other Iranian
// statements (public/js/performance_statements.js). The books basis («طبق دفاتر») is
// ERPNext's Balance Sheet over the account tree, with its own filters and tree levels.
const POSITION_STATUTORY_ONLY = "eval:doc.basis != 'Books'";
const POSITION_BOOKS_DEPTH = position_settings.initial_depth;
const POSITION_BOOKS_FILTERS = [
	"filter_based_on",
	"period_start_date",
	"period_end_date",
	"from_fiscal_year",
	"to_fiscal_year",
	"periodicity",
	"presentation_currency",
	"group_by_dimension",
	"report_template",
	"show_account_details",
	"selected_view",
	"accumulated_values",
	"show_zero_values",
	"show_parent_levels",
	"show_lower_levels",
];

function position_statements() {
	return typeof rahparvaz === "undefined" ? null : rahparvaz.performance_statements;
}

function is_statutory_position(report = frappe.query_report) {
	return report?.get_filter_value?.("basis") === "Standard";
}

function books_only(filter) {
	const condition = (expression) =>
		expression
			? `eval:doc.basis == 'Books' && (${expression.replace(/^eval:\s*/, "")})`
			: "eval:doc.basis == 'Books'";
	filter.depends_on = condition(filter.depends_on);
	if (filter.mandatory_depends_on)
		filter.mandatory_depends_on = condition(filter.mandatory_depends_on);
}

Object.defineProperties(position_settings, {
	// The books are a tree of accounts; the statement is a list of lines.
	tree: { get: () => !is_statutory_position(), configurable: true, enumerable: true },
	initial_depth: {
		get: () => (is_statutory_position() ? undefined : POSITION_BOOKS_DEPTH),
		configurable: true,
		enumerable: true,
	},
	// The statutory statement's chart format (performance_statements.js).
	rahparvaz_statement: {
		get: () => is_statutory_position(),
		configurable: true,
		enumerable: true,
	},
});
position_settings.rahparvaz_balance_statement = true;
// The statutory statement prints with this report's print format; the books with Frappe's grid.
position_settings.get_pdf_format = (report, format) =>
	is_statutory_position(report) ? format : null;
position_statements()?.add_dimensions(POSITION_REPORT);

const position_company = position_settings.filters.find(
	(filter) => filter.fieldname === "company"
);
if (position_company) {
	// The statement's year follows the company, as in the other Iranian statements.
	position_company.on_change = (report) =>
		position_statements() ? position_statements().set_default_year(report) : report.refresh();
}
position_settings.filters.splice(
	position_settings.filters.indexOf(position_company) + 1,
	0,
	{
		fieldname: "basis",
		label: "مبنای گزارش",
		fieldtype: "Select",
		options: [
			{ value: "Standard", label: "صورت استاندارد" },
			{ value: "Books", label: "طبق دفاتر" },
		],
		default: "Standard",
		reqd: 1,
	},
	{
		fieldname: "fiscal_year",
		label: __("Fiscal Year"),
		fieldtype: "Link",
		options: "Fiscal Year",
		depends_on: POSITION_STATUTORY_ONLY,
	},
	{
		fieldname: "comparative",
		label: "مقایسه با سال قبل",
		fieldtype: "Check",
		default: 1,
		depends_on: POSITION_STATUTORY_ONLY,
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
		depends_on: POSITION_STATUTORY_ONLY,
	},
	{
		fieldname: "account_detail_level",
		label: "ریز حساب‌ها",
		fieldtype: "Select",
		options: [
			{ value: "", label: "بدون ریز حساب" },
			{ value: "Kol", label: "حساب کل" },
			{ value: "Moein", label: "حساب کل و معین" },
		],
		depends_on: POSITION_STATUTORY_ONLY,
	}
);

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
for (const filter of position_settings.filters) {
	if (POSITION_BOOKS_FILTERS.includes(filter.fieldname)) books_only(filter);
}

position_settings.export_hidden_cols = true;
const stock_formatter = position_settings.formatter;
position_settings.formatter = function (value, row, column, data, default_formatter, filter) {
	if (is_statutory_position())
		return position_statements().formatter(value, row, column, data, default_formatter);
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

const stock_onload = position_settings.onload;
position_settings.onload = function (report) {
	stock_onload.call(this, report);
	if (report._iranian_position_wrapped) return;
	report._iranian_position_wrapped = true;
	report._iranian_position_level = POSITION_BOOKS_DEPTH + 1;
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
	// The statutory statement's chart format and default fiscal year.
	position_statements()?.settings().onload(report);
};

position_settings.after_datatable_render = function (datatable) {
	const report = frappe.query_report;
	if (is_statutory_position(report)) {
		position_statements().after_datatable_render(datatable);
		return;
	}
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
	// The statement's lines are not an account tree.
	if (is_statutory_position(report)) return;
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
	const style_depth = show_lower ? max_depth : depth;
	const parent_styles = Array.from({ length: style_depth }, (_, index) => {
		const selector = `.iranian-position-report .dt-row[data-indent="${index}"]`;
		const strength = Math.min(25, 7 + (style_depth - index) * 5);
		return `${selector} .dt-cell { background: color-mix(in srgb, var(--text-color) ${strength}%, var(--bg-color)) !important; }
			${selector} .dt-cell__content { font-weight: 600; }`;
	});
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
