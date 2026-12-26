// Cheque: the steps of its life are buttons, as the server offers them for its status (STEPS in rahparvaz/cheque/__init__.py;
// see docs/cheque_design.md).
frappe.ui.form.on("Cheque", {
	setup(frm) {
		frm.set_query("own_bank_account", () => ({
			filters: { company: frm.doc.company, is_company_account: 1 },
		}));
	},
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;
		const steps = (frm.doc.__onload && frm.doc.__onload.steps) || [];
		steps.forEach((step) =>
			frm.add_custom_button(__(step.label), () => ask(frm, step), __("Step"))
		);
		frm.add_custom_button(
			__("Undo Last Step"),
			() =>
				frappe.confirm(
					__(
						"Undo the last step? Its voucher, if it has one, is cancelled and the cheque goes back."
					),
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
			"In Legal Action": "red",
			"Written Off": "darkgrey",
			Endorsed: "purple",
			"Given Back": "gray",
			Issued: "blue",
			Cleared: "green",
			Cancelled: "red",
		}[status] || "gray"
	);
}

function ask(frm, step) {
	const fields = [...step_fields(frm, step.step)];
	if (step.posts) {
		fields.unshift({
			fieldname: "posting_date",
			fieldtype: "Date",
			label: __("Date"),
			reqd: 1,
			default: frappe.datetime.get_today(),
		});
	}
	fields.push({ fieldname: "note", fieldtype: "Small Text", label: __("Note") });
	frappe.prompt(
		fields,
		async (values) => {
			// An emptied date is not in the values: it says the agreement date is removed.
			if (step.step === "change_dates") values.agreement_date = values.agreement_date || "";
			const result = await frm.call("run_step", { step: step.step, ...values });
			const voucher = result.message.voucher;
			frappe.show_alert({
				message: voucher
					? __("{0} posted", [voucher])
					: __("Done; no voucher was needed."),
				indicator: "green",
			});
			frm.reload_doc();
		},
		__(step.label),
		step.posts ? __("Post Voucher") : __("Save")
	);
}

function step_fields(frm, step) {
	const becomes = (value) => ({
		fieldname: "becomes",
		fieldtype: "HTML",
		options: `<p>${__("The cheque becomes {0}.", [`<b>${__(value)}</b>`])}</p>`,
	});
	switch (step) {
		case "deposit":
		case "collect":
		case "clear":
			return [
				{
					fieldname: "bank_account",
					fieldtype: "Link",
					options: "Bank Account",
					label: __("Company Bank Account"),
					reqd: 1,
					default: frm.doc.own_bank_account,
					get_query: () => ({
						filters: { company: frm.doc.company, is_company_account: 1 },
					}),
				},
			];
		case "endorse":
			return [
				{
					fieldname: "party",
					fieldtype: "Link",
					options: "Supplier",
					label: __("Endorsed To"),
					reqd: 1,
				},
			];
		case "legal_action":
			return [
				{
					fieldname: "legal_route",
					fieldtype: "Select",
					label: __("Legal Route"),
					options: frappe.meta.get_docfield("Cheque", "legal_route").options,
				},
			];
		case "change_term":
			return [becomes(frm.doc.term === "Long-Term" ? "Short-Term" : "Long-Term")];
		case "change_nature":
			return [becomes(frm.doc.nature === "Guarantee" ? "Normal" : "Guarantee")];
		case "change_dates":
			return [
				{
					fieldname: "due_date",
					fieldtype: "Date",
					label: __("Due Date"),
					reqd: 1,
					default: frm.doc.due_date,
				},
				{
					fieldname: "agreement_date",
					fieldtype: "Date",
					label: __("Agreement Date"),
					default: frm.doc.agreement_date,
				},
			];
		default:
			return [];
	}
}
