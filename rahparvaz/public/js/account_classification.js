// Classification of an account for the performance statements (financial_reporting/inheritance.py).
//
// A Moein account takes its Kol's account category and expense nature. Changing either on
// the form makes them the account's own; unticking "Own Classification" brings back the
// parent's. The server decides the same when the account is saved, so this only shows it early.
(() => {
	const FIELDS = ["account_category", "rahparvaz_expense_nature"];
	const OWN = "rahparvaz_own_classification";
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
		if (inheriting || !frm.fields_dict[OWN] || !frm.doc[fieldname] || frm.doc[OWN]) return;
		frm.set_value(OWN, 1);
	}

	frappe.ui.form.on("Account", {
		account_category: (frm) => mark_own(frm, "account_category"),
		rahparvaz_expense_nature: (frm) => mark_own(frm, "rahparvaz_expense_nature"),
		rahparvaz_own_classification(frm) {
			if (!frm.doc[OWN]) take_parent(frm);
		},
		parent_account(frm) {
			if (!frm.doc[OWN]) take_parent(frm);
		},
	});
})();
