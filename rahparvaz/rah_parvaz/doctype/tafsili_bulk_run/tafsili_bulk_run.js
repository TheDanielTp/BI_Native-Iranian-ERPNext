frappe.ui.form.on("Tafsili Bulk Run", {
	refresh(frm) {
		const running = ["Queued", "Running"].includes(frm.doc.status);
		if (running) {
			frm.add_custom_button(__("Cancel"), async () => {
				await frappe.xcall("rahparvaz.tafsili.api.bulk_cancel", { run: frm.doc.name });
				frm.reload_doc();
			});
			frm.dashboard.set_headline(
				__("Running in the background: {0} of {1}", [
					frm.doc.done + frm.doc.skipped + frm.doc.failed,
					frm.doc.total || "?",
				])
			);
		}
		if (
			!running &&
			(frm.doc.failures || []).length &&
			["Connect masters", "Disconnect masters"].includes(frm.doc.kind)
		) {
			frm.add_custom_button(__("Retry failed"), async () => {
				const run = await frappe.xcall("rahparvaz.tafsili.api.bulk_retry", {
					run: frm.doc.name,
				});
				frappe.set_route("Form", "Tafsili Bulk Run", run);
			});
		}
		frappe.realtime.off("tafsili_bulk_run");
		frappe.realtime.on("tafsili_bulk_run", (data) => {
			if (data.run === frm.doc.name) frm.reload_doc();
		});
	},
});
