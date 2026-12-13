frappe.ui.form.on("Legal Books Run", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Audit Workbook"), () => {
			window.open(
				`/api/method/rahparvaz.legal_books.export.download_audit_workbook?name=${encodeURIComponent(
					frm.doc.name
				)}`
			);
		});
	},
});
