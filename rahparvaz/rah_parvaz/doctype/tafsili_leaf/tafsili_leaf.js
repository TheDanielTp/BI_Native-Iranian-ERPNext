frappe.ui.form.on("Tafsili Leaf", {
	setup(frm) {
		frm.set_query("tafsili_group", () => ({
			filters: { company: frm.doc.company, disabled: 0 },
		}));
	},
	company(frm) {
		if (frm.doc.tafsili_group) frm.set_value("tafsili_group", null);
	},
	refresh(frm) {
		if (frm.is_new()) return;
		// The same dialog as after a new account, for later: link or create the master of this account.
		frm.add_custom_button(
			__("Master"),
			() => rahparvaz.tafsili.leaf_dialog(frm.doc),
			__("Actions")
		);
		// Correcting posted vouchers is a document of its own: preview, approval, tie-out, reversible.
		const correct = (correction_type) => () =>
			frappe.new_doc("Tafsili Correction", {
				company: frm.doc.company,
				correction_type,
				from_leaf: frm.doc.name,
			});
		frm.add_custom_button(__("Merge into another account"), correct("Merge"), __("Actions"));
		frm.add_custom_button(__("Move to another group"), correct("Move"), __("Actions"));
		frm.add_custom_button(__("Replace in vouchers"), correct("Replace"), __("Actions"));
	},
	before_save(frm) {
		frm.__tafsili_new = frm.is_new();
	},
	after_save(frm) {
		if (!frm.__tafsili_new) return;
		frm.__tafsili_new = false;
		rahparvaz.tafsili.leaf_dialog(frm.doc);
	},
});
