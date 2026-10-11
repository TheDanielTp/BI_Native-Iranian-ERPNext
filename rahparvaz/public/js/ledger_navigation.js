// Financial statements and the standard Trial Balance share this account
// drill-down handler. Keep ERPNext's filter construction and special handling
// for receivable/payable accounts; replace only its General Ledger destination.
(() => {
	const statements = erpnext.financial_statements;
	const original = statements.open_general_ledger;

	statements.open_general_ledger = function (...args) {
		const set_route = frappe.set_route;
		frappe.set_route = function (view, report, ...route_args) {
			if (view === "query-report" && report === "General Ledger") {
				report = "Iranian Accounting Ledger";
			}
			return set_route.call(this, view, report, ...route_args);
		};
		try {
			return original.apply(this, args);
		} finally {
			frappe.set_route = set_route;
		}
	};
})();
