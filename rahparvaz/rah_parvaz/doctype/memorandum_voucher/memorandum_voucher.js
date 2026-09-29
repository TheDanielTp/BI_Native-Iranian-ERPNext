frappe.ui.form.on("Memorandum Voucher", {
	setup(frm) {
		frm.set_query("memorandum_account", "lines", () => ({
			filters: { company: frm.doc.company, is_group: 0, disabled: 0 },
		}));
		frm.set_query("tafsili_allocation", "lines", (doc, cdt, cdn) => ({
			filters: {
				company: frm.doc.company,
				memorandum_account: locals[cdt][cdn].memorandum_account,
			},
		}));
	},
	company(frm) {
		(frm.doc.lines || []).forEach((row) => {
			frappe.model.set_value(row.doctype, row.name, "memorandum_account", null);
			frappe.model.set_value(row.doctype, row.name, "tafsili_allocation", null);
			frappe.model.set_value(row.doctype, row.name, "tafsili_summary", null);
		});
		frm.refresh_field("lines");
	},
});

frappe.ui.form.on("Memorandum Voucher Line", {
	memorandum_account(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "tafsili_allocation", null);
		frappe.model.set_value(cdt, cdn, "tafsili_summary", null);
	},
	select_tafsili(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!frm.doc.company || !row.memorandum_account) {
			frappe.msgprint(__("Select a company and memorandum account first."));
			return;
		}
		frappe.call({
			method: "rahparvaz.tafsili.api.get_memorandum_editor_data",
			args: {
				company: frm.doc.company,
				account: row.memorandum_account,
				allocation: row.tafsili_allocation,
			},
			callback(response) {
				const data = response.message;
				if (!data.rules.length) {
					frappe.msgprint(__("This account has no Tafsili layer rules."));
					return;
				}
				const fields = data.rules.map((rule) => ({
					fieldname: `layer_${rule.layer_number}`,
					fieldtype: "Link",
					options: "Tafsili Leaf",
					label: `${__("Layer")} ${rule.layer_number} - ${rule.allowed_summary}`,
					reqd: Boolean(rule.mandatory),
					default: rule.selected_leaf,
					get_query: () => ({
						query: "rahparvaz.tafsili.api.search_allowed_memorandum_leaves",
						filters: {
							company: data.company,
							account: row.memorandum_account,
							layer_number: rule.layer_number,
						},
					}),
				}));
				const dialog = new frappe.ui.Dialog({
					title: `${__("Tafsili")} - ${row.memorandum_account}`,
					fields,
					primary_action_label: __("Apply"),
					primary_action(values) {
						const selections = {};
						data.rules.forEach((rule) => {
							selections[rule.layer_number] = values[`layer_${rule.layer_number}`] || null;
						});
						frappe.call({
							method: "rahparvaz.tafsili.api.get_or_create_memorandum_allocation",
							args: { company: frm.doc.company, account: row.memorandum_account,
								selections: JSON.stringify(selections) },
							callback(result) {
								frappe.model.set_value(cdt, cdn, "tafsili_allocation", result.message.name);
								frappe.model.set_value(cdt, cdn, "tafsili_summary", result.message.display_title);
								dialog.hide();
								frm.refresh_field("lines");
							},
						});
					},
				});
				dialog.set_secondary_action(() => {
					frappe.model.set_value(cdt, cdn, "tafsili_allocation", null);
					frappe.model.set_value(cdt, cdn, "tafsili_summary", null);
					dialog.hide();
					frm.refresh_field("lines");
				});
				dialog.set_secondary_action_label(__("Clear"));
				dialog.show();
			},
		});
	},
});
