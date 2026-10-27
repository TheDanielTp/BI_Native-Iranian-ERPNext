// Filters, formatting and drill-down are shared with the other Iranian performance
// statements (public/js/performance_statements.js).
frappe.query_reports["Iranian Statement of Comprehensive Income"] =
	rahparvaz.performance_statements.settings();
rahparvaz.performance_statements.add_dimensions("Iranian Statement of Comprehensive Income");
