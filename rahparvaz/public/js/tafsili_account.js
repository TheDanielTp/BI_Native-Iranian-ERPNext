frappe.ui.form.on("Account", {
	setup(frm) {
		frm.set_query("tafsili_group", "tafsili_layer_rules", () => ({
			filters: { company: frm.doc.company, disabled: 0 },
		}));
		frm.set_query("tafsili_leaf", "tafsili_layer_rules", (_doc, _cdt, cdn) => {
			const row = locals["Tafsili Layer Rule"][cdn];
			return {
				filters: {
					company: frm.doc.company,
					tafsili_group: row.tafsili_group || "",
					disabled: 0,
				},
			};
		});
	},
});

frappe.ui.form.on("Tafsili Layer Rule", {
	restriction_type(_frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.restriction_type !== "Specific Leaf" && row.tafsili_leaf) {
			frappe.model.set_value(cdt, cdn, "tafsili_leaf", null);
		}
	},

	tafsili_group(_frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.tafsili_leaf) {
			frappe.model.set_value(cdt, cdn, "tafsili_leaf", null);
		}
	},
});
