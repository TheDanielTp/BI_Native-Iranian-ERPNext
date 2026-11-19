// Frappe shows a few labels without passing them through translation, so they stay
// English in a Persian desk. Each is fixed where Frappe builds it, leaving the rest of the
// original method untouched.
(() => {
	"use strict";

	function wrap(proto, name, after) {
		const original = proto?.[name];
		if (typeof original !== "function" || original.rahparvazLabels) return;
		proto[name] = function (...args) {
			return after.call(this, original.apply(this, args), ...args);
		};
		proto[name].rahparvazLabels = true;
	}

	// List header: the first column's "Click to sort by {0}" carries the raw field label.
	wrap(frappe.views.ListView?.prototype, "get_header_html", function (html) {
		const label = this.columns?.[0]?.df?.label;
		if (!label || typeof html !== "string") return html;
		const raw = frappe.utils.escape_html(__("Click to sort by {0}", [label]));
		const translated = frappe.utils.escape_html(__("Click to sort by {0}", [__(label)]));
		return raw === translated
			? html
			: html.split(`title="${raw}"`).join(`title="${translated}"`);
	});

	// List cells: a Select value shows translated in its badge but raw in the cell's
	// tooltip ("نوع مشتری: Company").
	wrap(frappe.views.ListView?.prototype, "get_column_html", function (html, col, doc) {
		const df = col?.df;
		if (typeof html !== "string" || df?.fieldtype !== "Select") return html;
		const raw = doc?.[df.fieldname];
		if (raw == null || raw === "" || __(String(raw)) === String(raw)) return html;
		return html
			.split(`: ${frappe.utils.escape_html(String(raw))}"`)
			.join(`: ${frappe.utils.escape_html(__(String(raw)))}"`);
	});

	// Filter button tooltip: built as "N Filter(s) Applied" without translation.
	wrap(frappe.ui.FilterGroup?.prototype, "update_filter_button", function (result) {
		const count = this.filters?.length || 0;
		this.filter_button?.attr("title", count ? __("Filters {0}", [count]) : __("Filter"));
		return result;
	});

	// Single doctypes (Accounts Settings, System Settings) are named after the doctype, so
	// their name is a label: the page title translates it, the form sidebar did not. The
	// sidebar then shows the name again on its own line, because it differs from the title
	// now; for a single doctype that line is only the English label, so it goes.
	wrap(frappe.ui.form.Form?.prototype, "get_title", function (title) {
		return this.meta?.issingle && typeof title === "string" ? __(title) : title;
	});
	wrap(frappe.ui.form.Sidebar?.prototype, "make", function (result) {
		if (this.frm?.meta?.issingle) $(this.sidebar).find(".form-name-container").remove();
		return result;
	});

	// Dashboard widgets translate their title but put the raw title in its tooltip.
	const widget = frappe.widget?.widget_factory?.chart;
	wrap(widget && Object.getPrototypeOf(widget.prototype), "set_title", function (result) {
		const title = this.title || this.label;
		if (title) this.title_field?.find?.("[title]").addBack("[title]").attr("title", __(title));
		return result;
	});

	// The desktop page's search button has a hardcoded English tooltip.
	const translate_search = () =>
		$("#search-widget-button[title='Search']").attr("title", __("Search"));
	frappe.router?.on?.("change", () => setTimeout(translate_search, 300));
	setTimeout(translate_search, 1000);

	// Report tables: frappe-datatable writes its filter-row tooltips in English.
	wrap(frappe.views.QueryReport?.prototype, "render_datatable", function (result) {
		const translate = () => {
			const wrapper = this.datatable?.wrapper;
			if (!wrapper) return;
			for (const input of wrapper.querySelectorAll('[title^="Filter based on "]')) {
				const label = input.getAttribute("title").slice("Filter based on ".length);
				input.setAttribute("title", __("Filter based on {0}", [label]));
			}
		};
		translate();
		// The filter row is drawn again when it is shown or the columns change.
		if (this.datatable?.wrapper && !this.datatable.rahparvazFilterTitles) {
			this.datatable.rahparvazFilterTitles = true;
			new MutationObserver(translate).observe(this.datatable.wrapper, {
				childList: true,
				subtree: true,
			});
		}
		return result;
	});
})();
