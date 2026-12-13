// The voucher register on every voucher's form: its document number and status, the changer's reasoned cancel, and for a
// draft dated in a locked range (register/lock.py) the changer's reasoned submit.
$(document).on("form-refresh", async (_event, frm) => {
	if (!frm || !frm.doc || frm.is_new()) return;
	if (frm.doc.docstatus === 0) {
		locked_range(frm);
		return;
	}
	if (["Voucher Register Entry", "Voucher Register Counter"].includes(frm.doctype)) return;
	let info = null;
	try {
		info = await frappe.xcall("rahparvaz.register.status.entry_info", {
			doctype: frm.doctype,
			name: frm.doc.name,
		});
	} catch (error) {
		return;
	}
	if (!info) return;
	const text =
		__("Document number {0} of {1}", [info.register_number, info.fiscal_year]) +
		` · ${__(info.status)}` +
		(info.state === "Cancelled" ? ` · ${__("Cancelled")}` : "");
	frm.dashboard.add_comment(text, info.status === "Temporary" ? "blue" : "orange", true);
	if (info.status !== "Temporary" && info.state === "Live" && frm.doc.docstatus === 1) {
		frm.add_custom_button(
			__("Cancel with a Reason"),
			() => {
				frappe.prompt(
					{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
					async ({ reason }) => {
						await frappe.xcall("rahparvaz.register.status.cancel_with_reason", {
							voucher_type: frm.doctype,
							voucher_no: frm.doc.name,
							reason,
						});
						frm.reload_doc();
					},
					__("This voucher is {0}", [__(info.status)]),
					__("Cancel")
				);
			},
			__("Register")
		);
	}
	frm.add_custom_button(
		__("Print Accounting Document"),
		() => {
			window.open(
				`/printview?doctype=Voucher%20Register%20Entry&name=${encodeURIComponent(
					info.name
				)}&format=Accounting%20Document&no_letterhead=1`
			);
		},
		__("Register")
	);
});

async function locked_range(frm) {
	if (!frm.meta.is_submittable || !frm.doc.company || !frm.doc.posting_date) return;
	let why = null;
	try {
		why = await frappe.xcall("rahparvaz.register.lock.lock_info", {
			company: frm.doc.company,
			posting_date: frm.doc.posting_date,
		});
	} catch (error) {
		return;
	}
	if (!why) return;
	frm.dashboard.add_comment(why, "orange", true);
	frm.add_custom_button(
		__("Submit with a Reason"),
		() => {
			frappe.prompt(
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
				async ({ reason }) => {
					await frappe.xcall("rahparvaz.register.lock.submit_with_reason", {
						doctype: frm.doctype,
						name: frm.doc.name,
						reason,
					});
					frm.reload_doc();
				},
				__("This voucher is dated in a locked period"),
				__("Submit")
			);
		},
		__("Register")
	);
}
