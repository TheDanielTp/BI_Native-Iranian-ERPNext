// Cheque: the steps of its life are buttons; each posts one voucher (see docs/design/cheque_design.md).
const CHEQUE_STEPS = {
	Received: {
		"In Hand": ["deposit", "endorse", "give_back"],
		"In Collection": ["collect", "bounce"],
		Returned: ["deposit", "endorse", "give_back"],
	},
	Issued: { Issued: ["clear", "return_issued"] },
};
const CHEQUE_LABELS = {
	deposit: __("Hand to Bank"),
	collect: __("Collected"),
	bounce: __("Bounced"),
	endorse: __("Endorse"),
	give_back: __("Give Back to Drawer"),
	clear: __("Cleared by Bank"),
	return_issued: __("Returned Unpaid"),
};

frappe.ui.form.on("Cheque", {
	setup(frm) {
		frm.set_query("own_bank_account", () => ({
			filters: { company: frm.doc.company, is_company_account: 1 },
		}));
	},
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;
		const steps = (CHEQUE_STEPS[frm.doc.cheque_type] || {})[frm.doc.status] || [];
		steps.forEach((step) =>
			frm.add_custom_button(CHEQUE_LABELS[step], () => ask(frm, step), __("Step"))
		);
		frm.add_custom_button(
			__("Undo Last Step"),
			() =>
				frappe.confirm(
					__("Cancel the voucher of the last step and put the cheque back?"),
					async () => {
						await frm.call("undo_last_step");
						frm.reload_doc();
					}
				),
			__("Step")
		);
		frm.page.set_indicator(__(frm.doc.status), indicator(frm.doc.status));
	},
	cheque_type(frm) {
		frm.set_value("party_type", frm.doc.cheque_type === "Issued" ? "Supplier" : "Customer");
	},
});

function indicator(status) {
	return (
		{
			"In Hand": "blue",
			"In Collection": "orange",
			Collected: "green",
			Returned: "red",
			Endorsed: "purple",
			"Given Back": "gray",
			Issued: "blue",
			Cleared: "green",
			Cancelled: "red",
		}[status] || "gray"
	);
}

function ask(frm, step) {
	const needs_bank = ["deposit", "collect", "clear"].includes(step);
	const fields = [
		{
			fieldname: "posting_date",
			fieldtype: "Date",
			label: __("Date"),
			reqd: 1,
			default: frappe.datetime.get_today(),
		},
	];
	if (needs_bank) {
		fields.push({
			fieldname: "bank_account",
			fieldtype: "Link",
			options: "Bank Account",
			label: __("Company Bank Account"),
			reqd: 1,
			default: frm.doc.own_bank_account,
			get_query: () => ({ filters: { company: frm.doc.company, is_company_account: 1 } }),
		});
	}
	if (step === "endorse") {
		fields.push({
			fieldname: "party",
			fieldtype: "Link",
			options: "Supplier",
			label: __("Endorsed To"),
			reqd: 1,
		});
	}
	fields.push({ fieldname: "note", fieldtype: "Small Text", label: __("Note") });
	frappe.prompt(
		fields,
		async (values) => {
			const result = await frm.call("run_step", { step, ...values });
			frappe.show_alert({
				message: __("{0} posted", [result.message.voucher]),
				indicator: "green",
			});
			frm.reload_doc();
		},
		CHEQUE_LABELS[step],
		__("Post")
	);
}
