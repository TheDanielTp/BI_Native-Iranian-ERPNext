// Tafsili on the Sales Invoice: the receivable (header), the item rows and the tax rows.
(() => {
	const tafsili = rahparvaz.tafsili;
	const rows = {};
	const item_account = (frm) => (row) =>
		row.enable_deferred_revenue && !frm.doc.is_return ? row.deferred_revenue_account : row.income_account;
	const table_for = (frm, table) => {
		if (!rows[table]) {
			rows[table] = tafsili.table(frm, table, table === "items" ? item_account(frm) : (row) => row.account_head);
		}
		return rows[table];
	};
	const receivable = (frm) => {
		rows.receivable = rows.receivable || tafsili.header(frm, "debit_to", "receivable_");
		return rows.receivable;
	};

	frappe.ui.form.on("Sales Invoice", {
		setup(frm) {
			receivable(frm).setup();
			["items", "taxes"].forEach((table) => table_for(frm, table).setup());
		},
		refresh(frm) {
			receivable(frm).apply();
			["items", "taxes"].forEach((table) => table_for(frm, table).refresh_columns());
		},
		company(frm) {
			tafsili.forget_layers();
			receivable(frm).clear();
			["items", "taxes"].forEach((table) => {
				table_for(frm, table).clear_all();
				table_for(frm, table).refresh_columns();
			});
		},
		debit_to(frm) {
			receivable(frm)
				.clear()
				.then(() => receivable(frm).apply({ account_changed: true }));
		},
	});

	const reset = (table, accounts) => {
		const handlers = {};
		accounts.forEach((field) => {
			handlers[field] = async (frm, cdt, cdn) => {
				const row = locals[cdt][cdn];
				await table_for(frm, table).clear_row(row);
				await table_for(frm, table).apply_row(row, { account_changed: true });
				table_for(frm, table).refresh_columns();
			};
		});
		return handlers;
	};
	frappe.ui.form.on("Sales Invoice Item", reset("items", ["income_account", "deferred_revenue_account"]));
	frappe.ui.form.on("Sales Taxes and Charges", reset("taxes", ["account_head"]));
})();
