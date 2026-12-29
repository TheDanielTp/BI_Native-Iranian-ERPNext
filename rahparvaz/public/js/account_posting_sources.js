// Posting sources of an account (accounting/posting_sources.py): changing them on the form makes them the account's own, and
// unticking "Own Posting Sources" brings back the parent's, as the server decides on save.
(() => {
	const RESTRICT = "rahparvaz_restrict_sources";
	const SOURCES = [
		"rahparvaz_from_manual",
		"rahparvaz_from_treasury",
		"rahparvaz_from_sales",
		"rahparvaz_from_purchase",
		"rahparvaz_from_stock",
		"rahparvaz_from_assets",
		"rahparvaz_from_payroll",
		"rahparvaz_from_other",
	];
	const FIELDS = [RESTRICT, ...SOURCES];
	const OWN = "rahparvaz_own_sources";
	let filling = false;

	async function fill(frm, values) {
		filling = true;
		try {
			for (const fieldname of Object.keys(values))
				await frm.set_value(fieldname, cint(values[fieldname]));
		} finally {
			filling = false;
		}
	}

	async function take_parent(frm) {
		if (!frm.doc.parent_account || !frm.fields_dict[OWN]) return;
		const { message } = await frappe.db.get_value("Account", frm.doc.parent_account, FIELDS);
		await fill(frm, Object.fromEntries(FIELDS.map((name) => [name, message?.[name]])));
	}

	const changed = (frm) => {
		if (filling || !frm.fields_dict[OWN] || frm.doc[OWN] || !frm.doc.parent_account) return;
		frm.set_value(OWN, 1);
	};

	const handlers = {
		[OWN](frm) {
			if (!frm.doc[OWN]) take_parent(frm);
		},
		[RESTRICT](frm) {
			changed(frm);
			if (!filling && !frm.doc[RESTRICT])
				fill(frm, Object.fromEntries(SOURCES.map((name) => [name, 0])));
		},
	};
	for (const fieldname of SOURCES) handlers[fieldname] = changed;
	frappe.ui.form.on("Account", handlers);
})();
