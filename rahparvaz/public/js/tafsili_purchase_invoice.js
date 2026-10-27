// Tafsili on the Purchase Invoice: the payable (header), the item rows and the tax rows.
(() => {
	const tafsili = rahparvaz.tafsili;
	const rows = {};
	const table_for = (frm, table) => {
		if (!rows[table]) {
			rows[table] = tafsili.table(
				frm,
				table,
				table === "items" ? (row) => row.expense_account : (row) => row.account_head,
				(row) => ({
					cost_center: row.cost_center,
					project: row.project || frm.doc.project,
				})
			);
		}
		return rows[table];
	};
	const payable = (frm) => {
		rows.payable =
			rows.payable ||
			tafsili.header(frm, "credit_to", "payable_", () => ({
				party_type: "Supplier",
				party: frm.doc.supplier,
				cost_center: frm.doc.cost_center,
				project: frm.doc.project,
			}));
		return rows.payable;
	};

	frappe.ui.form.on("Purchase Invoice", {
		setup(frm) {
			payable(frm).setup();
			["items", "taxes"].forEach((table) => table_for(frm, table).setup());
		},
		refresh(frm) {
			payable(frm).apply();
			["items", "taxes"].forEach((table) => table_for(frm, table).refresh_columns());
		},
		company(frm) {
			tafsili.forget_layers();
			payable(frm).clear();
			["items", "taxes"].forEach((table) => {
				table_for(frm, table).clear_all();
				table_for(frm, table).refresh_columns();
			});
		},
		credit_to(frm) {
			payable(frm)
				.clear()
				.then(() => payable(frm).apply({ account_changed: true }))
				.then(() => payable(frm).derive());
		},
		supplier: (frm) => payable(frm).derive(),
		cost_center: (frm) => payable(frm).derive(),
		project: (frm) => payable(frm).derive(),
	});
	// A person typed in a payable cell: it is theirs from now on.
	const typed = {};
	tafsili.layer_fields("payable_").forEach((field, index) => {
		typed[field] = (frm) => payable(frm).typed(index + 1);
	});
	frappe.ui.form.on("Purchase Invoice", typed);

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
	frappe.ui.form.on("Purchase Invoice Item", reset("items", ["expense_account"]));
	frappe.ui.form.on("Purchase Taxes and Charges", reset("taxes", ["account_head"]));
})();
