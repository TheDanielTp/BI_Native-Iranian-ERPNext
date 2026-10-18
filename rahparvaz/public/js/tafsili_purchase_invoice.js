// Tafsili on the Purchase Invoice: the payable row takes its layers from the header.
(() => {
	const tafsili = rahparvaz.tafsili;
	let payable = null;
	const header = (frm) => {
		payable = payable || tafsili.header(frm, "credit_to", "payable_");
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
				.then(() => header(frm).apply({ account_changed: true }));
		},
	});
})();
