// Tafsili layer editor of the Account form.
//
// An account has layers; a layer is mandatory or optional and takes one or more Tafsili groups;
// each group is allowed as a whole, or only some of its leaves, or all but some. The three tables
// that store this are hidden on the form: this dialog is how they are edited. Layer numbers are
// kept as they are (postings are stored by layer), and a new layer takes the first free number.
frappe.provide("rahparvaz.tafsili.editor");

(() => {
	const SCOPES = [
		["All Leaves", __("All leaves")],
		["Only Selected", __("Only selected leaves")],
		["All Except Selected", __("All leaves except the selected")],
	];

	const read_state = (frm) => {
		const layers = {};
		(frm.doc.tafsili_layers || []).forEach((row) => {
			layers[row.layer_number] = { layer: row.layer_number, mandatory: row.mandatory ? 1 : 0, targets: [] };
		});
		(frm.doc.tafsili_targets || []).forEach((row) => {
			if (layers[row.layer_number]) {
				layers[row.layer_number].targets.push({ group: row.tafsili_group, scope: row.leaf_scope, leaves: new Set() });
			}
		});
		(frm.doc.tafsili_leaves || []).forEach((row) => {
			const layer = layers[row.layer_number];
			const target = layer && layer.targets.find((item) => item.group === row.tafsili_group);
			if (target) target.leaves.add(row.tafsili_leaf);
		});
		return Object.values(layers).sort((a, b) => a.layer - b.layer);
	};

	const write_state = (frm, layers) => {
		frm.clear_table("tafsili_layers");
		frm.clear_table("tafsili_targets");
		frm.clear_table("tafsili_leaves");
		layers.forEach((layer) => {
			frm.add_child("tafsili_layers", { layer_number: layer.layer, mandatory: layer.mandatory });
			layer.targets.forEach((target) => {
				frm.add_child("tafsili_targets", { layer_number: layer.layer, tafsili_group: target.group, leaf_scope: target.scope });
				if (target.scope !== "All Leaves") {
					target.leaves.forEach((leaf) =>
						frm.add_child("tafsili_leaves", { layer_number: layer.layer, tafsili_group: target.group, tafsili_leaf: leaf })
					);
				}
			});
		});
		["tafsili_layers", "tafsili_targets", "tafsili_leaves"].forEach((table) => frm.refresh_field(table));
		frm.dirty();
	};

	// The checklist of one group's leaves, with search, select-all-matching and a count.
	const choose_leaves = (company, target, group_label, done) => {
		const selected = new Set(target.leaves);
		let query = "";
		let loaded = 0;
		let total = 0;
		const dialog = new frappe.ui.Dialog({
			title: `${__("Tafsili accounts")} — ${group_label}`,
			size: "large",
			fields: [
				{ fieldname: "search", fieldtype: "Data", label: __("Search code or title") },
				{ fieldname: "summary", fieldtype: "HTML" },
				{ fieldname: "list", fieldtype: "HTML" },
			],
			primary_action_label: __("Apply"),
			primary_action() {
				target.leaves = selected;
				dialog.hide();
				done();
			},
		});
		const list = () => $(dialog.fields_dict.list.wrapper);
		const summary = () => {
			$(dialog.fields_dict.summary.wrapper).html(
				`<div class="text-muted small">${__("{0} selected; {1} match the search", [selected.size, total])}
				<a class="select-matching" href="#">${__("Select all matching")}</a> ·
				<a class="clear-selection" href="#">${__("Clear selection")}</a></div>`
			);
		};
		const draw = (rows, append) => {
			const html = rows
				.map(
					(row) => `<div class="checkbox"><label><input type="checkbox" data-leaf="${frappe.utils.escape_html(row.name)}"
						${selected.has(row.name) ? "checked" : ""}> <b>${frappe.utils.escape_html(row.leaf_code)}</b>
						${frappe.utils.escape_html(row.leaf_title)}</label></div>`
				)
				.join("");
			if (append) list().find(".leaf-rows").append(html);
			else list().html(`<div class="leaf-rows" style="max-height:340px;overflow:auto">${html}</div><a class="more" href="#"></a>`);
			list().find(".more").text(loaded < total ? __("Show more") : "");
		};
		const load = async (append) => {
			if (!append) loaded = 0;
			const result = await frappe.xcall("rahparvaz.tafsili.api.search_group_leaves", {
				company, group: target.group, txt: query, start: loaded, page_len: 50,
			});
			total = result.total;
			loaded += result.rows.length;
			draw(result.rows, append);
			summary();
		};
		dialog.fields_dict.search.$input.on("input", frappe.utils.debounce(() => {
			query = dialog.get_value("search") || "";
			load(false);
		}, 300));
		dialog.$wrapper.on("change", "input[data-leaf]", (event) => {
			const leaf = event.target.dataset.leaf;
			if (event.target.checked) selected.add(leaf);
			else selected.delete(leaf);
			summary();
		});
		dialog.$wrapper.on("click", ".more", (event) => {
			event.preventDefault();
			load(true);
		});
		dialog.$wrapper.on("click", ".select-matching", async (event) => {
			event.preventDefault();
			const names = await frappe.xcall("rahparvaz.tafsili.api.match_group_leaves", { company, group: target.group, txt: query });
			names.forEach((name) => selected.add(name));
			list().find("input[data-leaf]").prop("checked", true);
			summary();
		});
		dialog.$wrapper.on("click", ".clear-selection", (event) => {
			event.preventDefault();
			selected.clear();
			list().find("input[data-leaf]").prop("checked", false);
			summary();
		});
		dialog.show();
		load(false);
	};

	const open_editor = async (frm) => {
		if (!frm.doc.company) {
			frappe.msgprint(__("Select the company first."));
			return;
		}
		const groups = await frappe.xcall("rahparvaz.tafsili.api.get_editor_groups", { company: frm.doc.company });
		const label_of = (name) => {
			const group = groups.find((item) => item.name === name);
			return group ? `${group.group_code} — ${group.group_title}` : name;
		};
		const max_layers = (await frappe.db.get_single_value("Tafsili Settings", "max_layers")) || 4;
		let layers = read_state(frm);

		const dialog = new frappe.ui.Dialog({
			title: __("Tafsili layers of {0}", [frm.doc.name || frm.doc.account_name]),
			size: "extra-large",
			fields: [{ fieldname: "body", fieldtype: "HTML" }],
			primary_action_label: __("Apply"),
			primary_action() {
				write_state(frm, layers);
				dialog.hide();
			},
		});
		const render = () => {
			const used_groups = new Set(layers.flatMap((layer) => layer.targets.map((target) => target.group)));
			const cards = layers
				.map((layer, layer_index) => {
					const targets = layer.targets
						.map((target, target_index) => {
							const options = groups
								.filter((group) => group.name === target.group || !used_groups.has(group.name))
								.map((group) => `<option value="${frappe.utils.escape_html(group.name)}" ${group.name === target.group ? "selected" : ""}>
									${frappe.utils.escape_html(group.group_code)} — ${frappe.utils.escape_html(group.group_title)} (${group.leaf_count})</option>`)
								.join("");
							const scopes = SCOPES.map(([value, text]) => `<option value="${value}" ${value === target.scope ? "selected" : ""}>${text}</option>`).join("");
							const choose = target.scope === "All Leaves"
								? ""
								: `<a href="#" class="choose" data-layer="${layer_index}" data-target="${target_index}">${__("Choose accounts")} (${target.leaves.size})</a>`;
							return `<div class="form-inline" style="gap:8px;margin:4px 0">
								<select class="form-control input-sm group" data-layer="${layer_index}" data-target="${target_index}">${options}</select>
								<select class="form-control input-sm scope" data-layer="${layer_index}" data-target="${target_index}">${scopes}</select>
								${choose}
								<a href="#" class="remove-target text-danger" data-layer="${layer_index}" data-target="${target_index}">&times;</a></div>`;
						})
						.join("");
					return `<div class="frappe-card" style="padding:10px;margin-bottom:10px">
						<div style="display:flex;justify-content:space-between;align-items:center">
							<b>${__("Layer {0}", [layer.layer])}</b>
							<label class="checkbox" style="margin:0"><input type="checkbox" class="mandatory" data-layer="${layer_index}" ${layer.mandatory ? "checked" : ""}> ${__("Mandatory")}</label>
							<a href="#" class="remove-layer text-danger" data-layer="${layer_index}">${__("Remove layer")}</a>
						</div>
						${targets}
						<a href="#" class="add-target" data-layer="${layer_index}">+ ${__("Add Tafsili group")}</a></div>`;
				})
				.join("");
			const can_add = layers.length < max_layers;
			$(dialog.fields_dict.body.wrapper).html(
				`${cards || `<p class="text-muted">${__("No layers: postings to this account carry no Tafsili.")}</p>`}
				${can_add ? `<a href="#" class="add-layer">+ ${__("Add layer")}</a>` : ""}`
			);
		};
		const first_free = () => {
			const taken = new Set(layers.map((layer) => layer.layer));
			for (let number = 1; number <= max_layers; number++) if (!taken.has(number)) return number;
			return null;
		};
		const pick = (event) => {
			event.preventDefault();
			const data = event.currentTarget.dataset;
			return [layers[data.layer], layers[data.layer] && layers[data.layer].targets[data.target]];
		};
		const first_unused_group = () => groups.find((group) => !layers.some((layer) => layer.targets.some((target) => target.group === group.name)));

		const $body = $(dialog.fields_dict.body.wrapper);
		$body.on("click", ".add-layer", (event) => {
			event.preventDefault();
			const group = first_unused_group();
			if (!group) return frappe.msgprint(__("Every Tafsili group is already used by this account."));
			layers.push({ layer: first_free(), mandatory: 0, targets: [{ group: group.name, scope: "All Leaves", leaves: new Set() }] });
			layers.sort((a, b) => a.layer - b.layer);
			render();
		});
		$body.on("click", ".add-target", (event) => {
			const [layer] = pick(event);
			const group = first_unused_group();
			if (!group) return frappe.msgprint(__("Every Tafsili group is already used by this account."));
			layer.targets.push({ group: group.name, scope: "All Leaves", leaves: new Set() });
			render();
		});
		$body.on("click", ".remove-target", (event) => {
			const [layer, target] = pick(event);
			layer.targets.splice(layer.targets.indexOf(target), 1);
			render();
		});
		$body.on("click", ".remove-layer", (event) => {
			const [layer] = pick(event);
			layers.splice(layers.indexOf(layer), 1);
			render();
		});
		$body.on("change", ".mandatory", (event) => {
			layers[event.currentTarget.dataset.layer].mandatory = event.currentTarget.checked ? 1 : 0;
		});
		$body.on("change", ".group", (event) => {
			const [, target] = pick(event);
			target.group = event.currentTarget.value;
			target.leaves = new Set();
			render();
		});
		$body.on("change", ".scope", (event) => {
			const [, target] = pick(event);
			target.scope = event.currentTarget.value;
			if (target.scope === "All Leaves") target.leaves = new Set();
			render();
		});
		$body.on("click", ".choose", (event) => {
			const [, target] = pick(event);
			choose_leaves(frm.doc.company, target, label_of(target.group), render);
		});
		render();
		dialog.show();
	};

	frappe.ui.form.on("Account", {
		refresh(frm) {
			if (frm.doc.is_group || frm.is_new()) return;
			frm.add_custom_button(__("Tafsili layers"), () => open_editor(frm));
		},
		after_save() {
			rahparvaz.tafsili.forget_layers && rahparvaz.tafsili.forget_layers();
		},
	});
})();
