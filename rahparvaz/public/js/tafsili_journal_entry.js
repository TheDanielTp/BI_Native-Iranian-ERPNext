// Tafsili columns of the Journal Entry: the financial rows and the memorandum section.
(() => {
	const tafsili = rahparvaz.tafsili;
	const tables = [
		["accounts", "Journal Entry Account"],
		["memorandum_accounts", "Journal Entry Memorandum Account"],
	];
	const entry = {};
	const table_for = (frm, table) => {
		entry[table] = entry[table] || tafsili.table(frm, table, (row) => row.account);
		return entry[table];
	};

	frappe.ui.form.on("Journal Entry", {
		setup(frm) {
			tables.forEach(([table]) => table_for(frm, table).setup());
		},
		refresh(frm) {
			tables.forEach(([table]) => table_for(frm, table).refresh_columns());
		},
		company(frm) {
			tafsili.forget_layers();
			tables.forEach(([table]) => {
				table_for(frm, table).clear_all();
				table_for(frm, table).refresh_columns();
			});
		},
	});

	tables.forEach(([table, doctype]) => {
		frappe.ui.form.on(doctype, {
			async account(frm, cdt, cdn) {
				const row = locals[cdt][cdn];
				await table_for(frm, table).clear_row(row);
				await table_for(frm, table).apply_row(row, { account_changed: true });
				table_for(frm, table).refresh_columns();
			},
			form_render(frm, cdt, cdn) {
				table_for(frm, table).apply_row(locals[cdt][cdn]);
			},
		});
	});
})();
