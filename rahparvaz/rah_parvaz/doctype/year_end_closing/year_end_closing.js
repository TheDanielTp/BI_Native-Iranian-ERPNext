frappe.ui.form.on("Year End Closing", {
	refresh(frm) {
		if (frm.is_new()) return;
		const run = (step) => async () => {
			await frm.call("run_step", { step });
			frm.reload_doc();
		};
		frm.add_custom_button(__("Preview"), async () => {
			const result = await frm.call("preview");
			const r = result.message;
			frappe.msgprint({
				title: __("Year-End Preview"),
				wide: true,
				message: `<p>${__("Closing date")}: ${r.dates.closing} · ${__("Opening date")}: ${
					r.dates.opening
				}</p>
					<p>${__("Income and expense rows")}: ${r.temporary.rows} (${__("net")} ${format_currency(
					r.temporary.net
				)})</p>
					<p>${__("Balance-sheet rows")}: ${r.permanent.rows} (${__("debit")} ${format_currency(
					r.permanent.debit
				)})</p>
					<p>${__("Draft journal entries in the year")}: ${r.drafts}</p>
					${
						r.problems.length
							? `<p class="text-danger">${r.problems
									.map((p) => frappe.utils.escape_html(p))
									.join("<br>")}</p>`
							: ""
					}
					${
						r.refused.length
							? `<p class="text-danger">${__("Rows the Tafsili rules refuse")}: ${
									r.refused.length
							  }</p>`
							: ""
					}`,
			});
		});
		const next = {
			Draft: ["temporary", __("Close the Temporary Accounts")],
			"Temporary Accounts Closed": ["permanent", __("Close the Permanent Accounts")],
			"Permanent Accounts Closed": ["opening", __("Open the Next Year")],
		}[frm.doc.status];
		if (next) frm.add_custom_button(next[1], run(next[0]));
		if (frm.doc.steps && frm.doc.steps.length && frm.doc.status !== "Reversed") {
			frm.add_custom_button(__("Reverse"), () =>
				frappe.confirm(__("Cancel every voucher of this closing?"), async () => {
					await frm.call("reverse");
					frm.reload_doc();
				})
			);
		}
	},
});
