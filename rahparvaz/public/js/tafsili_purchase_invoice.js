// Tafsili on the Purchase Invoice: the payable row takes its layers from the header.
(() => {
	const tafsili = rahparvaz.tafsili;
	let payable = null;
	const header = (frm) => {
		payable =
			payable ||
			tafsili.header(frm, "credit_to", "payable_", () => ({
				party_type: "Supplier",
				party: frm.doc.supplier,
				cost_center: frm.doc.cost_center,
				project: frm.doc.project,
			}));
		return payable;
	};

	frappe.ui.form.on("Purchase Invoice", {
		setup(frm) {
			header(frm).setup();
		},
		refresh(frm) {
			header(frm).apply();
		},
		company(frm) {
			tafsili.forget_layers();
			header(frm).clear();
		},
		credit_to(frm) {
			header(frm)
				.clear()
				.then(() => header(frm).apply({ account_changed: true }))
				.then(() => header(frm).derive());
		},
		supplier: (frm) => header(frm).derive(),
		cost_center: (frm) => header(frm).derive(),
		project: (frm) => header(frm).derive(),
	});
	const typed = {};
	tafsili.layer_fields("payable_").forEach((field, index) => {
		typed[field] = (frm) => header(frm).typed(index + 1);
	});
	frappe.ui.form.on("Purchase Invoice", typed);
})();
