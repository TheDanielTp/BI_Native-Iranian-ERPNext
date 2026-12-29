frappe.ui.form.on("Tafsili Correction", {
	setup(frm) {
		const leaf_query = () => ({ filters: { company: frm.doc.company } });
		frm.set_query("from_leaf", leaf_query);
		frm.set_query("to_leaf", () => ({ filters: { company: frm.doc.company, disabled: 0 } }));
	},
	// An account of another company goes. One that fits stays: an account's own Merge, Move and Replace buttons open this
	// form with the account filled in, and the company field may report its value after that.
	company(frm) {
		["from_leaf", "to_leaf"].forEach(async (field) => {
			const leaf = frm.doc[field];
			if (!leaf) return;
			const { message } = await frappe.db.get_value("Tafsili Leaf", leaf, "company");
			if (frm.doc[field] === leaf && (message || {}).company !== frm.doc.company)
				frm.set_value(field, null);
		});
	},
	refresh(frm) {
		frm.preview_hint?.remove(); // the first save refreshes the form twice
		if (frm.doc.docstatus === 0 && !frm.is_new()) {
			frm.add_custom_button(__("Preview postings"), () => {
				if (!frm.is_dirty()) return preview(frm);
				// Not awaited: Frappe's save never settles when a mandatory field is empty, and the button would spin.
				frm.save("Save", (r) => {
					if (!r.exc) preview(frm);
				});
			});
			frm.preview_hint = frm.dashboard.set_headline(
				frm.doc.line_count
					? __(
							"{0} postings listed, {1} blocked. Untick the ones to leave alone, then submit.",
							[frm.doc.line_count, frm.doc.blocked_count || 0]
					  )
					: __("Preview the postings this correction would change.")
			);
		}
		render_tie_out(frm);
	},
});

async function preview(frm) {
	await frm.call({ doc: frm.doc, method: "build_preview", freeze: true });
	frm.reload_doc();
}

// The tie-out: for every account and layer, what each Tafsili account carried before and after.
function render_tie_out(frm) {
	if (!frm.doc.tie_out) return;
	let data;
	try {
		data = JSON.parse(frm.doc.tie_out);
	} catch (error) {
		return;
	}
	const rows = (figures) => Object.entries(figures || {});
	const texts = (frm.doc.__onload && frm.doc.__onload.leaf_texts) || {};
	const table = (title, figures) =>
		figures && Object.keys(figures).length
			? `<h6>${title}</h6><table class="table table-bordered table-sm"><thead><tr><th>${__(
					"Account"
			  )}</th><th>${__("Tafsili Layer")}</th><th>${__("Tafsili Account")}</th><th>${__(
					"Debit"
			  )}</th><th>${__("Credit")}</th></tr></thead><tbody>` +
			  rows(figures)
					.map(([key, [debit, credit]]) => {
						const [account, layer, leaf] = key.split("|");
						return `<tr><td>${frappe.utils.escape_html(
							account
						)}</td><td>${layer}</td><td>${frappe.utils.escape_html(
							texts[leaf] || leaf
						)}</td><td>${format_currency(debit)}</td><td>${format_currency(
							credit
						)}</td></tr>`;
					})
					.join("") +
			  "</tbody></table>"
			: "";
	frm.dashboard.add_section(
		table(__("Before"), data.before) + table(__("After"), data.after),
		__("Tie-out")
	);
}
