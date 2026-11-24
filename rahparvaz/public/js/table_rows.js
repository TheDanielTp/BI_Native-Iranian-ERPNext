// One row style for every data table on the desk (query reports, Report View, dialogs):
// alternate rows are striped, and emphasised rows (totals, headings, parent rows) take the
// theme's total colours instead, stronger for higher levels. report_tables.css holds the colours.
//
// A row's emphasis level, 0 (strongest) to 2:
// - set by the report: any element in the row with data-row-level="0|1|2";
// - otherwise a row is emphasised when the report marks it (bold, is_total_row, is_heading,
//   statement_total ...), shows it bold, or it is a tree row whose children are shown (a
//   collapsed parent reads as an ordinary row). In a tree the level follows the depth (top
//   level 0, next 1, deeper 2); in a flat table it is 1.
//
// DataTable draws only the rows in view and reuses them while scrolling, so the stripes
// cannot be CSS :nth-child. They follow the row's place among the visible rows, which stays
// right after sorting, filtering or collapsing a tree.
(() => {
	"use strict";
	const LEVELS = ["rahparvaz-row-level-0", "rahparvaz-row-level-1", "rahparvaz-row-level-2"];
	const FLAGS = ["is_total_row", "bold", "is_heading", "is_header", "statement_total"];
	const BOLD =
		"b, strong, .bold, [style*='font-weight: bold'], [style*='font-weight:bold'], [style*='font-weight: 600'], [style*='font-weight: 700']";

	function level_of(datatable, element, rowIndex) {
		const marked = element.querySelector("[data-row-level]");
		if (marked) return Math.min(2, Number(marked.dataset.rowLevel) || 0);

		const data = datatable.datamanager?.getData?.(rowIndex);
		const meta = datatable.datamanager?.getRow?.(rowIndex)?.meta || {};
		const tree = datatable.options?.treeView && Number.isFinite(meta.indent);
		const emphasised =
			(data && typeof data === "object" && FLAGS.some((flag) => data[flag])) ||
			(tree && meta.isLeaf === false && !meta.isTreeNodeClose) ||
			!!element.querySelector(BOLD);
		if (!emphasised) return null;
		return tree ? Math.min(2, meta.indent) : 1;
	}

	function style_rows(datatable) {
		const body = datatable.bodyScrollable;
		if (!body) return;
		const ranks = new Map(
			(datatable.bodyRenderer?.visibleRowIndices || []).map((rowIndex, rank) => [
				String(rowIndex),
				rank,
			])
		);
		for (const element of body.querySelectorAll(".dt-row[data-row-index]")) {
			const rowIndex = element.dataset.rowIndex;
			const data = datatable.datamanager?.getData?.(Number(rowIndex));
			// A blank spacer row (the statements' separators) stays plain.
			const spacer = data && typeof data === "object" && data.statement_separator;
			const level = spacer ? null : level_of(datatable, element, Number(rowIndex));
			LEVELS.forEach((name, index) => element.classList.toggle(name, level === index));
			const rank = ranks.get(rowIndex);
			// The first visible row is striped, as the Iranian ledger always was.
			element.classList.toggle(
				"rahparvaz-row-alt",
				!spacer && level === null && rank !== undefined && rank % 2 === 0
			);
		}
	}

	function patch(proto) {
		if (!proto || Object.prototype.hasOwnProperty.call(proto, "rahparvazRowStyles")) return;
		const renderBody = proto.renderBody;
		if (typeof renderBody !== "function") return;
		proto.rahparvazRowStyles = true;
		proto.renderBody = function (...args) {
			const result = renderBody.apply(this, args);
			if (this.bodyScrollable && !this.rahparvazRowObserver) {
				let pending = false;
				this.rahparvazRowObserver = new MutationObserver(() => {
					if (pending) return;
					pending = true;
					setTimeout(() => {
						pending = false;
						style_rows(this);
					});
				});
				this.rahparvazRowObserver.observe(this.bodyScrollable, {
					childList: true,
					subtree: true,
				});
			}
			style_rows(this);
			return result;
		};
	}

	// The desk carries two copies of DataTable: frappe.DataTable (forms, dialogs, Report
	// View) and the global one query reports use, which report_tables.js wraps in a subclass.
	// renderBody lives on the base class of each.
	function base_of(Class) {
		let proto = Class?.prototype;
		while (proto && !Object.prototype.hasOwnProperty.call(proto, "renderBody")) {
			proto = Object.getPrototypeOf(proto);
		}
		return proto;
	}
	patch(base_of(frappe.DataTable));
	patch(base_of(window.DataTable));

	window.rahparvazTableRows = { style_rows };
})();
