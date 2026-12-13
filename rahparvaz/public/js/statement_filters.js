// ERPNext's financial statements share one settings object, erpnext.financial_statements.
// Most statement scripts copy it shallowly and push their own filters into the filter
// list they share with it; Cash Flow extends the shared object itself. Only a statement's
// onload starts a fresh list, so a script that runs without its report opening (the
// Accounting workspace's Profit and Loss chart loads it) leaves its filters and settings
// behind, and the next statement opened shows filters twice.
// Every statement now gets its own settings when its script registers them.
(() => {
	const statements = window.erpnext?.financial_statements;
	if (!statements || !frappe.query_reports || statements.rahparvaz_own_settings) return;
	Object.defineProperty(statements, "rahparvaz_own_settings", { value: true });

	// The shared settings as ERPNext and this app leave them at start-up. The filter list
	// is ERPNext's to renew (onload), and baseData is the open report's working data.
	const shared = { ...statements };
	const RUNTIME = ["filters", "baseData"];
	const own_filters = (filters) => filters.map((filter) => ({ ...filter }));

	function restore_shared() {
		for (const key of Object.keys(statements))
			if (!(key in shared) && !RUNTIME.includes(key)) delete statements[key];
		for (const [key, value] of Object.entries(shared))
			if (!RUNTIME.includes(key)) statements[key] = value;
	}

	function own_settings(settings) {
		if (settings === statements) {
			const copy = { ...statements, filters: own_filters(statements.filters) };
			restore_shared();
			return copy;
		}
		if (settings && Array.isArray(settings.filters) && settings.filters === statements.filters)
			settings.filters = own_filters(settings.filters);
		return settings;
	}

	frappe.query_reports = new Proxy(frappe.query_reports, {
		set(target, name, settings) {
			target[name] = own_settings(settings);
			return true;
		},
	});
})();
