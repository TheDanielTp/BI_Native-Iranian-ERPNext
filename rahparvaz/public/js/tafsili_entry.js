// Tafsili on voucher rows (shared by the Journal Entry and the Sales Invoice).
//
// A layer is a column: tafsili_1 ... tafsili_N on every posting row. Which layers an account has,
// and which Tafsili accounts a layer accepts, come from the account (one call per account, kept
// here). A layer the account lacks is read-only, a mandatory one is marked, a layer with exactly
// one possible value fills itself, and the search offers only what the account layer accepts.
frappe.provide("rahparvaz.tafsili");

(() => {
	const tafsili = rahparvaz.tafsili;
	const MAX_LAYERS = 8;
	const cache = {};

	tafsili.layer_fields = (prefix = "") =>
		Array.from({ length: MAX_LAYERS }, (_unused, index) => `${prefix}tafsili_${index + 1}`);

	// {account: Promise<{layers: [{layer, mandatory, single_leaf, targets}]}>}
	tafsili.get_layers = (account) => {
		if (!account) return Promise.resolve({ layers: [] });
		if (!cache[account]) {
			cache[account] = frappe
				.xcall("rahparvaz.tafsili.api.get_account_layers", { account })
				.catch(() => ({ layers: [] }));
		}
		return cache[account];
	};
	tafsili.forget_layers = (account) => {
		if (account) delete cache[account];
		else Object.keys(cache).forEach((key) => delete cache[key]);
	};

	const present = (docfields, fieldnames) => fieldnames.filter((name) => docfields.some((df) => df.fieldname === name));

	// A table of postings: `account_of(row)` is the ledger account the row posts to.
	tafsili.table = (frm, table, account_of) => {
		const grid = () => frm.fields_dict[table] && frm.fields_dict[table].grid;
		const columns = () => (grid() ? present(grid().docfields, tafsili.layer_fields()) : []);

		const api = {
			setup() {
				tafsili.layer_fields().forEach((fieldname, index) => {
					frm.set_query(fieldname, table, (_doc, cdt, cdn) => ({
						query: "rahparvaz.tafsili.api.search_allowed_leaves",
						filters: { account: account_of(locals[cdt][cdn]) || "", layer: index + 1 },
					}));
				});
			},

			async apply_row(row, { account_changed = false } = {}) {
				const info = await tafsili.get_layers(account_of(row));
				const by_layer = {};
				(info.layers || []).forEach((layer) => (by_layer[layer.layer] = layer));
				const grid_row = grid() && grid().get_row(row.name);
				for (const [index, fieldname] of columns().entries()) {
					const layer = by_layer[index + 1];
					if (!layer && row[fieldname]) {
						await frappe.model.set_value(row.doctype, row.name, fieldname, null);
					} else if (layer && layer.single_leaf && !row[fieldname] && account_changed) {
						await frappe.model.set_value(row.doctype, row.name, fieldname, layer.single_leaf);
					}
					if (grid_row) {
						grid_row.toggle_editable(fieldname, Boolean(layer) && !frm.doc.docstatus);
						grid_row.toggle_reqd(fieldname, Boolean(layer && layer.mandatory));
					}
				}
			},

			// Show only the layer columns the voucher accounts use (or rows already carry).
			async refresh_columns() {
				if (!grid()) return;
				const fieldnames = columns();
				let used = 0;
				for (const row of frm.doc[table] || []) {
					const info = await tafsili.get_layers(account_of(row));
					(info.layers || []).forEach((layer) => (used = Math.max(used, layer.layer)));
					fieldnames.forEach((fieldname, index) => {
						if (row[fieldname]) used = Math.max(used, index + 1);
					});
				}
				// The grid-local override rebuilds the visible columns (set_column_disp would only
				// flip the shared docfield and leave the cached column set as it was).
				const shown = fieldnames.filter((_name, index) => index < used);
				const hidden = fieldnames.filter((_name, index) => index >= used);
				const key = `${shown.join()}|${hidden.join()}`;
				if (api.layout !== key) {
					api.layout = key;
					if (hidden.length) grid().set_column_disp_in_list_view(hidden, false);
					if (shown.length) grid().set_column_disp_in_list_view(shown, true);
				}
				for (const row of frm.doc[table] || []) await api.apply_row(row);
			},

			clear_row(row) {
				return Promise.all(
					columns()
						.filter((fieldname) => row[fieldname])
						.map((fieldname) => frappe.model.set_value(row.doctype, row.name, fieldname, null))
				);
			},

			clear_all() {
				return Promise.all((frm.doc[table] || []).map((row) => api.clear_row(row)));
			},
		};
		return api;
	};

	// The header of a voucher can hold the layers of its own posting row (the receivable of an invoice).
	tafsili.header = (frm, account_field, prefix) => {
		const fieldnames = () => tafsili.layer_fields(prefix).filter((name) => frm.fields_dict[name]);
		const api = {
			setup() {
				tafsili.layer_fields(prefix).forEach((fieldname, index) => {
					frm.set_query(fieldname, () => ({
						query: "rahparvaz.tafsili.api.search_allowed_leaves",
						filters: { account: frm.doc[account_field] || "", layer: index + 1 },
					}));
				});
			},
			async apply({ account_changed = false } = {}) {
				const info = await tafsili.get_layers(frm.doc[account_field]);
				const by_layer = {};
				(info.layers || []).forEach((layer) => (by_layer[layer.layer] = layer));
				for (const [index, fieldname] of fieldnames().entries()) {
					const layer = by_layer[index + 1];
					frm.toggle_display(fieldname, Boolean(layer) || Boolean(frm.doc[fieldname]));
					frm.toggle_reqd(fieldname, Boolean(layer && layer.mandatory));
					frm.set_df_property(fieldname, "read_only", layer && !frm.doc.docstatus ? 0 : 1);
					if (!layer && frm.doc[fieldname]) await frm.set_value(fieldname, null);
					else if (layer && layer.single_leaf && !frm.doc[fieldname] && account_changed) {
						await frm.set_value(fieldname, layer.single_leaf);
					}
				}
			},
			async clear() {
				for (const fieldname of fieldnames()) if (frm.doc[fieldname]) await frm.set_value(fieldname, null);
			},
		};
		return api;
	};
})();
