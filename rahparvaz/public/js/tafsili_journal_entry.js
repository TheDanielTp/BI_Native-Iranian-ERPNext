frappe.provide("rahparvaz.tafsili");

rahparvaz.tafsili.clear_row = (cdt, cdn) =>
	Promise.all([
		frappe.model.set_value(cdt, cdn, "tafsili_allocation", null),
		frappe.model.set_value(cdt, cdn, "tafsili_summary", null),
	]);

frappe.ui.form.on("Journal Entry", {
	company(frm) {
		(frm.doc.accounts || []).forEach((row) => {
			if (row.tafsili_allocation || row.tafsili_summary) {
				rahparvaz.tafsili.clear_row(row.doctype, row.name);
			}
		});
		frm.refresh_field("accounts");
	},
});

frappe.ui.form.on("Journal Entry Account", {
	account(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.tafsili_allocation || row.tafsili_summary) {
			rahparvaz.tafsili.clear_row(cdt, cdn);
		}
	},

	select_tafsili(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.account) {
			frappe.msgprint(__("Select an Account first."));
			return;
		}

		frappe.call({
			method: "rahparvaz.tafsili.api.get_editor_data",
			args: {
				company: frm.doc.company,
				account: row.account,
				allocation: row.tafsili_allocation,
			},
			callback(r) {
				const data = r.message;
				if (!data.rules.length) {
					frappe.msgprint(__("This account has no Tafsili layer rules."));
					return;
				}

				const fields = data.rules.map((rule) => ({
					fieldname: `layer_${rule.layer_number}`,
					fieldtype: "Link",
					options: "Tafsili Leaf",
					label: `${__("Layer")} ${rule.layer_number} — ${rule.allowed_summary}`,
					reqd: Boolean(rule.mandatory),
					default: rule.selected_leaf,
					get_query: () => ({
						query: "rahparvaz.tafsili.api.search_allowed_leaves",
						filters: {
							company: data.company,
							account: row.account,
							layer_number: rule.layer_number,
						},
					}),
				}));

				const dialog = new frappe.ui.Dialog({
					title: `${__("Tafsili")} — ${row.account}`,
					fields,
					primary_action_label: __("Apply"),
					primary_action(values) {
						const selections = {};
						data.rules.forEach((rule) => {
							selections[rule.layer_number] = values[`layer_${rule.layer_number}`] || null;
						});
						frappe.call({
							method: "rahparvaz.tafsili.api.get_or_create_allocation",
							args: {
								company: frm.doc.company,
								account: row.account,
								selections: JSON.stringify(selections),
							},
							callback(result) {
								frappe.model.set_value(cdt, cdn, "tafsili_allocation", result.message.name);
								frappe.model.set_value(cdt, cdn, "tafsili_summary", result.message.display_title);
								dialog.hide();
								frm.refresh_field("accounts");
							},
						});
					},
				});
				dialog.set_secondary_action(() => {
					rahparvaz.tafsili.clear_row(cdt, cdn).then(() => {
						dialog.hide();
						frm.refresh_field("accounts");
					});
				});
				dialog.set_secondary_action_label(__("Clear"));
				dialog.show();
			},
		});
	},
});
