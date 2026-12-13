// Account nature (accounting/nature.py): the group and the adjustment account come from the account's own company, and
// changing a nature setting on the form makes the settings the account's own, as the server decides on save.
(() => {
	const FIELDS = [
		"rahparvaz_balance_nature",
		"rahparvaz_nature_control",
		"rahparvaz_nature_group",
		"rahparvaz_nature_counter_account",
	];
	const OWN = "rahparvaz_own_nature";
	let inheriting = false;

	async function take_parent(frm) {
		if (!frm.doc.parent_account || !frm.fields_dict[OWN]) return;
		const { message } = await frappe.db.get_value("Account", frm.doc.parent_account, FIELDS);
		inheriting = true;
		try {
			for (const fieldname of FIELDS)
				await frm.set_value(fieldname, message?.[fieldname] || "");
		} finally {
			inheriting = false;
		}
	}

	function mark_own(frm, fieldname) {
		if (inheriting || !frm.fields_dict[OWN] || frm.doc[OWN] || !frm.doc.parent_account) return;
		if (frm.doc[fieldname] !== undefined) frm.set_value(OWN, 1);
	}

	const handlers = {
		setup(frm) {
			frm.set_query("rahparvaz_nature_group", () => ({
				filters: { company: frm.doc.company },
			}));
			frm.set_query("rahparvaz_nature_counter_account", () => ({
				filters: {
					company: frm.doc.company,
					is_group: 0,
					report_type: frm.doc.report_type,
					is_memorandum: 0,
				},
			}));
		},
		rahparvaz_own_nature(frm) {
			if (!frm.doc[OWN]) take_parent(frm);
		},
	};
	for (const fieldname of FIELDS) handlers[fieldname] = (frm) => mark_own(frm, fieldname);
	frappe.ui.form.on("Account", handlers);
})();
