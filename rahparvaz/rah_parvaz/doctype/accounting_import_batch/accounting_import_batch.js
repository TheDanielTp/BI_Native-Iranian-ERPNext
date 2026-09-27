frappe.ui.form.on("Accounting Import Batch", {
	refresh(frm) {
		if (!frm.is_new() && ["Draft", "Analyzed", "Validated", "Failed"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Analyze Source"), () => {
				frappe.call({
					method: "rahparvaz.accounting_import.service.analyze_batch",
					args: { batch_name: frm.doc.name },
					freeze: true,
					freeze_message: __("Analyzing and staging the source file…"),
					callback: () => frm.reload_doc(),
				});
			});
		}

		if (!frm.is_new()) {
			frm.add_custom_button(__("View Staged Records"), () => {
				frappe.set_route("List", "Accounting Import Record", {
					import_batch: frm.doc.name,
				});
			});
		}
	},
});
