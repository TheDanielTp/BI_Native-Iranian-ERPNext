// The review of posted documents (register/review.py): the open documents of a company on one side, the one in hand with its
// rows on the other. A reviewer marks it as reviewed and the next one that waits opens, or ticks several and moves them together.
frappe.provide("rahparvaz.voucher_review");

// The document that still waits for a review after the current one, or before it when none is left after it.
rahparvaz.voucher_review.next_waiting = (rows, current) => {
	const at = rows.findIndex((row) => row.name === current);
	const waiting = (row) => row.status === "Temporary" && row.name !== current;
	return (
		rows.slice(at + 1).find(waiting) || rows.slice(0, Math.max(at, 0)).find(waiting) || null
	);
};

rahparvaz.voucher_review.Screen = class {
	constructor(wrapper) {
		this.page = frappe.ui.make_app_page({
			parent: wrapper,
			title: __("Voucher Review"),
			single_column: true,
		});
		this.rows = [];
		this.ticked = new Set();
		this.make_filters();
		this.body = $(`<div class="voucher-review">
			<div class="vr-list">
				<div class="vr-bar"></div>
				<div class="vr-scroll" role="listbox"></div>
			</div>
			<div class="vr-detail"></div>
		</div>`).appendTo(this.page.main);
		this.bar = this.body.find(".vr-list .vr-bar");
		this.cards = this.body.find(".vr-scroll");
		this.detail = this.body.find(".vr-detail");
		this.page.set_secondary_action(__("Refresh"), () => this.load(), "refresh");
		this.bind();
		this.follow_company().then(() => this.load());
	}

	// --- Filters ---------------------------------------------------------------------------------------------------------

	make_filters() {
		this.filters = {};
		const reload = frappe.utils.debounce(() => this.load(), 300);
		const add = (df) => {
			this.filters[df.fieldname] = this.page.add_field({
				change: () => this.ready && reload(),
				...df,
			});
		};
		add({
			fieldname: "company",
			fieldtype: "Link",
			options: "Company",
			label: __("Company"),
			default: frappe.defaults.get_user_default("Company"),
			change: () => this.ready && this.follow_company().then(() => this.load()),
		});
		add({
			fieldname: "fiscal_year",
			fieldtype: "Link",
			options: "Fiscal Year",
			label: __("Fiscal Year"),
		});
		add({
			fieldname: "status",
			fieldtype: "Select",
			label: __("Status"),
			options: [
				{ value: "Temporary", label: __("Temporary") },
				{ value: "Reviewed", label: __("Reviewed") },
				{ value: "All", label: __("Temporary and Reviewed") },
			],
			default: "Temporary",
		});
		add({ fieldname: "from_date", fieldtype: "Date", label: __("From Date") });
		add({ fieldname: "to_date", fieldtype: "Date", label: __("To Date") });
		add({
			fieldname: "voucher_type",
			fieldtype: "Link",
			options: "DocType",
			label: __("Voucher Type"),
		});
		add({
			fieldname: "issued_by",
			fieldtype: "Link",
			options: "User",
			label: __("Issued By"),
		});
		add({ fieldname: "register_number", fieldtype: "Int", label: __("Document Number") });
	}

	values() {
		const values = {};
		for (const [name, field] of Object.entries(this.filters)) {
			const value = field.get_value();
			if (value) values[name] = value;
		}
		return values;
	}

	// The fiscal year of the company that covers today; none is chosen for a company without one, and ``load`` leaves it out
	// again when nothing is found in it.
	async follow_company() {
		const company = this.filters.company.get_value();
		const year =
			company &&
			(await frappe
				.xcall("erpnext.accounts.utils.get_fiscal_year", {
					date: frappe.datetime.get_today(),
					company,
					raise_on_missing: false,
				})
				.catch(() => null));
		if (company !== this.filters.company.get_value()) return;
		await this.set_year((year && year[0]) || "");
		this.suggested_year = this.filters.fiscal_year.get_value();
	}

	// Set the year without loading the list for it.
	async set_year(year) {
		this.ready = false;
		await this.filters.fiscal_year.set_value(year);
		this.ready = true;
	}

	// --- The list --------------------------------------------------------------------------------------------------------

	async load(after) {
		const values = this.values();
		if (!values.company) {
			this.rows = [];
			this.answer = null;
			this.show_list();
			this.show_nothing(__("Choose a company."));
			return;
		}
		const turn = (this.turn = {});
		const answer = await frappe.xcall("rahparvaz.register.review.documents", {
			...values,
			...(after ? { after } : {}),
		});
		if (turn !== this.turn) return;
		// Nothing in the year the screen chose itself: earlier years may still have documents. A year the user chose stays.
		const suggested = this.suggested_year;
		this.suggested_year = null;
		if (!answer.count && suggested && suggested === values.fiscal_year) {
			await this.set_year("");
			return this.load();
		}
		this.answer = answer;
		if (after) {
			this.rows.push(...answer.rows);
			this.show_list();
			return;
		}
		this.rows = answer.rows;
		this.ticked.clear();
		this.show_list();
		this.cards.scrollTop(0);
		const row = this.rows.find((item) => item.name === this.current) || this.rows[0];
		if (row) this.open(row.name);
		else {
			this.show_nothing(
				answer.enabled
					? __("No document matches the filters.")
					: __("The voucher register is switched off.")
			);
		}
	}

	show_list() {
		this.cards.html(
			this.rows.map((row) => this.card(row)).join("") +
				(this.answer && this.answer.after
					? `<div class="text-center p-2"><button class="btn btn-default btn-xs vr-more">
						${__("Load More")}</button></div>`
					: "")
		);
		this.show_bar();
	}

	card(row) {
		const escape = frappe.utils.escape_html;
		return `<div class="vr-card" role="option" tabindex="0" data-name="${escape(row.name)}"
				aria-selected="${row.name === this.current}">
			<input type="checkbox" ${this.ticked.has(row.name) ? "checked" : ""}
				aria-label="${__("Document Number")} ${row.register_number}">
			<div class="vr-line">
				<b>${row.register_number}</b>
				<span class="text-muted vr-gap">${frappe.datetime.str_to_user(row.posting_date)}</span>
			</div>
			<div class="vr-end">${this.amount(row.total)}</div>
			<div class="vr-line vr-wide small">${escape(row.description || __(row.voucher_type))}</div>
			<div class="vr-wide vr-last small text-muted">
				<div class="vr-line">${__(row.voucher_type)}
					<span class="vr-gap">${escape(row.issued_by || "")}</span></div>
				${this.pill(row.status)}
			</div>
		</div>`;
	}

	pill(status) {
		return status === "Reviewed"
			? `<span class="indicator-pill green no-indicator-dot">${__(status)}</span>`
			: "";
	}

	// In the company's currency, like a printed document: no symbol, and decimals only where there are any.
	amount(value) {
		return format_number(value, null, flt(value, 2) % 1 ? 2 : 0);
	}

	show_bar() {
		const chosen = this.rows.filter((row) => this.ticked.has(row.name));
		const waiting = chosen.filter((row) => row.status === "Temporary").length;
		const reviewed = chosen.length - waiting;
		const answer = this.answer || {};
		const button = (action, label, look) =>
			`<button class="btn btn-xs ${look}" data-action="${action}">${label}</button>`;
		this.bar.html(
			`<label class="small">
				<input type="checkbox" class="vr-all" ${this.rows.length ? "" : "disabled"}
					${chosen.length && chosen.length === this.rows.length ? "checked" : ""}>
				<span>${
					chosen.length
						? __("{0} ticked", [chosen.length])
						: __("{0} documents", [answer.count || 0])
				}</span>
			</label>` +
				(answer.may_review && waiting
					? button("review", __("Mark as Reviewed"), "btn-primary")
					: "") +
				(answer.may_review && reviewed
					? button("take_back", __("Take the Review Back"), "btn-default")
					: "")
		);
	}

	// --- The document in hand ----------------------------------------------------------------------------------------------

	show_nothing(message) {
		this.current = null;
		this.detail.html(`<div class="vr-empty">${message}</div>`);
	}

	async open(name, focus) {
		this.current = name;
		this.cards.find(".vr-card").each((_index, card) => {
			card.setAttribute("aria-selected", card.dataset.name === name);
			if (card.dataset.name === name) card.scrollIntoView({ block: "nearest" });
		});
		let shown;
		try {
			shown = await frappe.xcall("rahparvaz.register.review.document", { entry: name });
		} catch (error) {
			if (this.current === name) this.show_nothing(__("The document cannot be shown."));
			return;
		}
		// Another one may have been opened meanwhile.
		if (this.current !== name) return;
		this.detail.html(this.document(shown));
		if (focus)
			this.detail.find("[data-action='review'], [data-action='take_back']").trigger("focus");
	}

	document(doc) {
		const escape = frappe.utils.escape_html;
		const fact = (label, value) =>
			value ? `<span><span class="text-muted">${label}:</span> ${value}</span>` : "";
		const section = (title, content) =>
			content ? `<section><h6>${title}</h6>${content}</section>` : "";
		return `<div class="vr-bar">${this.actions(doc)}</div>
		<div class="vr-scroll vr-body">
			<section>
				<h5 class="mt-0">
					${__("Accounting Document")} ${doc.register_number} ${this.pill(doc.status)}
				</h5>
				<div class="vr-facts small">
					${fact(__("Posting Date"), frappe.datetime.str_to_user(doc.posting_date))}
					${fact(__("Daily Number"), doc.daily_number)}
					${fact(__(doc.voucher_type), frappe.utils.get_form_link(doc.voucher_type, doc.voucher_no, true))}
					${fact(__("Issued By"), escape(doc.issued_by || ""))}
					${fact(__("Reviewed By"), escape(doc.reviewed_by || ""))}
				</div>
				${doc.description ? `<p class="mt-2 mb-0">${escape(doc.description)}</p>` : ""}
			</section>
			${doc.rows.length ? `<section>${this.table(doc.rows, doc.currency)}</section>` : ""}
			${section(
				__("Memorandum Accounts"),
				doc.memorandum_rows.length ? this.table(doc.memorandum_rows, doc.currency) : ""
			)}
			${section(
				__("Attachments"),
				doc.attachments
					.map(
						(file) =>
							`<div><a href="${escape(
								(file.file_url || "").replace(/#/g, "%23")
							)}" target="_blank"
								rel="noopener">${escape(file.file_name || file.file_url || "")}</a></div>`
					)
					.join("")
			)}
			${section(
				__("Trail"),
				(doc.trail || "")
					.split("\n")
					.filter(Boolean)
					.map((line) => `<div class="small text-muted">${this.trail_line(line)}</div>`)
					.join("")
			)}
		</div>`;
	}

	// "2026-12-29 12:06 user: what was done", with the date in the user's calendar.
	trail_line(line) {
		const escape = frappe.utils.escape_html;
		const [, date, time, user, text] =
			line.match(/^(\d{4}-\d\d-\d\d) (\d\d:\d\d) (\S+): (.*)$/) || [];
		if (!date) return escape(line);
		return [`${frappe.datetime.str_to_user(date)} ${time}`, escape(user), escape(text)]
			.map((part) => `<bdi>${part}</bdi>`)
			.join(`<span class="vr-gap"></span>`);
	}

	actions(doc) {
		if (!doc.may_review) {
			return `<span class="small text-muted">${__("Only {0} can review documents.", [
				__(this.answer.reviewer_role),
			])}</span>`;
		}
		if (doc.status === "Reviewed") {
			return `<span class="vr-comment"></span>
				<button class="btn btn-default btn-sm" data-action="take_back" data-name="${doc.name}">
					${__("Take the Review Back")}</button>`;
		}
		if (doc.own) {
			return `<span class="small text-muted">${__(
				"You issued this document: someone else reviews it."
			)}</span>`;
		}
		return `<input type="text" class="form-control input-sm vr-comment" maxlength="500"
				placeholder="${__("Comment (optional)")}" aria-label="${__("Comment (optional)")}">
			<button class="btn btn-primary btn-sm" data-action="review" data-name="${doc.name}">
				${__("Mark as Reviewed")}</button>`;
	}

	table(rows, company_currency) {
		const escape = frappe.utils.escape_html;
		const small = (text) =>
			text ? `<div class="small text-muted">${escape(text)}</div>` : "";
		const money = (row, side) => {
			if (!row[side]) return "";
			const foreign = row.account_currency && row.account_currency !== company_currency;
			return (
				this.amount(row[side]) +
				(foreign
					? `<div class="small text-muted">${format_currency(
							row[`${side}_in_account_currency`],
							row.account_currency
					  )}</div>`
					: "")
			);
		};
		const total = (side) => this.amount(rows.reduce((sum, row) => sum + flt(row[side]), 0));
		// A column that no row fills only takes room from the others.
		const columns = [
			{ label: "#", cell: (_row, index) => index + 1 },
			{
				label: __("Account"),
				cell: (row) =>
					escape(row.account_name) +
					small(row.account_number) +
					small(row.party && `${__(row.party_type)}: ${row.party}`),
			},
			{
				label: __("Tafsili"),
				shown: rows.some((row) => row.tafsili.length),
				cell: (row) =>
					row.tafsili
						.map((leaf) => `<div>${escape(leaf.title)}${small(leaf.code)}</div>`)
						.join(""),
			},
			{
				label: __("Remarks"),
				shown: rows.some((row) => row.remarks),
				cell: (row) => escape(row.remarks || ""),
			},
			{ label: __("Debit"), look: "vr-amount", cell: (row) => money(row, "debit") },
			{ label: __("Credit"), look: "vr-amount", cell: (row) => money(row, "credit") },
		].filter((column) => column.shown !== false);
		const cells = (tag, content) =>
			columns
				.map(
					(column, index) =>
						`<${tag} class="${column.look || ""}">${content(column, index)}</${tag}>`
				)
				.join("");
		return `<div class="vr-table"><table class="table table-bordered">
			<thead><tr>${cells("th", (column) => column.label)}</tr></thead>
			<tbody>${rows
				.map(
					(row, index) => `<tr>${cells("td", (column) => column.cell(row, index))}</tr>`
				)
				.join("")}</tbody>
			<tfoot><tr>
				<th colspan="${columns.length - 2}">${__("Total")}</th>
				<th class="vr-amount">${total("debit")}</th><th class="vr-amount">${total("credit")}</th>
			</tr></tfoot>
		</table></div>`;
	}

	// --- Moving documents --------------------------------------------------------------------------------------------------

	bind() {
		this.cards.on("click", ".vr-card", (event) => {
			const name = event.currentTarget.dataset.name;
			if (!event.target.matches("input")) {
				this.open(name);
				return;
			}
			this.ticked[event.target.checked ? "add" : "delete"](name);
			this.show_bar();
		});
		this.cards.on("keydown", ".vr-card", (event) => {
			const card = $(event.currentTarget);
			const to = { ArrowDown: card.next(".vr-card"), ArrowUp: card.prev(".vr-card") }[
				event.key
			];
			if (event.key === "Enter" && !event.target.matches("input"))
				this.open(card.data("name"));
			if (!to) return;
			event.preventDefault();
			if (to.length) {
				to.trigger("focus");
				this.open(to.data("name"));
			}
		});
		this.cards.on("click", ".vr-more", () => this.load(this.answer.after));
		this.bar.on("change", ".vr-all", (event) => {
			this.ticked = new Set(event.target.checked ? this.rows.map((row) => row.name) : []);
			this.show_list();
		});
		this.bar.on("click", "[data-action]", (event) => {
			const status =
				event.currentTarget.dataset.action === "review" ? "Temporary" : "Reviewed";
			const names = this.rows
				.filter((row) => this.ticked.has(row.name) && row.status === status)
				.map((row) => row.name);
			this.ask(event.currentTarget.dataset.action, names);
		});
		this.detail.on("click", "[data-action]", (event) => {
			const { action, name } = event.currentTarget.dataset;
			if (action === "take_back") this.ask(action, [name]);
			else
				this.move(action, [name], { comment: this.detail.find("input.vr-comment").val() });
		});
		this.detail.on("keydown", "input.vr-comment", (event) => {
			if (event.key === "Enter") this.detail.find("[data-action='review']").trigger("click");
		});
	}

	ask(action, names) {
		const review = action === "review";
		frappe.prompt(
			{
				fieldname: review ? "comment" : "reason",
				fieldtype: "Small Text",
				label: review ? __("Comment (optional)") : __("Reason"),
				reqd: review ? 0 : 1,
			},
			(values) => this.move(action, names, values),
			review
				? __("Mark {0} documents as reviewed", [names.length])
				: __("Take the review of {0} documents back", [names.length]),
			review ? __("Mark as Reviewed") : __("Take the Review Back")
		);
	}

	async move(action, names, values) {
		if (this.moving) return;
		this.moving = true;
		this.body.find("[data-action]").prop("disabled", true);
		let answer;
		try {
			answer = await frappe.xcall(`rahparvaz.register.review.${action}`, {
				entries: names,
				...values,
			});
		} finally {
			this.moving = false;
			this.body.find("[data-action]").prop("disabled", false);
		}
		const done = new Set(answer.done);
		const status = this.values().status;
		if (status !== "All") {
			const leaves = (status === "Temporary") === (action === "review");
			this.answer.count += leaves ? -done.size : done.size;
		}
		for (const row of this.rows) {
			if (!done.has(row.name)) continue;
			row.status = action === "review" ? "Reviewed" : "Temporary";
			this.ticked.delete(row.name);
		}
		if (answer.problems.length) {
			frappe.msgprint({
				title: __("Voucher Review"),
				indicator: "orange",
				message: answer.problems.map(frappe.utils.escape_html).join("<br>"),
			});
		}
		if (done.size) {
			frappe.show_alert({
				message:
					action === "review"
						? __("{0} documents are reviewed.", [done.size])
						: __("The review of {0} documents was taken back.", [done.size]),
				indicator: "green",
			});
		}
		// The list keeps what was just moved, marked, so that a slip can be seen and taken back at once.
		this.show_list();
		const next =
			action === "review" &&
			done.has(this.current) &&
			rahparvaz.voucher_review.next_waiting(this.rows, this.current);
		if (next) this.open(next.name, true);
		else if (this.current) this.open(this.current);
	}
};

frappe.pages["voucher-review"].on_page_load = (wrapper) => {
	wrapper.voucher_review = new rahparvaz.voucher_review.Screen(wrapper);
};
frappe.pages["voucher-review"].on_page_show = (wrapper) => {
	// Back from a voucher's form: what was changed there shows.
	const screen = wrapper.voucher_review;
	if (screen && screen.ready) screen.load();
};
