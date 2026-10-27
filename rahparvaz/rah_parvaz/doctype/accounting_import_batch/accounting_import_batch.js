frappe.ui.form.on("Accounting Import Batch", {
	refresh(frm) {
		if (
			!frm.is_new() &&
			["Draft", "Analyzed", "Validated", "Failed"].includes(frm.doc.status)
		) {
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

		if (!frm.is_new() && frm.doc.status === "Validated") {
			frm.add_custom_button(__("Import Master Data"), () => {
				if (frm.doc.dry_run) {
					frappe.msgprint(
						__("Disable Dry Run and save the batch before importing master data.")
					);
					return;
				}
				frappe.confirm(
					__(
						"Create the company, chart of accounts, Tafsili masters, and account rules from this validated batch?"
					),
					() =>
						frappe.call({
							method: "rahparvaz.accounting_import.masters.import_masters",
							args: { batch_name: frm.doc.name },
							freeze: true,
							freeze_message: __("Importing master data…"),
							callback: () => frm.reload_doc(),
						})
				);
			});
		}

		if (
			!frm.is_new() &&
			["Masters Imported", "Failed"].includes(frm.doc.status) &&
			frm.doc.target_company
		) {
			frm.add_custom_button(__("Import Vouchers"), () => {
				frappe.confirm(
					__(
						"Create and submit all validated historical vouchers, then reconcile them with the source?"
					),
					() =>
						frappe.call({
							method: "rahparvaz.accounting_import.vouchers.import_vouchers",
							args: { batch_name: frm.doc.name },
							freeze: true,
							freeze_message: __("Importing and reconciling historical vouchers…"),
							callback: () => frm.reload_doc(),
						})
				);
			});
		}
	},
});
