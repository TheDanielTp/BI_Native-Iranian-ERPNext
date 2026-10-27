// Tafsili on the Sales Invoice: the receivable (header), the item rows and the tax rows.
(() => {
	const tafsili = rahparvaz.tafsili;
	const rows = {};
	const item_account = (frm) => (row) =>
		row.enable_deferred_revenue && !frm.doc.is_return
			? row.deferred_revenue_account
			: row.income_account;
	const table_for = (frm, table) => {
		if (!rows[table]) {
			rows[table] = tafsili.table(
				frm,
				table,
				table === "items" ? item_account(frm) : (row) => row.account_head,
				(row) => ({
					cost_center: row.cost_center,
					project: row.project || frm.doc.project,
				})
			);
		}
		return rows[table];
	};
	const receivable = (frm) => {
		rows.receivable =
			rows.receivable ||
			tafsili.header(frm, "debit_to", "receivable_", () => ({
				party_type: "Customer",
				party: frm.doc.customer,
				cost_center: frm.doc.cost_center,
				project: frm.doc.project,
			}));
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
				.then(() => receivable(frm).apply({ account_changed: true }))
				.then(() => receivable(frm).derive());
		},
		customer: (frm) => receivable(frm).derive(),
		cost_center: (frm) => receivable(frm).derive(),
		project: (frm) => receivable(frm).derive(),
	});
	// A person typed in a receivable cell: it is theirs from now on.
	const typed = {};
	tafsili.layer_fields("receivable_").forEach((field, index) => {
		typed[field] = (frm) => receivable(frm).typed(index + 1);
	});
	frappe.ui.form.on("Sales Invoice", typed);

	const reset = (table, accounts) => {
		const handlers = {};
		accounts.forEach((field) => {
			handlers[field] = async (frm, cdt, cdn) => {
				const row = locals[cdt][cdn];
				await table_for(frm, table).clear_row(row);
				await table_for(frm, table).apply_row(row, { account_changed: true });
				await table_for(frm, table).derive(row);
				table_for(frm, table).refresh_columns();
			};
		});
		["cost_center", "project"].forEach((field) => {
			handlers[field] = (frm, cdt, cdn) => table_for(frm, table).derive(locals[cdt][cdn]);
		});
		tafsili.layer_fields().forEach((field, index) => {
			handlers[field] = (frm, cdt, cdn) =>
				table_for(frm, table).typed(locals[cdt][cdn], index + 1);
		});
		return handlers;
	};
	frappe.ui.form.on(
		"Sales Invoice Item",
		reset("items", ["income_account", "deferred_revenue_account"])
	);
	frappe.ui.form.on("Sales Taxes and Charges", reset("taxes", ["account_head"]));
})();
