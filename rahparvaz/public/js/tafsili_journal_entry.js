// Tafsili columns of the Journal Entry: the financial rows and the memorandum section.
//
// A row's Tafsili cells are completed from what the row names (party, cost center, project, bank account) as soon
// as that changes; the server completes again when the voucher is saved.
(() => {
	const tafsili = rahparvaz.tafsili;
	const tables = [
		["accounts", "Journal Entry Account"],
		["memorandum_accounts", "Journal Entry Memorandum Account"],
	];
	const row_context = (row) => ({
		party_type: row.party_type,
		party: row.party,
		cost_center: row.cost_center,
		project: row.project,
		bank_account: row.bank_account,
	});
	const entry = {};
	const table_for = (frm, table) => {
		entry[table] =
			entry[table] ||
			tafsili.table(
				frm,
				table,
				(row) => row.account,
				table === "accounts" ? row_context : () => ({})
			);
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
		const handlers = {
			async account(frm, cdt, cdn) {
				const row = locals[cdt][cdn];
				await table_for(frm, table).clear_row(row);
				await table_for(frm, table).apply_row(row, { account_changed: true });
				await table_for(frm, table).derive(row);
				table_for(frm, table).refresh_columns();
			},
			form_render(frm, cdt, cdn) {
				table_for(frm, table).apply_row(locals[cdt][cdn]);
			},
		};
		if (table === "accounts") {
			// What the row names changed: the automatic cells follow it.
			["party_type", "party", "cost_center", "project", "bank_account"].forEach((field) => {
				handlers[field] = (frm, cdt, cdn) =>
					table_for(frm, table).derive(locals[cdt][cdn]);
			});
		}
		tafsili.layer_fields().forEach((field, index) => {
			handlers[field] = (frm, cdt, cdn) =>
				table_for(frm, table).typed(locals[cdt][cdn], index + 1);
		});
		frappe.ui.form.on(doctype, handlers);
	});
})();
