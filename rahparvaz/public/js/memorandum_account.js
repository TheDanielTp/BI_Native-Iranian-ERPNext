// Memorandum (انتظامی) flag on the Account form.
//
// An account inside a memorandum group is always a memorandum account, so the flag is
// shown but locked there. Whether an account may still change its flag (it has no
// General Ledger or memorandum entries) is decided on the server when it is saved.
frappe.ui.form.on("Account", {
	refresh(frm) {
		const parent = frm.doc.parent_account;
		const apply = (parent_is_memorandum) => {
			frm.set_df_property("is_memorandum", "read_only", parent_is_memorandum ? 1 : 0);
			if (parent_is_memorandum && !frm.doc.is_memorandum) {
				frm.set_value("is_memorandum", 1);
			}
		};
		if (!parent) {
			apply(0);
			return;
		}
		frappe.db.get_value("Account", parent, "is_memorandum").then((r) => {
			apply(Boolean(r.message && r.message.is_memorandum));
		});
	},

	parent_account(frm) {
		frm.trigger("refresh");
	},
});
