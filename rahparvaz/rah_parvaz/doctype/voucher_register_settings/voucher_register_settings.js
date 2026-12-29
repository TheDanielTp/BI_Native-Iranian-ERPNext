frappe.ui.form.on("Voucher Register Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Number the Existing Vouchers"), () => {
			frappe.confirm(
				__(
					"Every posting voucher without a document number is numbered once per company and fiscal year, in the order of its posting date and creation. This turns the register on."
				),
				async () => {
					const result = await frappe.xcall(
						"rahparvaz.register.backfill.number_existing_vouchers"
					);
					const lines = Object.entries(result).map(
						([company, row]) => `${frappe.utils.escape_html(company)}: ${row.numbered}`
					);
					frappe.msgprint(lines.join("<br>") || __("Nothing to number."));
					frm.reload_doc();
				}
			);
		});
		const ask = (title, fields, method, done) =>
			frappe.prompt(
				fields,
				async (values) => {
					const result = await frappe.xcall(method, values);
					frappe.msgprint(
						typeof result === "object" ? JSON.stringify(result) : String(result)
					);
					if (done) done(result);
				},
				title
			);
		const scope = [
			{
				fieldname: "company",
				fieldtype: "Link",
				options: "Company",
				label: __("Company"),
				reqd: 1,
				default: frappe.defaults.get_user_default("Company"),
			},
			{
				fieldname: "fiscal_year",
				fieldtype: "Link",
				options: "Fiscal Year",
				label: __("Fiscal Year"),
				reqd: 1,
			},
		];
		frm.add_custom_button(
			__("Make Permanent"),
			() =>
				ask(
					__("Make documents permanent up to a date"),
					[
						...scope,
						{
							fieldname: "up_to_date",
							fieldtype: "Date",
							label: __("Up to Date"),
							reqd: 1,
						},
					],
					"rahparvaz.register.status.make_permanent"
				),
			__("Period")
		);
		frm.add_custom_button(
			__("Close the Fiscal Year"),
			() =>
				ask(
					__("Make every document of the year final"),
					scope,
					"rahparvaz.register.status.make_final"
				),
			__("Period")
		);
		frm.add_custom_button(
			__("Reopen"),
			() =>
				ask(
					__("Move documents back"),
					[
						...scope,
						{
							fieldname: "to_status",
							fieldtype: "Select",
							options: ["Temporary", "Reviewed", "Permanent"],
							label: __("To"),
							reqd: 1,
							default: "Permanent",
							description: __(
								"Reviewed: as they were before they became permanent. The ones that nobody had reviewed become temporary."
							),
						},
						{ fieldname: "from_number", fieldtype: "Int", label: __("From Number") },
						{ fieldname: "to_number", fieldtype: "Int", label: __("To Number") },
						{
							fieldname: "reason",
							fieldtype: "Small Text",
							label: __("Reason"),
							reqd: 1,
						},
					],
					"rahparvaz.register.status.reopen"
				),
			__("Period")
		);
		frm.add_custom_button(
			__("Renumber"),
			async () => {
				frappe.prompt(
					scope,
					async ({ company, fiscal_year }) => {
						const preview = await frappe.xcall("rahparvaz.register.renumber.preview", {
							company,
							fiscal_year,
						});
						if (!preview.changed)
							return frappe.msgprint(
								__("The temporary documents already follow the posting dates.")
							);
						frappe.prompt(
							{
								fieldname: "reason",
								fieldtype: "Small Text",
								label: __("Reason"),
								reqd: 1,
								description: __("{0} documents will change number.", [
									preview.changed,
								]),
							},
							async ({ reason }) => {
								const count = await frappe.xcall(
									"rahparvaz.register.renumber.apply",
									{ company, fiscal_year, reason }
								);
								frappe.msgprint(__("{0} documents renumbered.", [count]));
							},
							__("Renumber the temporary documents")
						);
					},
					__("Renumber by posting date")
				);
			},
			__("Period")
		);
	},
});
