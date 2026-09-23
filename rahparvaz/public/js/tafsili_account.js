frappe.ui.form.on("Account", {
	setup(frm) {
		frm.set_query("tafsili_group", "tafsili_layer_rules", () => ({
			filters: { company: frm.doc.company, disabled: 0 },
		}));
	},
});
