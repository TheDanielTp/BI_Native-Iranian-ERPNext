frappe.ui.form.on("Tafsili Leaf", {
	setup(frm) {
		frm.set_query("tafsili_group", () => ({ filters: { company: frm.doc.company, disabled: 0 } }));
	},
	company(frm) {
		if (frm.doc.tafsili_group) frm.set_value("tafsili_group", null);
	},
});
