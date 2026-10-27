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
	const resolved = {};
	tafsili.get_layers = (account) => {
		if (!account) return Promise.resolve({ layers: [] });
		if (!cache[account]) {
			cache[account] = frappe
				.xcall("rahparvaz.tafsili.api.get_account_layers", { account })
				.catch(() => ({ layers: [] }))
				.then((info) => (resolved[account] = info));
		}
		return cache[account];
	};

	// What "Create a new Tafsili account" from a cell starts with: the company, the first group the layer accepts
	// whole (an Only Selected group cannot take a new account), and the text the person typed as the title.
	tafsili.new_leaf_options = (company, account, layer, field) => {
		const info =
			(resolved[account] &&
				(resolved[account].layers || []).find((item) => item.layer === layer)) ||
			null;
		const target = info && (info.targets || []).find((item) => item.scope !== "Only Selected");
		const options = { company };
		if (target) options.tafsili_group = target.group;
		const typed = field && field.get_label_value ? field.get_label_value() : "";
		if (typed) options.leaf_title = typed;
		return options;
	};
	const company_cache = {};
	// Layers any ledger account of a company defines.
	tafsili.company_layers = (company) => {
		if (!company_cache[company]) {
			company_cache[company] = frappe
				.xcall("rahparvaz.tafsili.api.get_company_layers", { company })
				.catch(() => 0);
		}
		return company_cache[company];
	};
	tafsili.forget_layers = (account) => {
		if (!account) Object.keys(company_cache).forEach((key) => delete company_cache[key]);
		if (account) delete cache[account];
		else Object.keys(cache).forEach((key) => delete cache[key]);
	};

	// A Tafsili cell accepts what a person types (the code, in any digits, or part of the title),
	// not only a pick from the list: before Frappe validates the link, the text is resolved to the
	// account it stands for. Validation itself runs the same search as the list, so a value that is
	// not allowed for the row's account and layer is still refused and the cell is emptied.
	tafsili.patch_link_control = () => {
		const proto = frappe.ui.form.ControlLink && frappe.ui.form.ControlLink.prototype;
		if (!proto || proto._rahparvaz_tafsili) return;
		const original = proto.validate_link_and_fetch;
		proto.validate_link_and_fetch = function (value) {
			const field = (this.df && this.df.fieldname) || "";
			if (
				this.df.options !== "Tafsili Leaf" ||
				!/tafsili_\d+$/.test(field) ||
				!value ||
				!this.get_search_args
			) {
				return original.call(this, value);
			}
			const args = this.get_search_args(value);
			if (!args) return original.call(this, value);
			return frappe
				.xcall("rahparvaz.tafsili.api.resolve_leaf", {
					text: value,
					filters: args.filters,
				})
				.then((name) => original.call(this, name || value));
		};
		proto._rahparvaz_tafsili = true;
	};

	const present = (docfields, fieldnames) =>
		fieldnames.filter((name) => docfields.some((df) => df.fieldname === name));

	// Completion in the browser: the cell shows what saving would store (the server completes again on save).
	// `bits` is the row's automatic marker: bit n set means layer n was filled by completion, so it follows the
	// row's party, cost center and project; a cell the person types is theirs and its bit is cleared.
	const bit = (layer) => 1 << (layer - 1);

	// A table of postings: `account_of(row)` is the ledger account the row posts to, `context_of(row)` what the
	// row knows (party_type, party, cost_center, project, bank_account).
	tafsili.table = (frm, table, account_of, context_of = () => ({})) => {
		tafsili.patch_link_control();
		const grid = () => frm.fields_dict[table] && frm.fields_dict[table].grid;
		const columns = () => (grid() ? present(grid().docfields, tafsili.layer_fields()) : []);

		const api = {
			setup() {
				tafsili.layer_fields().forEach((fieldname, index) => {
					frm.set_query(fieldname, table, (_doc, cdt, cdn) => ({
						query: "rahparvaz.tafsili.api.search_allowed_leaves",
						filters: { account: account_of(locals[cdt][cdn]) || "", layer: index + 1 },
					}));
					const docfield =
						grid() &&
						(grid().docfields || []).find((df) => df.fieldname === fieldname);
					if (docfield) {
						docfield.get_route_options_for_new_doc = (field) =>
							tafsili.new_leaf_options(
								frm.doc.company,
								account_of(field.doc || {}),
								index + 1,
								field
							);
					}
				});
			},

			// Lock the layers the row's account lacks and mark the mandatory ones. Frappe keeps these
			// flags on the cells of an open row only, so they are applied when a row is opened too.
			async apply_flags(row) {
				const info = await tafsili.get_layers(account_of(row));
				const by_layer = {};
				(info.layers || []).forEach((layer) => (by_layer[layer.layer] = layer));
				const grid_row = grid() && grid().get_row(row.name);
				if (!grid_row) return;
				columns().forEach((fieldname, index) => {
					const layer = by_layer[index + 1];
					grid_row.toggle_editable(fieldname, Boolean(layer) && !frm.doc.docstatus);
					grid_row.toggle_reqd(fieldname, Boolean(layer && layer.mandatory));
				});
			},

			// Clear what the account does not take, fill a layer that has a single possible value.
			async apply_row(row, { account_changed = false } = {}) {
				const info = await tafsili.get_layers(account_of(row));
				const by_layer = {};
				(info.layers || []).forEach((layer) => (by_layer[layer.layer] = layer));
				for (const [index, fieldname] of columns().entries()) {
					const layer = by_layer[index + 1];
					if (!layer && row[fieldname]) {
						await frappe.model.set_value(row.doctype, row.name, fieldname, null);
					} else if (layer && layer.single_leaf && !row[fieldname] && account_changed) {
						await frappe.model.set_value(
							row.doctype,
							row.name,
							fieldname,
							layer.single_leaf
						);
					}
				}
				await api.apply_flags(row);
			},

			// Fill the row's Tafsili cells from what the row names (party, cost center, project, bank account).
			// Typed cells are kept; automatic ones follow the row. Returns the reason when a layer cannot be filled.
			async derive(row) {
				const account = account_of(row);
				if (!account || !frm.doc.company) return null;
				const info = await tafsili.get_layers(account);
				if (!(info.layers || []).length) return null;
				const fieldnames = columns();
				const values = {};
				fieldnames.forEach((fieldname, index) => {
					if (row[fieldname]) values[index + 1] = row[fieldname];
				});
				const result = await frappe.xcall("rahparvaz.tafsili.api.complete_row", {
					company: frm.doc.company,
					account,
					values,
					context: context_of(row),
					auto: row.tafsili_auto || 0,
					posting_date: frm.doc.posting_date,
				});
				if (result.problem) {
					// Nothing is changed: the person decides, and saving explains again.
					frappe.show_alert(
						{
							message: `${__("Row {0}", [row.idx])}: ${result.problem}`,
							indicator: "orange",
						},
						8
					);
					return result.problem;
				}
				api.deriving = true;
				try {
					for (const [index, fieldname] of fieldnames.entries()) {
						const next = (result.values || {})[index + 1] || null;
						if ((row[fieldname] || null) !== next) {
							await frappe.model.set_value(row.doctype, row.name, fieldname, next);
						}
					}
					if (
						(row.tafsili_auto || 0) !== result.bits &&
						frappe.meta.has_field(row.doctype, "tafsili_auto")
					) {
						await frappe.model.set_value(
							row.doctype,
							row.name,
							"tafsili_auto",
							result.bits
						);
					}
				} finally {
					api.deriving = false;
				}
				return result.problem;
			},

			// A person typed in a cell: it is theirs from now on.
			typed(row, layer) {
				if (api.deriving || !frappe.meta.has_field(row.doctype, "tafsili_auto")) return;
				const bits = (row.tafsili_auto || 0) & ~bit(layer);
				if (bits !== (row.tafsili_auto || 0))
					frappe.model.set_value(row.doctype, row.name, "tafsili_auto", bits);
			},

			// Apply the flags when a row opens for editing (the cells exist only from then on).
			bind_rows() {
				if (!grid() || api.bound) return;
				api.bound = true;
				grid().wrapper.on("click focusin", ".grid-row", (event) => {
					const name = $(event.currentTarget).attr("data-name");
					const row = (frm.doc[table] || []).find((item) => item.name === name);
					if (row) setTimeout(() => api.apply_flags(row), 100);
				});
			},

			// Show the layer columns the company uses (and any a row already carries), and only those.
			// Calls run one after another: two overlapping calls could apply layouts out of order.
			refresh_columns() {
				api.queue = (api.queue || Promise.resolve())
					.then(() => api.apply_layout())
					.catch(() => {});
				return api.queue;
			},

			// A user who saved their own column layout (Configure columns) would never see a layer
			// column: Frappe then draws only the saved columns. The layers the voucher uses are added
			// to the saved layout (after the last layer column, else after the account column) and the
			// ones it does not use are taken out. Only the layout held in the browser changes; it is
			// saved with the user's next Configure columns.
			merge_saved_layout(shown, hidden) {
				const saved = (frappe.model.user_settings[frm.doctype] || {}).GridView;
				const layout = saved && saved[grid().doctype];
				if (!layout || !layout.length) return false;
				const before = layout.map((column) => column.fieldname).join();
				const kept = layout.filter((column) => !hidden.includes(column.fieldname));
				for (const fieldname of shown) {
					if (kept.some((column) => column.fieldname === fieldname)) continue;
					let at = kept
						.map((column) => tafsili.layer_fields().includes(column.fieldname))
						.lastIndexOf(true);
					if (at < 0) at = kept.findIndex((column) => column.fieldname === "account");
					kept.splice(at + 1, 0, { fieldname, columns: 2, sticky: 0 });
				}
				layout.splice(0, layout.length, ...kept);
				return before !== layout.map((column) => column.fieldname).join();
			},

			async apply_layout() {
				if (!grid()) return;
				const fieldnames = columns();
				let used = frm.doc.company ? await tafsili.company_layers(frm.doc.company) : 0;
				for (const row of frm.doc[table] || []) {
					fieldnames.forEach((fieldname, index) => {
						if (row[fieldname]) used = Math.max(used, index + 1);
					});
				}
				const shown = fieldnames.filter((_name, index) => index < used);
				const hidden = fieldnames.filter((_name, index) => index >= used);
				const key = `${shown.join()}|${hidden.join()}`;
				const merged = api.merge_saved_layout(shown, hidden);
				if (api.layout !== key || merged) {
					api.layout = key;
					if (hidden.length) grid().set_column_disp_in_list_view(hidden, false);
					if (shown.length) grid().set_column_disp_in_list_view(shown, true);
					grid().grid_rows_by_docname = {};
				}
				// Rows keep their own copy of the column definitions, made when they were built; bring
				// every existing row in line, or a column shows in the header but not in the cell.
				(grid().grid_rows || []).forEach((grid_row) => {
					(grid_row.docfields || []).forEach((df) => {
						if (fieldnames.includes(df.fieldname))
							df.hidden = shown.includes(df.fieldname) ? 0 : 1;
					});
				});
				api.bind_rows();
				for (const row of frm.doc[table] || []) await api.apply_row(row);
			},

			clear_row(row) {
				return Promise.all(
					columns()
						.filter((fieldname) => row[fieldname])
						.map((fieldname) =>
							frappe.model.set_value(row.doctype, row.name, fieldname, null)
						)
				);
			},

			clear_all() {
				return Promise.all((frm.doc[table] || []).map((row) => api.clear_row(row)));
			},
		};
		return api;
	};

	// The header of a voucher can hold the layers of its own posting row (the receivable of an invoice).
	tafsili.header = (frm, account_field, prefix, context_of = () => ({})) => {
		tafsili.patch_link_control();
		const fieldnames = () =>
			tafsili.layer_fields(prefix).filter((name) => frm.fields_dict[name]);
		const marker = `${prefix}tafsili_auto`;
		const api = {
			// The same completion as a row's, for the header's own posting row (the receivable or payable).
			async derive() {
				const account = frm.doc[account_field];
				if (!account || !frm.doc.company) return null;
				const info = await tafsili.get_layers(account);
				if (!(info.layers || []).length) return null;
				const names = fieldnames();
				const values = {};
				names.forEach((fieldname, index) => {
					if (frm.doc[fieldname]) values[index + 1] = frm.doc[fieldname];
				});
				const result = await frappe.xcall("rahparvaz.tafsili.api.complete_row", {
					company: frm.doc.company,
					account,
					values,
					context: context_of(),
					auto: frm.doc[marker] || 0,
					posting_date: frm.doc.posting_date,
				});
				if (result.problem) {
					frappe.show_alert({ message: result.problem, indicator: "orange" }, 8);
					return result.problem;
				}
				api.deriving = true;
				try {
					for (const [index, fieldname] of names.entries()) {
						const next = (result.values || {})[index + 1] || null;
						if ((frm.doc[fieldname] || null) !== next)
							await frm.set_value(fieldname, next);
					}
					if (
						(frm.doc[marker] || 0) !== result.bits &&
						frm.fields_dict[marker] !== undefined
					) {
						await frm.set_value(marker, result.bits);
					} else if ((frm.doc[marker] || 0) !== result.bits) {
						frm.doc[marker] = result.bits;
					}
				} finally {
					api.deriving = false;
				}
				return result.problem;
			},
			typed(layer) {
				if (api.deriving) return;
				frm.doc[marker] = (frm.doc[marker] || 0) & ~bit(layer);
			},
			setup() {
				tafsili.layer_fields(prefix).forEach((fieldname, index) => {
					frm.set_query(fieldname, () => ({
						query: "rahparvaz.tafsili.api.search_allowed_leaves",
						filters: { account: frm.doc[account_field] || "", layer: index + 1 },
					}));
					if (frm.fields_dict[fieldname]) {
						frm.fields_dict[fieldname].df.get_route_options_for_new_doc = (field) =>
							tafsili.new_leaf_options(
								frm.doc.company,
								frm.doc[account_field],
								index + 1,
								field
							);
					}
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
					frm.set_df_property(
						fieldname,
						"read_only",
						layer && !frm.doc.docstatus ? 0 : 1
					);
					if (!layer && frm.doc[fieldname]) await frm.set_value(fieldname, null);
					else if (
						layer &&
						layer.single_leaf &&
						!frm.doc[fieldname] &&
						account_changed
					) {
						await frm.set_value(fieldname, layer.single_leaf);
					}
				}
			},
			async clear() {
				for (const fieldname of fieldnames())
					if (frm.doc[fieldname]) await frm.set_value(fieldname, null);
			},
		};
		return api;
	};
})();
