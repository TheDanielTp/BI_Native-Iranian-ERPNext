frappe.ui.form.on("Voucher Register Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Number the Existing Vouchers"), () => {
			frappe.confirm(
				__("Every posting voucher without a document number is numbered once per company and fiscal year, in the order of its posting date and creation. This turns the register on."),
				async () => {
					const result = await frappe.xcall("rahparvaz.register.backfill.number_existing_vouchers");
					const lines = Object.entries(result).map(([company, row]) => `${frappe.utils.escape_html(company)}: ${row.numbered}`);
					frappe.msgprint(lines.join("<br>") || __("Nothing to number."));
					frm.reload_doc();
				}
			);
		});
	},
});
