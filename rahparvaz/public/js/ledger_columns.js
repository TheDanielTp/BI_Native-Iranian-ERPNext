// Column editor for the Iranian ledger reports: a pencil icon in the empty corner
// cell of the table header (and an item in the report menu) opens a dialog where the
// user shows, hides and reorders the columns the current book allows. The choice is
// saved per user and book on the server, which also applies it, so print, PDF and
// exports follow the table.
(() => {
	"use strict";

	const API = "rahparvaz.ledger_reports.columns.";
	const TEXT = {
		title: "ویرایش ستون‌ها",
		confirm: "تایید",
		cancel: "انصراف",
		restore: "بازگشت به پیش‌فرض",
		search: "جستجو در ستون‌ها",
		select_all: "انتخاب همه",
		select_none: "برداشتن انتخاب‌ها",
		mandatory: "اجباری",
		automatic: "خودکار",
		up: "بالاتر",
		down: "پایین‌تر",
		drag: "جابه‌جایی با کشیدن",
		hint: "ستون‌های اجباری حداقل ستون‌های لازم این دفتر هستند و حذف نمی‌شوند. ستون‌های «خودکار» فقط وقتی داده دارند نمایش داده می‌شوند.",
		need_company: "ابتدا شرکت را انتخاب کنید.",
	};

	function args_for(report) {
		return {
			ledger_type: report.get_filter_value("ledger_type"),
			company: report.get_filter_value("company"),
			categorize_by: report.get_filter_value("categorize_by") || "",
		};
	}

	function item_html(column) {
		const escape = frappe.utils.escape_html;
		const badge = column.mandatory
			? `<span class="rahparvaz-col-badge">${TEXT.mandatory}</span>`
			: column.automatic
			? `<span class="rahparvaz-col-badge muted">${TEXT.automatic}</span>`
			: "";
		return `
			<li class="rahparvaz-col-item" data-field="${escape(column.fieldname)}"
				data-mandatory="${column.mandatory ? 1 : 0}" data-initial="${column.checked ? 1 : 0}"
				data-search="${escape((column.label + " " + column.group).toLowerCase())}">
				<span class="rahparvaz-col-handle" title="${TEXT.drag}">${frappe.utils.icon("drag", "sm")}</span>
				<label class="rahparvaz-col-check">
					<input type="checkbox" ${column.checked ? "checked" : ""} ${column.mandatory ? "disabled" : ""}>
					<span class="rahparvaz-col-label">${escape(column.label)}</span>
				</label>
				${badge}
				<span class="rahparvaz-col-group">${escape(column.group)}</span>
				<span class="rahparvaz-col-move">
					<button type="button" class="btn btn-xs btn-default" data-move="-1" title="${TEXT.up}">▲</button>
					<button type="button" class="btn btn-xs btn-default" data-move="1" title="${TEXT.down}">▼</button>
				</span>
			</li>`;
	}

	async function open(report) {
		const args = args_for(report);
		if (!args.company || !args.ledger_type) {
			frappe.msgprint(TEXT.need_company);
			return;
		}
		const response = await frappe.call({ method: API + "get_column_layout", args });
		const shown = new Set((report.columns || []).map((column) => column.fieldname));
		// What the table shows now wins over the stored rule, so automatic columns
		// appear ticked exactly when they are on screen.
		const columns = response.message.columns.map((column) => ({
			...column,
			checked:
				column.mandatory || (shown.size ? shown.has(column.fieldname) : column.visible),
		}));
		const initial_order = columns.map((column) => column.fieldname);

		const dialog = new frappe.ui.Dialog({
			title: TEXT.title,
			fields: [{ fieldtype: "HTML", fieldname: "editor" }],
			primary_action_label: TEXT.confirm,
			primary_action: () => save(),
			secondary_action_label: TEXT.cancel,
			secondary_action: () => dialog.hide(),
		});
		dialog.add_custom_action(TEXT.restore, () => restore(), "btn-default");
		dialog.$wrapper.addClass("rahparvaz-columns-modal");

		const wrapper = dialog.fields_dict.editor.$wrapper;
		wrapper.html(`
			<div class="rahparvaz-columns-editor">
				<p class="text-muted small">${TEXT.hint}</p>
				<div class="rahparvaz-columns-tools">
					<input type="search" class="form-control input-sm" placeholder="${TEXT.search}">
					<button type="button" class="btn btn-xs btn-default" data-all="1">${TEXT.select_all}</button>
					<button type="button" class="btn btn-xs btn-default" data-all="0">${TEXT.select_none}</button>
				</div>
				<ul class="rahparvaz-columns-list">${columns.map(item_html).join("")}</ul>
			</div>`);
		const list = wrapper.find(".rahparvaz-columns-list")[0];
		const search = wrapper.find("input[type=search]")[0];
		const items = () => [...list.querySelectorAll(".rahparvaz-col-item")];

		const sortable = new Sortable(list, {
			handle: ".rahparvaz-col-handle",
			animation: 150,
			ghostClass: "rahparvaz-col-ghost",
		});
		search.addEventListener("input", () => {
			const term = search.value.trim().toLowerCase();
			for (const item of items())
				item.hidden = Boolean(term) && !item.dataset.search.includes(term);
			// Reordering a filtered list would be ambiguous.
			sortable.option("disabled", Boolean(term));
			list.classList.toggle("is-filtered", Boolean(term));
		});
		wrapper.on("click", "[data-move]", (event) => {
			const item = event.currentTarget.closest(".rahparvaz-col-item");
			const sibling =
				Number(event.currentTarget.dataset.move) < 0
					? item.previousElementSibling
					: item.nextElementSibling;
			if (!sibling) return;
			if (Number(event.currentTarget.dataset.move) < 0) list.insertBefore(item, sibling);
			else list.insertBefore(sibling, item);
		});
		wrapper.on("click", "[data-all]", (event) => {
			const checked = event.currentTarget.dataset.all === "1";
			for (const item of items()) {
				if (item.dataset.mandatory === "1" || item.hidden) continue;
				item.querySelector("input").checked = checked;
			}
		});

		async function save() {
			const order = items().map((item) => item.dataset.field);
			const explicit = {};
			for (const item of items()) {
				if (item.dataset.mandatory === "1") continue;
				const checked = item.querySelector("input").checked;
				if (checked !== (item.dataset.initial === "1"))
					explicit[item.dataset.field] = checked;
			}
			if (order.join() === initial_order.join() && !Object.keys(explicit).length) {
				dialog.hide();
				return;
			}
			await frappe.call({
				method: API + "save_column_layout",
				args: {
					...args,
					order: JSON.stringify(order),
					explicit: JSON.stringify(explicit),
				},
			});
			dialog.hide();
			report.refresh(true);
		}

		async function restore() {
			await frappe.call({ method: API + "reset_column_layout", args });
			dialog.hide();
			report.refresh(true);
		}

		dialog.show();
	}

	function install_button(datatable, report) {
		const ensure = () => {
			datatable.__rahparvazColumnsQueued = false;
			const cell = datatable.wrapper.querySelector(".dt-cell--header-0 .dt-cell__content");
			if (!cell || cell.querySelector(".rahparvaz-columns-edit")) return;
			const button = document.createElement("button");
			button.type = "button";
			button.className = "btn btn-xs btn-link rahparvaz-columns-edit";
			button.title = TEXT.title;
			button.setAttribute("aria-label", TEXT.title);
			button.innerHTML = frappe.utils.icon("edit", "sm");
			// The corner cell belongs to the table: keep clicks away from its handlers.
			for (const type of ["mousedown", "dblclick"]) {
				button.addEventListener(type, (event) => event.stopPropagation());
			}
			button.addEventListener("click", (event) => {
				event.preventDefault();
				event.stopPropagation();
				open(report);
			});
			cell.appendChild(button);
		};
		ensure();
		if (!datatable.__rahparvazColumnsObserver) {
			// The table redraws its header when sorted, resized or refreshed.
			const observer = new MutationObserver(() => {
				if (datatable.__rahparvazColumnsQueued) return;
				datatable.__rahparvazColumnsQueued = true;
				requestAnimationFrame(ensure);
			});
			observer.observe(datatable.wrapper, { childList: true, subtree: true });
			datatable.__rahparvazColumnsObserver = observer;
		}
	}

	window.rahparvazLedgerColumns = { open, install_button };
})();
