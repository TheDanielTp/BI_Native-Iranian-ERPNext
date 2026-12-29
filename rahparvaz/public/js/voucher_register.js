// The voucher register on every voucher's form: its document number and status, the review and taking it back
// (register/review.py), the changer's reasoned cancel, and for a draft dated in a locked range (register/lock.py) or outside
// the posting sources of its accounts (accounting/posting_sources.py) the changer's reasoned submit.
frappe.provide("rahparvaz.register");

$(document).on("form-refresh", async (_event, frm) => {
	if (!frm || !frm.doc || frm.is_new()) return;
	if (frm.doc.docstatus === 0) {
		draft_notices(frm);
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
		(info.reviewed_by ? ` · ${__("Reviewed By")}: ${info.reviewed_by}` : "") +
		(info.state === "Cancelled" ? ` · ${__("Cancelled")}` : "");
	const colour = { Temporary: "blue", Reviewed: "green" }[info.status] || "orange";
	frm.dashboard.add_comment(frappe.utils.escape_html(text), colour, true);
	const live = info.state === "Live" && frm.doc.docstatus === 1;
	if (live && info.may_review) review_buttons(frm, info);
	if (live && ["Permanent", "Final"].includes(info.status)) {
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

function review_buttons(frm, info) {
	const move = async (method, values) => {
		const { problems } = await frappe.xcall(`rahparvaz.register.review.${method}`, {
			entries: [info.name],
			...values,
		});
		if (problems.length) frappe.msgprint(problems.map(frappe.utils.escape_html).join("<br>"));
		frm.reload_doc();
	};
	if (info.status === "Temporary") {
		frm.add_custom_button(__("Mark as Reviewed"), () => move("review"), __("Register"));
		return;
	}
	frm.add_custom_button(
		__("Take the Review Back"),
		() =>
			frappe.prompt(
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
				(values) => move("take_back", values),
				__("Take the Review Back"),
				__("Take the Review Back")
			),
		__("Register")
	);
}

// Why a draft would be refused when it is submitted, before anyone tries.
async function draft_notices(frm) {
	if (!frm.meta.is_submittable || !frm.doc.company || !frm.doc.posting_date) return;
	const { doctype, name } = frm.doc;
	const ask = (method, args) => frappe.xcall(method, args).catch(() => null);
	const [locked, sources] = await Promise.all([
		ask("rahparvaz.register.lock.lock_info", {
			company: frm.doc.company,
			posting_date: frm.doc.posting_date,
		}),
		doctype === "Journal Entry"
			? ask("rahparvaz.accounting.posting_sources.draft_info", { name })
			: null,
	]);
	// The form has moved on to another document meanwhile.
	if (frm.doc.name !== name) return;
	if (locked) frm.dashboard.add_comment(frappe.utils.escape_html(locked), "orange", true);
	if (sources)
		frm.dashboard.add_comment(
			sources.map(frappe.utils.escape_html).join("<br>"),
			"orange",
			true
		);
	if (!locked && !sources) return;
	frm.add_custom_button(
		__("Submit with a Reason"),
		() => rahparvaz.register.submit_with_reason({ doctype, name }),
		__("Register")
	);
}

// Also the button of the refusal itself (accounting/posting_sources.py).
rahparvaz.register.submit_with_reason = ({ doctype, name }) => {
	frappe.hide_msgprint();
	const frm = window.cur_frm;
	const open = frm && frm.doctype === doctype && frm.doc.name === name;
	if (open && frm.is_dirty()) {
		frappe.msgprint(__("Save the voucher first."));
		return;
	}
	frappe.prompt(
		{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
		async ({ reason }) => {
			await frappe.xcall("rahparvaz.register.lock.submit_with_reason", {
				doctype,
				name,
				reason,
			});
			if (open) frm.reload_doc();
		},
		__("Submit with a Reason"),
		__("Submit")
	);
};
