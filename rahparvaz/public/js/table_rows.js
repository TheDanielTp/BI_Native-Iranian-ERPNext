// One row style for every data table on the desk (query reports, Report View, dialogs, the
// Data Import preview):
// alternate rows are striped, and emphasised rows (totals, headings, parent rows) take the
// theme's total colours instead, stronger for higher levels. report_tables.css holds the colours.
//
// A row's emphasis level, 0 (strongest) to 2:
// - set by the report: any element in the row with data-row-level="0|1|2";
// - 0 for a total row of the whole table (is_total_row, statement_total);
// - by depth for a parent row of a tree: top level 0, next 1, deeper 2. A collapsed parent
//   reads as an ordinary row unless the report shows it bold;
// - 1 for any other row the report marks (bold, is_heading, is_header) or shows bold, such as
//   the subtotals of a statement.
//
// DataTable draws only the rows in view and reuses them while scrolling, so the stripes
// cannot be CSS :nth-child. They follow the row's place among the visible rows, which stays
// right after sorting, filtering or collapsing a tree.
//
// While scrolling, DataTable's list (HyperList) throws its rows away and draws new ones in an
// animation frame. The new rows are styled in that same frame, from the list's afterRender, so
// that they are never painted plain; styling them a moment later made the colours blink.
(() => {
	"use strict";
	const LEVELS = ["rahparvaz-row-level-0", "rahparvaz-row-level-1", "rahparvaz-row-level-2"];
	const TOTALS = ["is_total_row", "statement_total"];
	const HEADINGS = ["bold", "is_heading", "is_header"];
	const BOLD =
		"b, strong, .bold, [style*='font-weight: bold'], [style*='font-weight:bold'], [style*='font-weight: 600'], [style*='font-weight: 700']";

	function level_of(datatable, element, rowIndex) {
		const marked = element.querySelector("[data-row-level]");
		if (marked) return Math.min(2, Number(marked.dataset.rowLevel) || 0);

		const row = datatable.datamanager?.getData?.(rowIndex);
		const data = row && typeof row === "object" ? row : {};
		if (TOTALS.some((flag) => data[flag])) return 0;

		const meta = datatable.datamanager?.getRow?.(rowIndex)?.meta || {};
		const tree = datatable.options?.treeView && Number.isFinite(meta.indent);
		const parent = tree && meta.isLeaf === false;
		const marked_bold = HEADINGS.some((flag) => data[flag]) || !!element.querySelector(BOLD);
		if (parent && (marked_bold || !meta.isTreeNodeClose)) return Math.min(2, meta.indent);
		return marked_bold ? 1 : null;
	}

	// The rows' places, rebuilt only when the table shows another set of rows, not on every
	// scroll: a ledger can have thousands of rows.
	function ranks_of(datatable) {
		const indices = datatable.bodyRenderer?.visibleRowIndices || [];
		if (datatable.rahparvazRanks?.indices !== indices) {
			datatable.rahparvazRanks = {
				indices,
				ranks: new Map(indices.map((rowIndex, rank) => [String(rowIndex), rank])),
			};
		}
		return datatable.rahparvazRanks.ranks;
	}

	function style_rows(datatable) {
		const body = datatable.bodyScrollable;
		if (!body) return;
		const ranks = ranks_of(datatable);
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

	// Style the rows, and drop the observer's record of the drawing just styled.
	function style_now(datatable) {
		style_rows(datatable);
		datatable.rahparvazRowObserver?.takeRecords();
	}

	// HyperList calls afterRender, which is the body renderer's restoreState, right after it
	// draws rows, in the same frame.
	function patch_renderer(renderer) {
		let proto = renderer && Object.getPrototypeOf(renderer);
		while (proto && !Object.prototype.hasOwnProperty.call(proto, "restoreState")) {
			proto = Object.getPrototypeOf(proto);
		}
		if (!proto || Object.prototype.hasOwnProperty.call(proto, "rahparvazRowStyles")) return;
		const restoreState = proto.restoreState;
		proto.rahparvazRowStyles = true;
		proto.restoreState = function (...args) {
			const result = restoreState.apply(this, args);
			if (this.instance?.rahparvazRowObserver) style_now(this.instance);
			return result;
		};
	}

	// Style the rows now and whenever the table draws others: from afterRender while scrolling,
	// and from an observer for any other redraw (a refreshed row, a new body). The observer runs
	// before the browser paints, so it is not delayed either.
	function watch(datatable) {
		patch_renderer(datatable.bodyRenderer);
		if (datatable.bodyScrollable && !datatable.rahparvazRowObserver) {
			datatable.rahparvazRowObserver = new MutationObserver(() => style_rows(datatable));
			datatable.rahparvazRowObserver.observe(datatable.bodyScrollable, {
				childList: true,
				subtree: true,
			});
		}
		style_now(datatable);
	}

	function patch(proto) {
		if (!proto || Object.prototype.hasOwnProperty.call(proto, "rahparvazRowStyles")) return;
		const renderBody = proto.renderBody;
		if (typeof renderBody !== "function") return;
		proto.rahparvazRowStyles = true;
		proto.renderBody = function (...args) {
			const result = renderBody.apply(this, args);
			watch(this);
			return result;
		};
	}

	// The desk carries two copies of DataTable from the start: frappe.DataTable (forms and
	// dialogs) and the global one of query reports and Report View, which report_tables.js
	// wraps in a subclass. renderBody lives on the base class of each.
	function base_of(Class) {
		let proto = Class?.prototype;
		while (proto && !Object.prototype.hasOwnProperty.call(proto, "renderBody")) {
			proto = Object.getPrototypeOf(proto);
		}
		return proto;
	}
	patch(base_of(frappe.DataTable));
	patch(base_of(window.DataTable));

	// The Data Import preview loads later with a private third copy, so its tables are
	// watched one by one as the preview builds them.
	function with_watched_tables(Preview) {
		const build = Preview?.prototype?._build_datatable;
		if (typeof build !== "function" || build.rahparvazRowStyles) return Preview;
		Preview.prototype._build_datatable = function (...args) {
			const result = build.apply(this, args);
			if (this.datatable) watch(this.datatable);
			return result;
		};
		Preview.prototype._build_datatable.rahparvazRowStyles = true;
		return Preview;
	}
	frappe.provide("frappe.data_import");
	let preview = with_watched_tables(frappe.data_import.ImportPreview);
	Object.defineProperty(frappe.data_import, "ImportPreview", {
		configurable: true,
		enumerable: true,
		get: () => preview,
		set(value) {
			preview = with_watched_tables(value);
		},
	});

	window.rahparvazTableRows = { style_rows };
})();
