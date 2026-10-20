// Company form: opening balances from an Excel sheet (account, Tafsili accounts by code, party, debit, credit).
frappe.ui.form.on("Company", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Opening balances from Excel"), () => open_opening_dialog(frm), __("Tafsili"));
	},
});

function open_opening_dialog(frm) {
	const esc = (text) => frappe.utils.escape_html(text == null ? "" : String(text));
	const dialog = new frappe.ui.Dialog({
		title: __("Opening balances from Excel"),
		size: "large",
		fields: [
			{ fieldname: "template", fieldtype: "Button", label: __("Download the sheet to fill"), click: () =>
				window.open(`/api/method/rahparvaz.tafsili.api.opening_template?company=${encodeURIComponent(frm.doc.name)}`) },
			{ fieldname: "file", fieldtype: "Attach", label: __("Excel file (.xlsx)"), reqd: 1 },
			{ fieldname: "posting_date", fieldtype: "Date", label: __("Opening date"), reqd: 1, default: frappe.datetime.get_today() },
			{
				fieldname: "temp_account", fieldtype: "Link", options: "Account", label: __("Temporary opening account"),
				get_query: () => ({ filters: { company: frm.doc.name, is_group: 0 } }),
			},
			{ fieldname: "result", fieldtype: "HTML", options: "<span></span>" },
		],
		primary_action_label: __("Check the file"),
		primary_action: (values) => run(values, 1),
	});
	frappe.xcall("rahparvaz.tafsili.api.opening_temporary_account", { company: frm.doc.name }).then((account) => {
		if (account && !dialog.get_value("temp_account")) dialog.set_value("temp_account", account);
	});
	const run = async (values, dry_run) => {
		const result = await frappe.xcall("rahparvaz.tafsili.api.opening_import", {
			company: frm.doc.name, file_url: values.file, posting_date: values.posting_date, temp_account: values.temp_account || "", dry_run,
		});
		const errors = result.errors || [];
		let html = `<p>${dry_run ? __("Nothing is saved yet.") : __("Saved.")} ${__("Rows")}: ${result.rows} · ${__("Debit")}: ${format_currency(result.debit)} · ${__("Credit")}: ${format_currency(result.credit)}</p>`;
		if (errors.length) {
			html += `<div style="max-height:320px;overflow:auto"><table class="table table-bordered table-sm"><thead><tr><th>#</th><th>${__("Message")}</th></tr></thead><tbody>` +
				errors.map((row) => `<tr class="text-danger"><td>${esc(row.row)}</td><td>${esc(row.message)}</td></tr>`).join("") + "</tbody></table></div>";
		} else if (!dry_run) {
			html += `<p>${(result.vouchers || []).map((name) => `<a href="/app/journal-entry/${encodeURIComponent(name)}">${esc(name)}</a>`).join(" · ")}</p>`;
		} else {
			html += `<p class="text-success">${__("The sheet is complete and balanced.")} ${__("{0} Journal Entries will be made.", [result.entries])}</p>`;
		}
		$(dialog.fields_dict.result.wrapper).html(html);
		if (dry_run && !errors.length) dialog.set_primary_action(__("Post the opening balances"), () => run(dialog.get_values(), 0));
		else if (!dry_run) dialog.set_primary_action(__("Close"), () => dialog.hide());
	};
	dialog.show();
}
