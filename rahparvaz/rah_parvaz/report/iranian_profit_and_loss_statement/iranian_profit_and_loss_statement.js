// Filters, formatting and drill-down are shared with the other Iranian performance
// statements (public/js/performance_statements.js).
frappe.query_reports["Iranian Profit and Loss Statement"] =
	rahparvaz.performance_statements.settings({ nature_disclosure: true, books: true });
rahparvaz.performance_statements.add_dimensions("Iranian Profit and Loss Statement");
