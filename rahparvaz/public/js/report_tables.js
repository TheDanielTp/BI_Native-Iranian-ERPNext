// Presentation-only adjustments for Frappe query-report DataTables. Data and
// exports remain untouched; widths are derived before the table first renders.
(function () {
	"use strict";

	const DIGITS = "[0-9۰-۹٠-٩]";
	// Keep dates, times and fiscal-year ranges in their original component order.
	const NUMBER = `-?${DIGITS}[0-9۰-۹٠-٩,٬.٫]*(?:[/:\-]${DIGITS}[0-9۰-۹٠-٩,٬.٫]*)*`;
	const NUMBER_RE = new RegExp(NUMBER, "g");
	const RIAL_PREFIX_RE = new RegExp(`ریال\\s+(${NUMBER})`, "g");
	const numericTypes = new Set(["Currency", "Float", "Int", "Percent"]);
	const canvas = document.createElement("canvas");
	const context = canvas.getContext("2d");

	function isReport(wrapper) {
		const element = typeof wrapper === "string" ? document.querySelector(wrapper) : wrapper;
		return Boolean(
			element &&
				(element.classList.contains("report-wrapper") ||
					element.closest(".page[data-page-route='query-report']"))
		);
	}

	function visibleText(value) {
		const string = String(value ?? "");
		if (!/[<&]/.test(string)) return string.replace(/\s+/g, " ").trim();
		const template = document.createElement("template");
		template.innerHTML = string;
		return (template.content.textContent || "").replace(/\s+/g, " ").trim();
	}

	function textForWidth(value, column) {
		if (value == null || value === "") return "";
		if (typeof value === "object" && Object.prototype.hasOwnProperty.call(value, "content")) {
			value = value.content;
		}
		if (numericTypes.has(column.fieldtype) && !Number.isNaN(Number(value))) {
			const digits = String(value).replace(/^-/, "").split(".")[0].length;
			const grouped = digits + Math.floor((digits - 1) / 3);
			const decimal = String(value).includes(".")
				? String(value).split(".")[1].length + 1
				: 0;
			// Currency symbols and Persian labels are wider than a digit.
			return `${"8".repeat(Math.max(1, grouped + decimal + (Number(value) < 0 ? 1 : 0)))}${
				column.fieldtype === "Currency"
					? " ریال"
					: column.fieldtype === "Percent"
					? "%"
					: ""
			}`;
		}
		return visibleText(value);
	}

	function fitColumns(wrapper, columns, rows, options) {
		if (!Array.isArray(columns) || !Array.isArray(rows) || !context) return columns;
		const element = typeof wrapper === "string" ? document.querySelector(wrapper) : wrapper;
		const style = getComputedStyle(element);
		context.font = style.font || getComputedStyle(document.body).font;
		const cache = new Map();
		const measure = (value) => {
			if (!cache.has(value)) cache.set(value, context.measureText(value).width);
			return cache.get(value);
		};
		const widths = columns.map((column) =>
			Math.max(
				Number(column.width) || 0,
				// Header controls (sort, menu and resize handle) consume real width.
				Math.ceil(measure(visibleText(column.name || column.label || "")) + 100),
				60
			)
		);
		for (const row of rows) {
			for (let index = 0; index < columns.length; index++) {
				const column = columns[index];
				const value = Array.isArray(row)
					? row[index]
					: row?.[column.id || column.fieldname];
				const text = textForWidth(value, column);
				if (!text) continue;
				const treeIndent =
					options.treeView && index === 0 ? 20 * (Number(row?.indent) || 0) + 24 : 0;
				// Frappe adds cell padding, tree toggles and bold/link wrappers after
				// the canvas measurement. Leave room for all of them, including minus.
				widths[index] = Math.max(
					widths[index],
					Math.ceil(measure(text) + 76 + treeIndent)
				);
			}
		}
		columns.forEach((column, index) => {
			column.width = widths[index];
		});
		return columns;
	}

	function latinContent(html) {
		const template = document.createElement("template");
		template.innerHTML = String(html ?? "");
		const walker = document.createTreeWalker(template.content, NodeFilter.SHOW_TEXT);
		while (walker.nextNode()) {
			walker.currentNode.nodeValue =
				window.rahparvazDigits?.toPersian(walker.currentNode.nodeValue) ||
				walker.currentNode.nodeValue;
		}
		return `<div class="rahparvaz-report-identifier" dir="ltr">${template.innerHTML}</div>`;
	}

	function isLatinContent(html, column) {
		if (numericTypes.has(column?.fieldtype)) return false;
		const text = visibleText(html).replace(/[۰-۹٠-٩]/g, "");
		return /[A-Za-z]/.test(text) && !/[\u0600-\u06FF]/.test(text);
	}

	function rtlContent(html, column) {
		if (isLatinContent(html, column)) return latinContent(html);
		const template = document.createElement("template");
		template.innerHTML = String(html ?? "");
		const walker = document.createTreeWalker(template.content, NodeFilter.SHOW_TEXT);
		const textNodes = [];
		while (walker.nextNode()) textNodes.push(walker.currentNode);
		for (const node of textNodes) {
			const text = node.nodeValue.replace(RIAL_PREFIX_RE, "$1 ریال");
			NUMBER_RE.lastIndex = 0;
			if (!NUMBER_RE.test(text)) {
				if (text !== node.nodeValue) node.nodeValue = text;
				continue;
			}
			NUMBER_RE.lastIndex = 0;
			const fragment = document.createDocumentFragment();
			let start = 0;
			for (const match of text.matchAll(NUMBER_RE)) {
				if (match.index > start)
					fragment.append(document.createTextNode(text.slice(start, match.index)));
				const number = document.createElement("bdi");
				number.dir = "ltr";
				number.className = "rahparvaz-report-number";
				if (match[0].startsWith("-")) {
					number.classList.add("rahparvaz-negative-number");
					const sign = document.createElement("span");
					sign.textContent = "-";
					const digits = document.createElement("span");
					digits.textContent =
						window.rahparvazDigits?.toPersian(match[0].slice(1)) || match[0].slice(1);
					number.append(sign, digits);
				} else {
					number.textContent = window.rahparvazDigits?.toPersian(match[0]) || match[0];
				}
				fragment.append(number);
				start = match.index + match[0].length;
			}
			if (start < text.length) fragment.append(document.createTextNode(text.slice(start)));
			node.replaceWith(fragment);
		}
		return `<div class="rahparvaz-report-value" dir="rtl">${template.innerHTML}</div>`;
	}

	function prepareColumns(wrapper, columns, rows, options) {
		if (!isReport(wrapper)) return columns;
		for (const column of columns) {
			if (column.__rahparvazRtl) continue;
			const original = column.format;
			column.format = function (...args) {
				return rtlContent(original ? original.apply(this, args) : args[0], column);
			};
			column.__rahparvazRtl = true;
		}
		return fitColumns(wrapper, columns, rows, options);
	}

	function wrapDataTable(Base) {
		if (typeof Base !== "function" || Base.__rahparvazReportTable) return Base;
		class ReportDataTable extends Base {
			refresh(data, columns) {
				const actualRows = data || this.options.data || [];
				const actualColumns = columns || this.options.columns || [];
				prepareColumns(this.wrapper, actualColumns, actualRows, this.options);
				return super.refresh(data, columns);
			}
		}
		ReportDataTable.__rahparvazReportTable = true;
		return ReportDataTable;
	}

	let current = wrapDataTable(window.DataTable);
	const descriptor = Object.getOwnPropertyDescriptor(window, "DataTable");
	if (!descriptor || descriptor.configurable) {
		Object.defineProperty(window, "DataTable", {
			configurable: true,
			enumerable: true,
			get() {
				return current;
			},
			set(value) {
				current = wrapDataTable(value);
			},
		});
	}
	window.rahparvazReportTables = { fitColumns, rtlContent, prepareColumns };
})();
