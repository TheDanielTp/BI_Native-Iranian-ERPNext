// Shared page behaviour of the Iranian performance statements (صورت سود و زیان،
// صورت سود و زیان جامع): filters, Iranian amount formatting and drill-down to the ledger.
(() => {
	const DIGITS = "۰۱۲۳۴۵۶۷۸۹";

	function persian(text) {
		return String(text).replace(/[0-9]/g, (digit) => DIGITS[Number(digit)]);
	}

	// Iranian statements show a negative amount in parentheses and zero as a dash.
	function amount(value, precision = 0) {
		const number = Number(value);
		if (!Number.isFinite(number) || Math.abs(number) < 0.5 / Math.pow(10, precision))
			return "-";
		const formatted = Math.abs(number).toLocaleString("en-US", {
			minimumFractionDigits: precision,
			maximumFractionDigits: precision,
		});
		const text = persian(formatted.replace(/,/g, "٬").replace(".", "٫"));
		return number < 0 ? `(${text})` : text;
	}

	// Frappe does not refresh a report after a filter that has its own on_change, so these
	// handlers refresh it themselves: through a filter they set, or directly.
	// While the report loads (_no_refresh), Frappe runs it once after onload; the year has to
	// be in place by then, since it is required and Frappe throws "Filter missing" without it.
	// So the promise settles once the year is set, and the load waits for it.
	function set_default_year(report) {
		const company = report.get_filter_value("company");
		if (!company) return Promise.resolve();
		return frappe
			.xcall("rahparvaz.financial_reporting.statements.default_fiscal_year", { company })
			.then((year) => {
				// set_filter_value would end the load's no-refresh spell and run the report twice.
				const loading = report._no_refresh;
				if (year && year !== report.get_filter_value("fiscal_year")) {
					return loading
						? report.get_filter("fiscal_year").set_value(year)
						: report.set_filter_value("fiscal_year", year);
				}
				if (!loading) report.refresh();
			})
			.catch(() => {});
	}

	// A company chosen while the report loads comes from a link, whose year is applied after it;
	// the company's default year would arrive later still and replace the link's. The load fills
	// a missing year itself (onload) and runs the report, so only a later change sets the year.
	function company_changed(report) {
		if (report._no_refresh) return Promise.resolve();
		return set_default_year(report);
	}

	// A period statement starts from the selected fiscal year's dates.
	function set_default_period(report) {
		const fiscal_year = report.get_filter_value("fiscal_year");
		if (
			report.get_filter_value("view") !== "Period" ||
			report.get_filter_value("from_date") ||
			!fiscal_year
		) {
			report.refresh();
			return;
		}
		frappe.db
			.get_value("Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"])
			.then(({ message }) => {
				if (!message) return report.refresh();
				report.set_filter_value({
					from_date: message.year_start_date,
					to_date: message.year_end_date,
				});
			});
	}

	function filters({ account_details = true, nature_disclosure = false, books = false } = {}) {
		const list = [
			{
				fieldname: "company",
				label: __("Company"),
				fieldtype: "Link",
				options: "Company",
				default: frappe.defaults.get_user_default("Company"),
				reqd: 1,
				on_change: (report) => company_changed(report),
			},
			{
				fieldname: "fiscal_year",
				label: __("Fiscal Year"),
				fieldtype: "Link",
				options: "Fiscal Year",
				reqd: 1,
			},
			{
				fieldname: "view",
				label: "نمایش",
				fieldtype: "Select",
				options: [
					{ value: "Statutory", label: "صورت مالی" },
					{ value: "Interim", label: "میان‌دوره‌ای" },
					{ value: "Management", label: "مدیریتی" },
					{ value: "Period", label: "دوره دلخواه" },
				],
				default: "Statutory",
				reqd: 1,
				on_change: (report) => set_default_period(report),
			},
			{
				fieldname: "from_date",
				label: __("From Date"),
				fieldtype: "Date",
				depends_on: "eval:doc.view == 'Period'",
			},
			{
				fieldname: "to_date",
				label: __("To Date"),
				fieldtype: "Date",
				depends_on: "eval:doc.view == 'Period'",
			},
			{
				fieldname: "interim_quarter",
				label: "دوره میان‌دوره‌ای",
				fieldtype: "Select",
				options: [
					{ value: "", label: "آخرین سه‌ماهه پایان‌یافته" },
					{ value: "1", label: "سه‌ماهه اول" },
					{ value: "2", label: "شش‌ماهه" },
					{ value: "3", label: "نه‌ماهه" },
					{ value: "4", label: "سال کامل" },
				],
				depends_on: "eval:doc.view == 'Interim'",
			},
			{
				fieldname: "management_periodicity",
				label: "ستون‌ها",
				fieldtype: "Select",
				options: [
					{ value: "Monthly", label: "ماهانه" },
					{ value: "Quarterly", label: "سه‌ماهه" },
				],
				default: "Monthly",
				depends_on: "eval:doc.view == 'Management'",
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
		];
		if (books) {
			// The standard statement's lines, or the chart of accounts as in the books.
			list.splice(
				list.findIndex((filter) => filter.fieldname === "view"),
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
				}
			);
		}
		if (account_details) {
			list.push({
				fieldname: "account_detail_level",
				label: "ریز حساب‌ها",
				fieldtype: "Select",
				options: [
					{ value: "", label: "بدون ریز حساب" },
					{ value: "Kol", label: "حساب کل" },
					{ value: "Moein", label: "حساب کل و معین" },
				],
			});
		}
		if (nature_disclosure) {
			list.push({
				fieldname: "show_nature_disclosure",
				label: "افشای ماهیت هزینه‌ها",
				fieldtype: "Check",
				default: 0,
				depends_on: "eval:doc.view != 'Management' && doc.basis != 'Books'",
			});
		}
		list.push(
			// Flow statements leave out the opening, closing and account-closing documents.
			{
				fieldname: "include_opening_documents",
				label: "شامل اسناد افتتاحیه",
				fieldtype: "Check",
				default: 0,
			},
			{
				fieldname: "include_account_closing_documents",
				label: "شامل اسناد بستن حساب‌ها",
				fieldtype: "Check",
				default: 0,
			},
			{
				fieldname: "include_closing_documents",
				label: "شامل اسناد اختتامیه",
				fieldtype: "Check",
				default: 0,
			},
			{
				fieldname: "finance_book",
				label: __("Finance Book"),
				fieldtype: "Link",
				options: "Finance Book",
			},
			{
				fieldname: "include_default_book_entries",
				label: __("Include Default FB Entries"),
				fieldtype: "Check",
				default: 1,
			},
			{
				fieldname: "cost_center",
				label: __("Cost Center"),
				fieldtype: "MultiSelectList",
				get_data: (txt) =>
					frappe.db.get_link_options("Cost Center", txt, {
						company: frappe.query_report.get_filter_value("company"),
					}),
			},
			{
				fieldname: "project",
				label: __("Project"),
				fieldtype: "MultiSelectList",
				get_data: (txt) =>
					frappe.db.get_link_options("Project", txt, {
						company: frappe.query_report.get_filter_value("company"),
					}),
			}
		);
		return list;
	}

	function formatter(value, row, column, data, default_formatter) {
		if (!data) return default_formatter(value, row, column, data);
		if (column.fieldname.startsWith("period_")) {
			if (data.is_heading) return "";
			let text = amount(value);
			if (data.accounts?.length && column.from_date) {
				text = `<a class="rahparvaz-statement-drill" data-row="${row?.[0]?.rowIndex ?? ""}"
					data-from="${column.from_date}" data-to="${column.to_date}">${text}</a>`;
			}
			return data.bold ? `<b>${text}</b>` : text;
		}
		if (column.fieldname === "percent" || column.fieldname === "change") {
			if (value === null || value === undefined || value === "") return "";
			const percent = `${amount(value)}٪`;
			return data.bold ? `<b>${percent}</b>` : percent;
		}
		if (column.fieldname === "note") {
			return value ? persian(frappe.utils.escape_html(value)) : "";
		}
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "label") {
			if (data.is_kol) return `<span class="text-muted"><b>${persian(value)}</b></span>`;
			if (data.is_account) return `<span class="text-muted">${persian(value)}</span>`;
			if (data.bold || data.is_heading) return `<b>${value}</b>`;
		}
		return value;
	}

	function after_datatable_render(datatable) {
		$(datatable.wrapper)
			.off("click.rahparvaz_statement")
			.on("click.rahparvaz_statement", ".rahparvaz-statement-drill", function (event) {
				event.preventDefault();
				const report = frappe.query_report;
				const row = report.data[Number(this.dataset.row)];
				if (!row?.accounts?.length) return;
				const value = (fieldname) => report.get_filter_value(fieldname);
				frappe.route_options = {
					company: value("company"),
					// The ledger book that shows exactly the amount clicked: a group's subtree in the
					// Kol book, one account in the Moein book, several accounts' lines in the Journal.
					ledger_type: row.group_account
						? "Kol"
						: row.accounts.length === 1
						? "Moein"
						: "Journal",
					account: row.group_account ? [row.group_account] : row.accounts,
					from_date: this.dataset.from,
					to_date: this.dataset.to,
					// The ledger shows what the statement counted: the same documents and dimensions.
					exclude_opening_documents: value("include_opening_documents") ? 0 : 1,
					exclude_closing_documents: value("include_closing_documents") ? 0 : 1,
					exclude_account_closing_documents: value("include_account_closing_documents")
						? 0
						: 1,
				};
				for (const fieldname of [
					"cost_center",
					"project",
					"finance_book",
					...dimension_fieldnames,
				]) {
					const selected = value(fieldname);
					if (selected && (!Array.isArray(selected) || selected.length))
						frappe.route_options[fieldname] = selected;
				}
				if (value("finance_book"))
					frappe.route_options.include_default_book_entries = value(
						"include_default_book_entries"
					)
						? 1
						: 0;
				frappe.set_route("query-report", "Iranian Accounting Ledger");
			});
	}

	// Accounting dimensions, added as filters of every statement once they are known.
	const dimension_fieldnames = [];

	function add_dimensions(report_name) {
		frappe.call({
			method: "erpnext.accounts.doctype.accounting_dimension.accounting_dimension.get_dimensions",
			callback: ({ message }) => {
				const list = frappe.query_reports[report_name].filters;
				let position =
					list.findIndex((filter) => filter.fieldname === "project") + 1 || list.length;
				for (const dimension of message?.[0] || []) {
					if (!dimension_fieldnames.includes(dimension.fieldname))
						dimension_fieldnames.push(dimension.fieldname);
					if (list.some((filter) => filter.fieldname === dimension.fieldname)) continue;
					list.splice(position++, 0, {
						fieldname: dimension.fieldname,
						label: __(dimension.label),
						fieldtype: "MultiSelectList",
						get_data: (txt) =>
							frappe.db.get_link_options(dimension.document_type, txt),
					});
				}
			},
		});
	}

	// An axis shows zero as a number; a statement shows it as a dash.
	const axis_amount = (value) => (Number(value) === 0 ? persian(0) : amount(value));

	// Frappe's report page sets its own chart axis (numbers shortened with K, M); the statements
	// show the axis and the tooltips as their amounts, in Persian digits with parentheses.
	function use_statement_chart_format(report) {
		if (report.__rahparvaz_chart_format) return;
		report.__rahparvaz_chart_format = true;
		const get_chart_options = report.get_chart_options;
		report.get_chart_options = function (data) {
			const options = get_chart_options.call(this, data);
			if (options && this.report_settings?.rahparvaz_statement) {
				// frappe-charts calls the formatter only when shortening is on; it formats in full.
				options.axisOptions = {
					...options.axisOptions,
					shortenYAxisNumbers: 1,
					numberFormatter: axis_amount,
					seriesLabelSpaceRatio: 1,
				};
				options.tooltipOptions = { formatTooltipY: (value) => amount(value) };
			}
			return options;
		};
	}

	function settings(options = {}) {
		return {
			rahparvaz_statement: true,
			filters: filters(options),
			onload(report) {
				use_statement_chart_format(report);
				globalThis.rahparvaz?.statement_switcher?.add(report);
				if (!report.get_filter_value("fiscal_year")) return set_default_year(report);
			},
			formatter,
			after_datatable_render,
		};
	}

	frappe.provide("rahparvaz.performance_statements");
	Object.assign(rahparvaz.performance_statements, {
		persian,
		amount,
		filters,
		formatter,
		settings,
		set_default_year,
		company_changed,
		add_dimensions,
	});
})();
