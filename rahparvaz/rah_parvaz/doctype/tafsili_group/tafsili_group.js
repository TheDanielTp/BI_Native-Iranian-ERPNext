frappe.ui.form.on("Tafsili Group", {
	setup(frm) {
		frm.set_query("tafsili_type", () => ({ filters: { disabled: 0 } }));
	},
	refresh(frm) {
		if (frm.is_new() || frm.doc.disabled || !(frm.doc.masters || []).length) return;
		frm.add_custom_button(__("Connect masters"), () => open_bulk_dialog(frm), __("Actions"));
		frm.add_custom_button(
			__("Export accounts (Excel)"),
			() => export_accounts(frm),
			__("Actions")
		);
		frm.add_custom_button(
			__("Import accounts (Excel)"),
			() => open_import_dialog(frm),
			__("Actions")
		);
	},
	// A new group starts with the connectable masters of its type (a template: nothing forces them later).
	async tafsili_type(frm) {
		if (!frm.is_new() || !frm.doc.tafsili_type || (frm.doc.masters || []).length) return;
		const rows = await frappe.xcall("rahparvaz.tafsili.api.type_masters", {
			tafsili_type: frm.doc.tafsili_type,
			company: frm.doc.company,
		});
		rows.forEach((row) => frm.add_child("masters", row));
		frm.refresh_field("masters");
	},
});

// The bulk tools of a group: connect every master that has no account here, link by title, make masters from accounts.
// Nothing runs until the person starts it; the work is done in the background and recorded in a Tafsili Bulk Run.
function open_bulk_dialog(frm) {
	const doctypes = (frm.doc.masters || []).map((row) => row.master_doctype);
	const esc = (text) => frappe.utils.escape_html(text == null ? "" : String(text));
	let pairs = [];
	const args = (values) => ({
		company: frm.doc.company,
		doctype: values.master_doctype,
		group: frm.doc.name,
	});

	const dialog = new frappe.ui.Dialog({
		title: __("Connect masters to {0}", [frm.doc.group_title]),
		size: "large",
		fields: [
			{
				fieldname: "master_doctype",
				fieldtype: "Select",
				label: __("Master Type"),
				options: doctypes,
				default: doctypes[0],
				reqd: 1,
			},
			{
				fieldname: "tool",
				fieldtype: "Select",
				label: __("Tool"),
				options: [
					{
						value: "connect",
						label: __("Connect every master that has no Tafsili account here"),
					},
					{ value: "link", label: __("Link by title: propose pairs to confirm") },
					{
						value: "create",
						label: __("Create masters from the Tafsili accounts of this group"),
					},
				],
				default: "connect",
			},
			{ fieldname: "preview", fieldtype: "HTML", options: "<span></span>" },
		],
		primary_action_label: __("Start"),
		async primary_action(values) {
			if (values.tool === "connect") {
				const run = await frappe.xcall(
					"rahparvaz.tafsili.api.bulk_start_connect",
					args(values)
				);
				dialog.hide();
				frappe.set_route("Form", "Tafsili Bulk Run", run);
			} else if (values.tool === "create") {
				const run = await frappe.xcall(
					"rahparvaz.tafsili.api.bulk_start_create_masters",
					args(values)
				);
				dialog.hide();
				frappe.set_route("Form", "Tafsili Bulk Run", run);
			} else {
				const chosen = [...dialog.$wrapper.find("input.pair:checked")].map(
					(input) => pairs[Number(input.dataset.index)]
				);
				if (!chosen.length) return frappe.msgprint(__("Select the pairs to link."));
				const result = await frappe.xcall("rahparvaz.tafsili.api.bulk_apply_pairs", {
					...args(values),
					pairs: chosen,
				});
				dialog.hide();
				frappe.show_alert({
					message: __("{0} linked", [result.linked]),
					indicator: result.failed.length ? "orange" : "green",
				});
			}
		},
	});

	const show = (html) => $(dialog.fields_dict.preview.wrapper).html(html);
	const refresh_preview = async () => {
		const values = dialog.get_values(true) || {};
		if (!values.master_doctype) return;
		dialog.get_primary_btn().prop("disabled", true);
		if (values.tool === "connect") {
			const data = await frappe.xcall("rahparvaz.tafsili.api.bulk_preview", args(values));
			show(
				`<p>${__("{0} {1} records have no Tafsili account in this group.", [
					data.count,
					__(values.master_doctype),
				])}</p>` +
					data.sample
						.map((row) => `<div class="text-muted small">${esc(row.title)}</div>`)
						.join("")
			);
			dialog.get_primary_btn().prop("disabled", !data.count);
		} else if (values.tool === "link") {
			pairs = await frappe.xcall("rahparvaz.tafsili.api.bulk_propose_pairs", args(values));
			show(
				pairs.length
					? `<div class="small text-muted">${__(
							"Same title after normalisation; a title shared by two accounts is left out."
					  )}</div>` +
							pairs
								.map(
									(
										pair,
										index
									) => `<div class="checkbox"><label><input type="checkbox" class="pair" data-index="${index}" checked>
								${esc(pair.leaf_title)} &harr; ${esc(pair.master_title)}</label></div>`
								)
								.join("")
					: `<p class="text-muted">${__("No pairs found.")}</p>`
			);
			dialog.get_primary_btn().prop("disabled", !pairs.length);
		} else {
			show(
				`<p class="text-muted">${__(
					"A master is made at once when only a title is needed; the others are listed for you to create one at a time."
				)}</p>`
			);
			dialog.get_primary_btn().prop("disabled", false);
		}
	};
	dialog.fields_dict.master_doctype.df.onchange = refresh_preview;
	dialog.fields_dict.tool.df.onchange = refresh_preview;
	dialog.show();
	refresh_preview();
}

// Excel by code: one row per account (group code, code as text, title, disabled, connected masters).
function export_accounts(frm) {
	window.open(
		`/api/method/rahparvaz.tafsili.api.excel_export?company=${encodeURIComponent(
			frm.doc.company
		)}&group=${encodeURIComponent(frm.doc.name)}`
	);
}

function open_import_dialog(frm) {
	const esc = (text) => frappe.utils.escape_html(text == null ? "" : String(text));
	const dialog = new frappe.ui.Dialog({
		title: __("Import accounts from Excel"),
		size: "large",
		fields: [
			{ fieldname: "file", fieldtype: "Attach", label: __("Excel file (.xlsx)"), reqd: 1 },
			{ fieldname: "result", fieldtype: "HTML", options: "<span></span>" },
		],
		primary_action_label: __("Check the file"),
		primary_action: (values) => run(values.file, 1),
	});
	const run = async (file, dry_run) => {
		const result = await frappe.xcall("rahparvaz.tafsili.api.excel_import", {
			company: frm.doc.company,
			file_url: file,
			dry_run,
		});
		const totals = Object.entries(result.totals || {})
			.map(([status, count]) => `${esc(__(status))}: ${count}`)
			.join(" · ");
		$(dialog.fields_dict.result.wrapper).html(
			`<p>${dry_run ? __("Nothing is saved yet.") : __("Saved.")} ${totals}</p>` +
				`<div style="max-height:320px;overflow:auto"><table class="table table-bordered table-sm"><thead><tr>
				<th>#</th><th>${__("Status")}</th><th>${__("Tafsili Account")}</th><th>${__("Title")}</th><th>${__(
					"Message"
				)}</th></tr></thead><tbody>` +
				result.rows
					.map(
						(row) => `<tr class="${row.status === "error" ? "text-danger" : ""}"><td>${
							row.row
						}</td><td>${esc(__(row.status))}</td>
						<td>${esc(row.code)}</td><td>${esc(row.title)}</td><td>${esc(
							row.message || row.changed
						)}</td></tr>`
					)
					.join("") +
				"</tbody></table></div>"
		);
		if (dry_run) dialog.set_primary_action(__("Apply"), () => run(file, 0));
		else {
			dialog.set_primary_action(__("Close"), () => dialog.hide());
			frm.reload_doc();
		}
	};
	dialog.show();
}
