// Tafsili on the Payment Entry: the account money leaves (paid from), the account it arrives in (paid to), and the
// deduction rows. Each side holds the layers of its own posting row; the party's side is completed from the party,
// the other side from the company bank account and the cost center, exactly as the server does when the entry is saved.
(() => {
	const tafsili = rahparvaz.tafsili;
	const sides = {};
	const party_account = (frm) => {
		if (frm.doc.payment_type === "Receive") return frm.doc.paid_from;
		if (frm.doc.payment_type === "Pay") return frm.doc.paid_to;
		return null;
	};
	const context_of = (frm, account_field) => () => {
		const common = { cost_center: frm.doc.cost_center, project: frm.doc.project };
		if (frm.doc[account_field] && frm.doc[account_field] === party_account(frm)) {
			return { ...common, party_type: frm.doc.party_type, party: frm.doc.party };
		}
		return { ...common, bank_account: frm.doc.bank_account };
	};
	const side = (frm, account_field, prefix) => {
		sides[prefix] =
			sides[prefix] ||
			tafsili.header(frm, account_field, prefix, context_of(frm, account_field));
		return sides[prefix];
	};
	const both = (frm) => [side(frm, "paid_from", "paid_from_"), side(frm, "paid_to", "paid_to_")];
	const deductions = {};
	const deduction_table = (frm) => {
		deductions.table =
			deductions.table ||
			tafsili.table(
				frm,
				"deductions",
				(row) => row.account,
				(row) => ({ cost_center: row.cost_center, project: frm.doc.project })
			);
		return deductions.table;
	};

	frappe.ui.form.on("Payment Entry", {
		setup(frm) {
			both(frm).forEach((item) => item.setup());
			deduction_table(frm).setup();
		},
		refresh(frm) {
			both(frm).forEach((item) => item.apply());
			deduction_table(frm).refresh_columns();
		},
		company(frm) {
			tafsili.forget_layers();
			both(frm).forEach((item) => item.clear());
		},
		paid_from: (frm) => change_side(frm, "paid_from", "paid_from_"),
		paid_to: (frm) => change_side(frm, "paid_to", "paid_to_"),
		party_type: (frm) => both(frm).forEach((item) => item.derive()),
		party: (frm) => both(frm).forEach((item) => item.derive()),
		cost_center: (frm) => both(frm).forEach((item) => item.derive()),
		project: (frm) => both(frm).forEach((item) => item.derive()),
		bank_account: (frm) => both(frm).forEach((item) => item.derive()),
		payment_type: (frm) => both(frm).forEach((item) => item.derive()),
	});

	const change_side = (frm, account_field, prefix) => {
		const item = side(frm, account_field, prefix);
		item.clear()
			.then(() => item.apply({ account_changed: true }))
			.then(() => item.derive());
	};

	// A person typed in a layer cell of either side: it is theirs from now on.
	const typed = {};
	["paid_from_", "paid_to_"].forEach((prefix) => {
		tafsili.layer_fields(prefix).forEach((field, index) => {
			typed[field] = (frm) =>
				side(frm, prefix === "paid_from_" ? "paid_from" : "paid_to", prefix).typed(
					index + 1
				);
		});
	});
	frappe.ui.form.on("Payment Entry", typed);

	frappe.ui.form.on("Payment Entry Deduction", {
		async account(frm, cdt, cdn) {
			const row = locals[cdt][cdn];
			await deduction_table(frm).clear_row(row);
			await deduction_table(frm).apply_row(row, { account_changed: true });
			await deduction_table(frm).derive(row);
			deduction_table(frm).refresh_columns();
		},
		cost_center: (frm, cdt, cdn) => deduction_table(frm).derive(locals[cdt][cdn]),
		form_render: (frm, cdt, cdn) => deduction_table(frm).apply_row(locals[cdt][cdn]),
		...Object.fromEntries(
			tafsili
				.layer_fields()
				.map((field, index) => [
					field,
					(frm, cdt, cdn) => deduction_table(frm).typed(locals[cdt][cdn], index + 1),
				])
		),
	});
})();
