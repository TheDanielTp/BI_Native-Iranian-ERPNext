// The memorandum (انتظامی) section of the Journal Entry.
//
// Memorandum accounts live in their own ledger and never reach the General Ledger, so the
// two account tables are kept apart: the normal table offers no memorandum account and the
// section offers nothing else. The section must balance on its own, which is shown while
// the user types.
frappe.provide("rahparvaz.memorandum");

rahparvaz.memorandum.totals = (frm) => {
	let debit = 0;
	let credit = 0;
	(frm.doc.memorandum_accounts || []).forEach((row) => {
		debit += flt(row.debit);
		credit += flt(row.credit);
	});
	return { debit, credit };
};

rahparvaz.memorandum.show_balance = (frm) => {
	const rows = frm.doc.memorandum_accounts || [];
	frm.set_intro("");
	if (!rows.length) return;
	const { debit, credit } = rahparvaz.memorandum.totals(frm);
	const difference = flt(debit - credit, precision("debit", rows[0]));
	if (difference) {
		frm.set_intro(
			__("Memorandum Accounts: debit {0}, credit {1}. The difference of {2} must be zero.", [
				format_currency(debit),
				format_currency(credit),
				format_currency(Math.abs(difference)),
			]),
			"orange"
		);
	}
};

// ERPNext builds the account filter for every account picker of the form (the grid and the
// quick-entry dialog) in one function; wrapping it keeps memorandum accounts out of all of them.
rahparvaz.memorandum.patch_account_query = () => {
	const journal_entry = erpnext.journal_entry;
	if (!journal_entry || journal_entry.account_query._rahparvaz_memorandum) return;
	const original = journal_entry.account_query;
	journal_entry.account_query = function (frm) {
		const query = original.call(this, frm);
		query.filters = Object.assign({}, query.filters, { is_memorandum: 0 });
		return query;
	};
	journal_entry.account_query._rahparvaz_memorandum = true;
};

frappe.ui.form.on("Journal Entry", {
	setup(frm) {
		frm.set_query("account", "memorandum_accounts", () => ({
			filters: { company: frm.doc.company, is_group: 0, disabled: 0, is_memorandum: 1 },
		}));
	},

	onload() {
		rahparvaz.memorandum.patch_account_query();
	},

	refresh(frm) {
		rahparvaz.memorandum.show_balance(frm);
	},

	company(frm) {
		if ((frm.doc.memorandum_accounts || []).length) {
			frm.clear_table("memorandum_accounts");
			frm.refresh_field("memorandum_accounts");
			rahparvaz.memorandum.show_balance(frm);
		}
	},
});

frappe.ui.form.on("Journal Entry Memorandum Account", {
	debit(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (flt(row.debit) && flt(row.credit)) frappe.model.set_value(cdt, cdn, "credit", 0);
		rahparvaz.memorandum.show_balance(frm);
	},

	credit(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (flt(row.credit) && flt(row.debit)) frappe.model.set_value(cdt, cdn, "debit", 0);
		rahparvaz.memorandum.show_balance(frm);
	},

	memorandum_accounts_remove(frm) {
		rahparvaz.memorandum.show_balance(frm);
	},
});
