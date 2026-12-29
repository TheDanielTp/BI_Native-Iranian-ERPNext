// Connecting masters (customers, suppliers, cost centers ...) and Tafsili accounts, in both directions.
//
// After a new master is saved a dialog asks, per company that has a group for it, whether to connect it to a
// Tafsili account: None (remembered), New (in the default group, or another the company offers) or Existing (the
// most similar accounts first). After a new Tafsili account the mirror dialog asks whether a master belongs to it:
// None, Link an existing master, or Create a master (at once when only a name is needed, else its own form opens
// prefilled and is linked when saved). Esc or Later means "ask again later": nothing is written. The company
// decides everything; nothing here creates an account or a master by itself.
frappe.provide("rahparvaz.tafsili");

(() => {
	const T = rahparvaz.tafsili;
	// The registry's masters and every doctype a company connects, from the server (connection.boot_session).
	const MASTERS = frappe.boot.rahparvaz_tafsili_masters || [];
	const esc = (text) => frappe.utils.escape_html(text == null ? "" : String(text));
	const remembered = (key, value) => {
		try {
			if (value === undefined)
				return window.localStorage.getItem(`rahparvaz_tafsili_${key}`);
			window.localStorage.setItem(`rahparvaz_tafsili_${key}`, value);
		} catch (error) {
			return null;
		}
	};

	// --- Master to leaf ---------------------------------------------------------------------------------------

	// The dialog. `after_create` (a new master) shows it only when something is left to decide; the button always does.
	T.connect_dialog = async (doctype, name, { after_create = false } = {}) => {
		const data = await frappe.xcall("rahparvaz.tafsili.api.connection_targets", {
			doctype,
			name,
		});
		let blocks = data.blocks || [];
		if (after_create)
			blocks = blocks.filter((block) => !block.connected.length && !block.skipped);
		if (!blocks.length) return;

		const fields = [];
		blocks.forEach((block, index) => {
			const has_default = Boolean(block.default_group);
			const connected = block.connected.length
				? `<div class="text-muted small">${__("Connected to")}: ${block.connected
						.map((row) => esc(`${row.code} - ${row.title}`))
						.join("، ")}</div>`
				: "";
			fields.push(
				{ fieldtype: "Section Break", label: block.company },
				{ fieldtype: "HTML", options: connected || "<span></span>" },
				{
					fieldname: `action_${index}`,
					fieldtype: "Select",
					label: __("Tafsili account"),
					options: [
						{ value: "none", label: __("None") },
						...(block.can_create ? [{ value: "new", label: __("New") }] : []),
						{ value: "existing", label: __("Existing") },
					],
					default:
						has_default && block.can_create && !block.connected.length
							? "new"
							: "none",
				},
				{
					fieldname: `group_${index}`,
					fieldtype: "Select",
					label: __("In group"),
					options: block.groups.map((group) => ({
						value: group.name,
						label: `${group.group_code} - ${group.group_title}`,
					})),
					default: block.default_group || (block.groups[0] && block.groups[0].name),
					depends_on: `eval:doc.action_${index}=="new"`,
				},
				{
					fieldname: `title_${index}`,
					fieldtype: "Data",
					label: __("Title"),
					default: data.title,
					depends_on: `eval:doc.action_${index}=="new"`,
				},
				{
					fieldname: `leaf_${index}`,
					fieldtype: "Link",
					options: "Tafsili Leaf",
					label: __("Existing Tafsili account"),
					depends_on: `eval:doc.action_${index}=="existing"`,
					get_query: () => ({
						filters: {
							company: block.company,
							disabled: 0,
							tafsili_group: ["in", block.groups.map((group) => group.name)],
						},
					}),
				},
				{
					fieldname: `similar_${index}`,
					fieldtype: "HTML",
					options: "<span></span>",
					depends_on: `eval:doc.action_${index}=="existing"`,
				}
			);
		});

		const dialog = new frappe.ui.Dialog({
			title: __("Tafsili account for {0}", [data.title]),
			fields,
			primary_action_label: __("Save"),
			secondary_action_label: __("Later"),
			secondary_action() {
				dialog.hide();
			},
			async primary_action(values) {
				const choices = blocks.map((block, index) => ({
					company: block.company,
					action: values[`action_${index}`],
					group: values[`group_${index}`],
					title: values[`title_${index}`],
					leaf: values[`leaf_${index}`],
					confirmed: confirmed[block.company] ? 1 : 0,
				}));
				if (choices.some((choice) => choice.action === "existing" && !choice.leaf)) {
					frappe.msgprint(__("Choose the existing Tafsili account."));
					return;
				}
				const result = await frappe.xcall("rahparvaz.tafsili.api.connection_apply", {
					doctype,
					name,
					choices,
				});
				const asked = Object.entries(result).find(([, row]) => row.status === "confirm");
				if (asked) {
					// A leaf that already belongs to another master of the same kind: ask, then resend with the answer.
					frappe.confirm(asked[1].message, () => {
						confirmed[asked[0]] = true;
						dialog.get_primary_btn().trigger("click");
					});
					return;
				}
				dialog.hide();
				const made = Object.values(result).filter(
					(row) => row.status === "created" || row.status === "linked"
				).length;
				if (made)
					frappe.show_alert({
						message: __("Tafsili account saved"),
						indicator: "green",
					});
			},
		});
		const confirmed = {};
		// Similar accounts, best first: one click fills the choice.
		blocks.forEach(async (block, index) => {
			const similar = await frappe.xcall("rahparvaz.tafsili.api.connection_similar", {
				company: block.company,
				doctype,
				name,
				title: data.title,
			});
			const html = similar.length
				? `<div class="small text-muted">${__("Similar Tafsili accounts")}:</div>` +
				  similar
						.map((row) => {
							const owner = row.connected_to.length
								? ` <span class="text-muted">(${__("belongs to")} ${esc(
										row.connected_to
											.map((pair) => `${__(pair[0])} ${pair[1]}`)
											.join("، ")
								  )})</span>`
								: "";
							return `<div><a href="#" class="similar-leaf" data-index="${index}" data-leaf="${esc(
								row.leaf
							)}">${esc(row.code)} - ${esc(row.title)}</a>${owner}</div>`;
						})
						.join("")
				: "";
			$(dialog.fields_dict[`similar_${index}`].wrapper).html(html);
		});
		dialog.$wrapper.on("click", ".similar-leaf", (event) => {
			event.preventDefault();
			const { index, leaf } = event.currentTarget.dataset;
			dialog.set_value(`leaf_${index}`, leaf);
		});
		dialog.show();
	};

	// A new master with its first values. Frappe drops the fields that are not copied, among them the name of a cost
	// center, a customer or a supplier, so the values are set again on the new record or its quick-entry dialog.
	const new_master = (doctype, values) =>
		frappe.new_doc(doctype, { ...values }, (target) =>
			target.set_values ? target.set_values(values) : Object.assign(target, values)
		);

	// --- Leaf to master ---------------------------------------------------------------------------------------

	T.leaf_dialog = async (leaf_doc) => {
		const options = await frappe.xcall("rahparvaz.tafsili.api.leaf_master_options", {
			leaf: leaf_doc.name,
		});
		if (!options.length) return;
		const dialog = new frappe.ui.Dialog({
			title: __("Master for {0}", [leaf_doc.leaf_title]),
			fields: [
				{
					fieldname: "action",
					fieldtype: "Select",
					label: __("Master"),
					options: [
						{ value: "none", label: __("None") },
						{ value: "link", label: __("Link an existing master") },
						{ value: "create", label: __("Create a master") },
					],
					default: "none",
				},
				{
					fieldname: "doctype",
					fieldtype: "Select",
					label: __("Master Type"),
					options: options.map((doctype) => ({ value: doctype, label: __(doctype) })),
					default: options[0],
					depends_on: 'eval:doc.action!="none"',
				},
				{
					fieldname: "master",
					fieldtype: "Dynamic Link",
					options: "doctype",
					label: __("Master"),
					depends_on: 'eval:doc.action=="link"',
				},
				{
					fieldname: "customer_type",
					fieldtype: "Select",
					label: __("Customer Type"),
					options: ["Company", "Individual", "Partnership"],
					default: "Company",
					depends_on:
						'eval:doc.action=="create" && ["Customer","Supplier"].includes(doc.doctype)',
				},
				{
					fieldname: "open_form",
					fieldtype: "Check",
					label: __("Open the form afterwards"),
					default: remembered("open_form") === "1" ? 1 : 0,
					depends_on: 'eval:doc.action=="create"',
				},
			],
			primary_action_label: __("Save"),
			secondary_action_label: __("Later"),
			secondary_action() {
				dialog.hide();
			},
			async primary_action(values) {
				if (values.action === "link") {
					if (!values.master) return frappe.msgprint(__("Choose the master."));
					await frappe.xcall("rahparvaz.tafsili.api.leaf_link_master", {
						leaf: leaf_doc.name,
						doctype: values.doctype,
						name: values.master,
					});
					frappe.show_alert({ message: __("Master linked"), indicator: "green" });
				} else if (values.action === "create") {
					remembered("open_form", values.open_form ? "1" : "0");
					const result = await frappe.xcall("rahparvaz.tafsili.api.leaf_create_master", {
						leaf: leaf_doc.name,
						doctype: values.doctype,
						customer_type: values.customer_type,
					});
					if (result.status === "created") {
						frappe.show_alert({
							message: __("{0} {1} created and linked", [
								__(values.doctype),
								result.name,
							]),
							indicator: "green",
						});
						if (values.open_form)
							frappe.set_route("Form", values.doctype, result.name);
					} else {
						// The master needs more than a title: its own form opens prefilled and is linked when saved.
						frappe.flags.tafsili_link_leaf = {
							leaf: leaf_doc.name,
							doctype: values.doctype,
						};
						dialog.hide();
						new_master(values.doctype, result.values);
						return;
					}
				}
				dialog.hide();
				if (cur_frm && cur_frm.doctype === "Tafsili Leaf") cur_frm.reload_doc();
			},
		});
		dialog.show();
	};

	// --- Hooks on the master forms and their quick entry ------------------------------------------------------

	const after_master_saved = async (doctype, name, was_new) => {
		const pending = frappe.flags.tafsili_link_leaf;
		if (pending && pending.doctype === doctype) {
			frappe.flags.tafsili_link_leaf = null;
			await frappe.xcall("rahparvaz.tafsili.api.leaf_link_master", {
				leaf: pending.leaf,
				doctype,
				name,
			});
			frappe.show_alert({
				message: __("Master linked to the Tafsili account"),
				indicator: "green",
			});
			return;
		}
		if (was_new) T.connect_dialog(doctype, name, { after_create: true });
	};

	MASTERS.forEach((doctype) => {
		frappe.ui.form.on(doctype, {
			before_save(frm) {
				frm.__tafsili_new = frm.is_new();
			},
			after_save(frm) {
				const was_new = frm.__tafsili_new;
				frm.__tafsili_new = false;
				after_master_saved(frm.doctype, frm.doc.name, was_new);
			},
			refresh(frm) {
				if (frm.is_new()) return;
				frm.add_custom_button(
					__("Tafsili account"),
					() => T.connect_dialog(frm.doctype, frm.doc.name),
					__("Actions")
				);
			},
		});
	});

	// The quick-entry dialog (a master made from a link field or a list) does not run the form's after_save.
	const quick =
		frappe.ui.form && frappe.ui.form.QuickEntryForm && frappe.ui.form.QuickEntryForm.prototype;
	if (quick && !quick._rahparvaz_tafsili) {
		const original = quick.process_after_insert;
		quick.process_after_insert = function (r) {
			const result = original.call(this, r);
			const doc = r && r.message;
			if (doc && MASTERS.includes(doc.doctype))
				after_master_saved(doc.doctype, doc.name, true);
			if (doc && doc.doctype === "Tafsili Leaf") setTimeout(() => T.leaf_dialog(doc), 300);
			return result;
		};
		quick._rahparvaz_tafsili = true;
	}

	// --- The list filter "no Tafsili account" -------------------------------------------------------------------

	MASTERS.forEach((doctype) => {
		const settings = (frappe.listview_settings[doctype] =
			frappe.listview_settings[doctype] || {});
		const previous = settings.onload;
		settings.onload = (listview) => {
			if (previous) previous(listview);
			listview.page.add_inner_button(
				__("Without a Tafsili account"),
				async () => {
					const names = await frappe.xcall(
						"rahparvaz.tafsili.api.connection_connected_names",
						{ doctype }
					);
					listview.filter_area.remove("name");
					if (names.length) listview.filter_area.add(doctype, "name", "not in", names);
					else
						frappe.show_alert({
							message: __("Every record is connected."),
							indicator: "green",
						});
				},
				__("Menu")
			);
		};
	});
})();
