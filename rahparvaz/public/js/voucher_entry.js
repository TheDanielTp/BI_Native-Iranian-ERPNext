// Entry aids of the Journal Entry: the balancing amount, the balance panel of the row in hand, standard
// descriptions, a copy of a voucher, and rows from another voucher or an Excel sheet.
//
// Everything here only fills the form. The server calls (rahparvaz/voucher_entry/api.py) save nothing, and what
// the aids fill is checked when the voucher is saved, like what a person types.
frappe.provide("rahparvaz.voucher_entry");

(() => {
	const aids = rahparvaz.voucher_entry;
	const API = "rahparvaz.voucher_entry.api";
	const F8 = 119;
	// The fields of each table: the amounts a person enters, the same in the company's currency, the description.
	const TABLES = {
		accounts: {
			doctype: "Journal Entry Account",
			debit: "debit_in_account_currency",
			credit: "credit_in_account_currency",
			company_debit: "debit",
			company_credit: "credit",
			description: "user_remark",
		},
		memorandum_accounts: {
			doctype: "Journal Entry Memorandum Account",
			debit: "debit",
			credit: "credit",
			company_debit: "debit",
			company_credit: "credit",
			description: "remark",
		},
	};
	const escape = (text) => frappe.utils.escape_html(text == null ? "" : String(text));
	const grid_of = (frm, table) => frm.fields_dict[table] && frm.fields_dict[table].grid;
	const currency_of = (frm) =>
		(frappe.get_doc(":Company", frm.doc.company) || {}).default_currency;
	const say = (message, indicator = "blue") => frappe.show_alert({ message, indicator }, 7);

	// --- The rules, without the form (tests/test_voucher_entry.cjs) -----------------------------------------------

	const net = (rows, table) =>
		rows.reduce(
			(sum, row) =>
				sum +
				flt(row[TABLES[table].company_debit]) -
				flt(row[TABLES[table].company_credit]),
			0
		);
	const is_blank = (row, table) =>
		!flt(row[TABLES[table].debit]) && !flt(row[TABLES[table].credit]);

	// Which row takes the amount that balances the table, and on which side. An amount a person typed is changed
	// only on a row they ticked: otherwise the last row without an amount takes it, else a new row (row: null).
	aids.balancing = (rows, table, ticked, company_currency, digits) => {
		if (!flt(net(rows, table), digits)) return { problem: "balanced" };
		if (ticked.length > 1) return { problem: "many_ticked" };
		const row = ticked.length
			? rows.find((item) => item.name === ticked[0])
			: rows.filter((item) => is_blank(item, table)).pop() || null;
		if (row && row.account_currency && row.account_currency !== company_currency)
			return { problem: "foreign_currency", row };
		const others = flt(
			net(
				rows.filter((item) => item !== row),
				table
			),
			digits
		);
		if (!others) return { problem: "others_balanced", row };
		return { row, side: others > 0 ? "credit" : "debit", amount: Math.abs(others) };
	};

	// What the rows on the screen add to a line of the balance panel.
	aids.voucher_effect = (rows, table, account, match) =>
		net(
			rows.filter(
				(row) =>
					row.account === account &&
					Object.entries(match).every(([field, value]) => (row[field] || "") === value)
			),
			table
		);

	// Frappe copies every value of a duplicated grid row, and ERPNext then adds the voucher's difference to it. The
	// copy keeps the amounts of its original, and not its cheque or its import mark.
	aids.keep_copied_amounts = (row, copied) => {
		const { debit, credit, company_debit, company_credit } = TABLES.accounts;
		const fields = [debit, credit, company_debit, company_credit];
		if (fields.some((field) => flt(copied[field])))
			fields.forEach((field) => (row[field] = copied[field] || 0));
		row.cheque = null;
		row.accounting_import_source_line_key = null;
	};

	aids.swapped = (row, table) => {
		const { debit, credit, company_debit, company_credit } = TABLES[table];
		return {
			[debit]: row[credit],
			[credit]: row[debit],
			[company_debit]: row[company_credit],
			[company_credit]: row[company_debit],
		};
	};

	// --- Filling the form -------------------------------------------------------------------------------------------

	const update_totals = (frm) => {
		frm.cscript.update_totals(frm.doc);
		rahparvaz.memorandum.show_balance(frm);
		panel_of(frm).show_soon();
	};

	// A number still being typed is not in the row yet: leaving the cell puts it there.
	const leave_cell = async () => {
		const cell = document.activeElement;
		if (!cell || !$(cell).closest(".grid-row").length) return;
		cell.blur();
		await new Promise((done) => setTimeout(done, 100));
		await frappe.after_server_call();
	};

	aids.fill_balance = async (frm, table) => {
		const grid = grid_of(frm, table);
		if (!grid || !grid.is_editable()) return;
		await leave_cell();
		const plan = aids.balancing(
			frm.doc[table] || [],
			table,
			grid.get_selected_children().map((row) => row.name),
			currency_of(frm),
			precision("difference")
		);
		if (plan.problem) {
			const idx = plan.row && plan.row.idx;
			say(
				{
					balanced: __("The debit and the credit are already equal."),
					many_ticked: __("Tick only the row that takes the balancing amount."),
					foreign_currency: __(
						"Row {0} is on a foreign-currency account: enter its amount by hand.",
						[idx]
					),
					others_balanced: __(
						"The other rows are already equal: row {0} needs no amount.",
						[idx]
					),
				}[plan.problem],
				plan.problem === "balanced" ? "green" : "orange"
			);
			return;
		}
		let row = plan.row;
		if (!row) {
			grid.grid_pagination.go_to_last_page_to_add_row();
			row = frappe.model.add_child(frm.doc, TABLES[table].doctype, table);
			await frm.script_manager.trigger(`${table}_add`, row.doctype, row.name);
			// ERPNext repeats the last party's account on a new row. Here that would balance the voucher with the same
			// party on both sides, ready to save: the person chooses the account.
			Object.assign(row, { account: null, party_type: null, party: null });
			Object.assign(panel_of(frm), { table, row: row.name });
		}
		const { debit, credit, company_debit, company_credit } = TABLES[table];
		const amount = (side) => (plan.side === side ? plan.amount : 0);
		Object.assign(row, {
			[debit]: amount("debit"),
			[credit]: amount("credit"),
			[company_debit]: amount("debit"),
			[company_credit]: amount("credit"),
		});
		if (table === "accounts") row.exchange_rate = 1;
		frm.dirty();
		update_totals(frm);
		grid.refresh();
		say(
			plan.side === "debit"
				? __("Row {0}: debit {1}", [
						row.idx,
						format_currency(plan.amount, currency_of(frm)),
				  ])
				: __("Row {0}: credit {1}", [
						row.idx,
						format_currency(plan.amount, currency_of(frm)),
				  ]),
			"green"
		);
		if (!plan.row) {
			const grid_row = grid.grid_rows_by_docname[row.name];
			if (grid_row) grid_row.toggle_editable_row(true);
		}
	};

	aids.swap_ticked = async (frm) => {
		await leave_cell();
		let count = 0;
		Object.keys(TABLES).forEach((table) => {
			const ticked = grid_of(frm, table) ? grid_of(frm, table).get_selected_children() : [];
			ticked.forEach((row) => Object.assign(row, aids.swapped(row, table)));
			count += ticked.length;
			if (ticked.length) grid_of(frm, table).refresh();
		});
		if (!count) return say(__("Tick the rows to swap first."), "orange");
		frm.dirty();
		update_totals(frm);
	};

	// Add complete rows from the server. A row nobody has filled yet (the one a new voucher starts with) makes room.
	aids.add_rows = (frm, rows_by_table) => {
		const currency = currency_of(frm);
		Object.keys(TABLES).forEach((table) => {
			const added = rows_by_table[table] || [];
			if (!added.length) return;
			frm.doc[table] = (frm.doc[table] || []).filter(
				(row) => row.account || !is_blank(row, table)
			);
			frm.doc[table].forEach((row, index) => (row.idx = index + 1));
			added.forEach((values) => {
				const row = frappe.model.add_child(frm.doc, TABLES[table].doctype, table);
				Object.assign(row, values);
				if (row.account_currency && row.account_currency !== currency)
					frm.doc.multi_currency = 1;
			});
		});
		frm.dirty();
		update_totals(frm);
		frm.refresh();
	};

	// --- The balance panel --------------------------------------------------------------------------------------------

	const PANEL_CLOSED = "rahparvaz_voucher_balance_closed";
	const stored = {
		get: () => {
			try {
				return localStorage.getItem(PANEL_CLOSED) === "1";
			} catch {
				return false;
			}
		},
		set: (closed) => {
			try {
				localStorage.setItem(PANEL_CLOSED, closed ? "1" : "0");
			} catch {
				// Without storage the panel opens again with the next voucher.
			}
		},
	};

	const panel_of = (frm) => {
		if (!frm.rahparvaz_balance_panel) {
			frm.rahparvaz_balance_panel = {
				$body: $('<div class="voucher-balance-panel mt-2 mb-3"></div>'),
				answers: {},
				closed: stored.get(),
			};
			const panel = frm.rahparvaz_balance_panel;
			panel.show_soon = frappe.utils.debounce(() => show_panel(frm), 250);
			panel.$body.on("click keydown", ".voucher-balance-toggle", (event) => {
				if (event.type === "keydown" && !["Enter", " "].includes(event.key)) return;
				event.preventDefault();
				panel.closed = !panel.closed;
				stored.set(panel.closed);
				show_panel(frm);
			});
		}
		return frm.rahparvaz_balance_panel;
	};

	const show_panel = async (frm) => {
		const panel = panel_of(frm);
		const row = (frm.doc[panel.table] || []).find((item) => item.name === panel.row);
		if (!row || !row.account || !frm.doc.company || frm.doc.docstatus === 2) {
			panel.$body.empty();
			return;
		}
		panel.$body.insertAfter(frm.fields_dict[panel.table].$wrapper);
		if (panel.closed) {
			panel.$body.html(panel_heading(true, __("Account Balance")));
			return;
		}
		const leaves = {};
		rahparvaz.tafsili.layer_fields().forEach((field, index) => {
			if (row[field]) leaves[index + 1] = row[field];
		});
		const args = {
			company: frm.doc.company,
			account: row.account,
			posting_date: frm.doc.posting_date,
			voucher: frm.is_new() ? null : frm.doc.name,
			party_type: row.party_type || null,
			party: row.party || null,
			leaves,
		};
		const key = JSON.stringify(args);
		panel.wanted = key;
		if (!(key in panel.answers)) {
			try {
				panel.answers[key] = await frappe.xcall(`${API}.get_row_balances`, args);
			} catch {
				panel.answers[key] = null;
			}
		}
		// The person has moved on to another row meanwhile.
		if (panel.wanted !== key) return;
		const answer = panel.answers[key];
		if (!answer) panel.$body.empty();
		else panel.$body.html(panel_html(frm, panel.table, row.account, answer));
	};

	const panel_heading = (closed, title) => `
		<div class="voucher-balance-toggle small text-muted" role="button" tabindex="0"
			aria-expanded="${!closed}" style="cursor: pointer;">
			<span>${closed ? "+" : "−"}</span> ${escape(title)}
		</div>`;

	const panel_html = (frm, table, account, answer) => {
		const currency = currency_of(frm);
		const digits = precision("difference");
		const amount = (value) => {
			const rounded = flt(value, digits);
			const side = rounded > 0 ? __("Dr") : rounded < 0 ? __("Cr") : "";
			return `${format_currency(Math.abs(rounded), currency)} ${side}`;
		};
		const lines = answer.lines.map((line) => {
			const effect = aids.voucher_effect(frm.doc[table] || [], table, account, line.match);
			const after = flt(line.balance + effect, digits);
			const contrary =
				(line.nature === "Debit" && after < 0) || (line.nature === "Credit" && after > 0);
			return `<tr>
				<td style="white-space: normal;">${escape(line.title)}</td>
				<td class="text-right">${amount(line.balance)}</td>
				<td class="text-right">${amount(effect)}</td>
				<td class="text-right ${contrary ? "text-danger" : ""}">${amount(after)}
					${contrary ? `<div>${__("Contrary to the account's nature")}</div>` : ""}</td>
			</tr>`;
		});
		const date = (value) => frappe.datetime.str_to_user(value);
		const title = answer.from_date
			? __("Account Balance from {0} to {1}", [date(answer.from_date), date(answer.date)])
			: __("Account Balance on {0}", [date(answer.date)]);
		const only_from = answer.only_from
			? `<div class="small mt-1" style="color: var(--text-on-orange);">${escape(
					__("This account takes postings only from: {0}", [answer.only_from])
			  )}</div>`
			: "";
		return `${panel_heading(false, title)}${only_from}
			<div style="overflow-x: auto;">
				<table class="table table-bordered small mt-1 mb-0" style="white-space: nowrap;">
					<thead><tr>
						<th></th>
						<th class="text-right">${__("Without This Voucher")}</th>
						<th class="text-right">${__("This Voucher")}</th>
						<th class="text-right">${__("With This Voucher")}</th>
					</tr></thead>
					<tbody>${lines.join("")}</tbody>
				</table>
			</div>`;
	};

	// --- Descriptions --------------------------------------------------------------------------------------------------

	const texts = {};
	const standard_descriptions = (account) => {
		if (!account) return Promise.resolve([]);
		if (!texts[account]) {
			texts[account] = frappe
				.xcall(`${API}.get_standard_descriptions`, { account })
				.catch(() => []);
		}
		return texts[account];
	};

	// The description of the row above comes first, then the account's own texts and its groups'.
	aids.suggestions = (rows, table, row, standard) => {
		const field = TABLES[table].description;
		const above = rows.filter((item) => item.idx < row.idx && item[field]).pop();
		return [...new Set([...(above ? [above[field].trim()] : []), ...standard])];
	};

	let open_lists = [];
	const sweep_lists = () => {
		open_lists = open_lists.filter(({ input, holder }) => {
			if (!input.isConnected) holder.remove();
			return input.isConnected;
		});
	};

	// The list hangs on the page, not in the cell: the grid scrolls sideways and would cut it off.
	const attach_list = (input) => {
		sweep_lists();
		const holder = $('<div class="awesomplete" style="position: fixed; z-index: 1050;"></div>')
			.appendTo("body")
			.get(0);
		const plain = (text) =>
			String(text)
				.replace(/\u200c/g, " ")
				.toLowerCase();
		const list = new window.Awesomplete(input, {
			minChars: 0,
			maxItems: 30,
			sort: false,
			container: () => holder,
			filter: (text, typed) =>
				plain(text.value) !== plain(typed) && plain(text.value).includes(plain(typed)),
			replace: (text) => (input.value = text.value),
		});
		const place = () => {
			const box = input.getBoundingClientRect();
			Object.assign(holder.style, {
				left: `${box.left}px`,
				top: `${box.bottom}px`,
				width: `${Math.max(box.width, 260)}px`,
			});
		};
		input.addEventListener("awesomplete-open", place);
		input.addEventListener("awesomplete-selectcomplete", () => $(input).trigger("change"));
		open_lists.push({ input, holder, follow: () => list.opened && place() });
		return list;
	};
	window.addEventListener("scroll", () => open_lists.forEach(({ follow }) => follow()), {
		capture: true,
		passive: true,
	});

	const offer_descriptions = async (frm, table, input) => {
		if (!window.Awesomplete) return;
		const name = $(input).closest(".grid-row").attr("data-name");
		const row = (frm.doc[table] || []).find((item) => item.name === name);
		if (!row) return;
		const standard = await standard_descriptions(row.account);
		const found = aids.suggestions(frm.doc[table], table, row, standard);
		if (!found.length && !input.rahparvaz_list) return;
		input.rahparvaz_list = input.rahparvaz_list || attach_list(input);
		input.rahparvaz_list.list = found;
	};

	// --- Dialogs ---------------------------------------------------------------------------------------------------------

	const COPY_OPTIONS = [
		{
			fieldname: "keep_amounts",
			fieldtype: "Check",
			label: __("Keep the Amounts"),
			default: 1,
		},
		{
			fieldname: "swap",
			fieldtype: "Check",
			label: __("Swap Debit and Credit"),
			depends_on: "keep_amounts",
		},
	];
	const copy_options = () => COPY_OPTIONS.map((field) => ({ ...field }));

	aids.copy_voucher = (frm) => {
		const dialog = new frappe.ui.Dialog({
			title: __("Copy Voucher"),
			fields: [
				{
					fieldname: "posting_date",
					fieldtype: "Date",
					label: __("Date of the New Voucher"),
					default: frappe.datetime.get_today(),
					reqd: 1,
				},
				...copy_options(),
			],
			primary_action_label: __("Copy"),
			async primary_action(values) {
				const doc = await frappe.xcall(`${API}.copy_voucher`, {
					source: frm.doc.name,
					posting_date: values.posting_date,
					keep_amounts: values.keep_amounts,
					swap: values.keep_amounts ? values.swap : 0,
				});
				dialog.hide();
				// Without the mark the form takes the copy for a saved voucher, and Save does nothing.
				const [copy] = frappe.model.sync({ ...doc, __unsaved: 1 });
				frappe.set_route("Form", copy.doctype, copy.name);
			},
		});
		dialog.show();
	};

	const picker_html = (found, currency) => {
		const line = (table, row, index) => {
			const layers = rahparvaz.tafsili
				.layer_fields()
				.filter((field) => row[field])
				.map((field) => escape(found.leaf_labels[row[field]] || row[field]));
			const { debit, credit, description } = TABLES[table];
			const amount = (field) =>
				flt(row[field])
					? format_currency(row[field], row.account_currency || currency)
					: "";
			return `<tr>
				<td><input type="checkbox" checked data-table="${table}" data-index="${index}"></td>
				<td>${escape(row.account)}</td>
				<td>${layers.join("<br>")}</td>
				<td>${escape(row.party)}</td>
				<td>${escape(row[description])}</td>
				<td class="text-right">${amount(debit)}</td>
				<td class="text-right">${amount(credit)}</td>
			</tr>`;
		};
		const body = Object.keys(TABLES).map((table) =>
			(found[table] || []).map((row, index) => line(table, row, index)).join("")
		);
		if (!body.join("")) return `<p class="text-muted">${__("This voucher has no rows.")}</p>`;
		return `<div style="max-height: 50vh; overflow: auto;">
			<table class="table table-bordered small">
				<thead><tr>
					<th><input type="checkbox" checked class="voucher-tick-all"
						aria-label="${escape(__("Select All"))}"></th>
					<th>${__("Account")}</th>
					<th>${__("Tafsili Accounts")}</th>
					<th>${__("Party")}</th>
					<th>${__("Remark")}</th>
					<th>${__("Debit")}</th>
					<th>${__("Credit")}</th>
				</tr></thead>
				<tbody>${body.join("")}</tbody>
			</table>
		</div>`;
	};

	aids.rows_from_voucher = (frm) => {
		let found = null;
		let asked = 0;
		const load = async () => {
			const { source, keep_amounts, swap } = dialog.get_values(true);
			const turn = ++asked;
			const answer = source
				? await frappe.xcall(`${API}.get_voucher_rows`, {
						source,
						company: frm.doc.company,
						keep_amounts,
						swap: keep_amounts ? swap : 0,
				  })
				: null;
			// Another voucher or option was chosen meanwhile.
			if (turn !== asked) return;
			found = answer;
			dialog.fields_dict.rows.$wrapper.html(
				found ? picker_html(found, currency_of(frm)) : ""
			);
		};
		const dialog = new frappe.ui.Dialog({
			title: __("Rows from Another Voucher"),
			size: "extra-large",
			fields: [
				{
					fieldname: "source",
					fieldtype: "Link",
					options: "Journal Entry",
					label: __("Journal Entry"),
					reqd: 1,
					get_query: () => ({
						filters: { company: frm.doc.company, name: ["!=", frm.doc.name] },
					}),
				},
				...copy_options(),
				{ fieldname: "rows", fieldtype: "HTML" },
			].map((field) => (field.fieldtype === "HTML" ? field : { ...field, onchange: load })),
			primary_action_label: __("Add Rows"),
			primary_action() {
				const picked = { accounts: [], memorandum_accounts: [] };
				dialog.$wrapper.find("tbody input:checked").each((_index, box) => {
					picked[box.dataset.table].push(found[box.dataset.table][box.dataset.index]);
				});
				if (!picked.accounts.length && !picked.memorandum_accounts.length)
					return say(__("Tick at least one row."), "orange");
				dialog.hide();
				aids.add_rows(frm, picked);
			},
		});
		dialog.$wrapper.on("change", ".voucher-tick-all", (event) =>
			dialog.$wrapper.find("tbody input").prop("checked", event.target.checked)
		);
		dialog.show();
	};

	const sheet_html = (frm, checked) => {
		const count = checked.accounts.length + checked.memorandum_accounts.length;
		if (checked.errors.length) {
			const lines = checked.errors
				.slice(0, 200)
				.map((error) => `<tr><td>${error.row}</td><td>${escape(error.message)}</td></tr>`);
			return `<p class="text-danger">${__(
				"{0} rows have a problem. Correct them in the file and choose it again.",
				[checked.errors.length]
			)}</p>
				<div style="max-height: 40vh; overflow: auto;"><table class="table table-bordered small">
					<thead><tr><th>${__("Row in the File")}</th><th>${__("Problem")}</th></tr></thead>
					<tbody>${lines.join("")}</tbody></table></div>`;
		}
		if (!count) return `<p class="text-danger">${__("The file has no rows.")}</p>`;
		const money = (value) => format_currency(value, currency_of(frm));
		const totals = [
			[checked.accounts.length, __("Accounting Entries"), checked.debit, checked.credit],
			[
				checked.memorandum_accounts.length,
				__("Memorandum Accounts"),
				checked.memorandum_debit,
				checked.memorandum_credit,
			],
		]
			.filter(([rows]) => rows)
			.map(
				([rows, title, debit, credit]) =>
					`<tr><td>${title}</td><td>${rows}</td><td class="text-right">${money(
						debit
					)}</td><td class="text-right">${money(credit)}</td></tr>`
			);
		return `<table class="table table-bordered small"><thead><tr><th></th><th>${__(
			"Rows"
		)}</th>
			<th class="text-right">${__("Debit")}</th><th class="text-right">${__("Credit")}</th></tr></thead>
			<tbody>${totals.join("")}</tbody></table>`;
	};

	aids.download_rows = (frm, rows = true) => {
		// Only the plain values of the rows are sent, not what the form keeps on them.
		const plain = (table) =>
			(rows ? frm.doc[table] || [] : [])
				.filter((row) => row.account)
				.map((row) =>
					Object.fromEntries(
						Object.entries(row).filter(
							([key, value]) =>
								!key.startsWith("_") && ["string", "number"].includes(typeof value)
						)
					)
				);
		open_url_post(`/api/method/${API}.download_sheet`, {
			company: frm.doc.company,
			accounts: JSON.stringify(plain("accounts")),
			memorandum_accounts: JSON.stringify(plain("memorandum_accounts")),
		});
	};

	aids.rows_from_excel = (frm) => {
		let checked = null;
		const dialog = new frappe.ui.Dialog({
			title: __("Rows from Excel"),
			fields: [
				{
					fieldname: "help",
					fieldtype: "HTML",
					options: `<p>${__(
						"One row of the file is one row of the voucher: the account's code, its Tafsili accounts, the party, the debit or the credit, and the description. The file is checked first and is not kept."
					)}</p>
					<button type="button" class="btn btn-default btn-sm voucher-choose-file mb-3">
						${__("Choose File")}</button>
					<input type="file" accept=".xlsx" class="hidden">`,
				},
				{ fieldname: "result", fieldtype: "HTML" },
			],
			primary_action_label: __("Add Rows"),
			primary_action() {
				if (!checked) return say(__("Choose a file without problems first."), "orange");
				dialog.hide();
				aids.add_rows(frm, checked);
			},
			secondary_action_label: __("Download an Empty File"),
			secondary_action: () => aids.download_rows(frm, false),
		});
		const $input = dialog.$wrapper.find("input[type=file]");
		dialog.$wrapper.find(".voucher-choose-file").on("click", () => $input.trigger("click"));
		$input.on("change", async (event) => {
			const [file] = event.target.files;
			checked = null;
			const $result = dialog.fields_dict.result.$wrapper.empty();
			if (!file) return;
			const content = await frappe.dom.file_to_base64(file);
			// The same file can be chosen again after it is corrected.
			event.target.value = "";
			const answer = await frappe.xcall(`${API}.read_sheet`, {
				company: frm.doc.company,
				content,
			});
			$result.html(
				`<p class="text-muted">${escape(file.name)}</p>${sheet_html(frm, answer)}`
			);
			if (
				!answer.errors.length &&
				answer.accounts.length + answer.memorandum_accounts.length
			)
				checked = answer;
		});
		dialog.show();
	};

	// --- The form ----------------------------------------------------------------------------------------------------------

	const setup_once = (frm) => {
		const { cscript } = frm;
		// ERPNext's own button for the difference follows the same rule.
		cscript.get_balance = () => aids.fill_balance(frm, "accounts");
		const native_add = cscript.accounts_add;
		if (native_add) {
			cscript.accounts_add = function (doc, cdt, cdn) {
				const row = locals[cdt][cdn];
				const copied = { ...row };
				const result = native_add.call(this, doc, cdt, cdn);
				aids.keep_copied_amounts(row, copied);
				cscript.update_totals(doc);
				return result;
			};
		}
		frappe.ui.keys.key_map[F8] = frappe.ui.keys.key_map[F8] || "f8";
		frappe.ui.keys.add_shortcut({
			shortcut: "f8",
			description: __("Fill the balancing amount"),
			page: frm.page,
			ignore_inputs: true,
			action: () => {
				const memorandum = frm.fields_dict.memorandum_accounts;
				const inside =
					memorandum && memorandum.$wrapper[0].contains(document.activeElement);
				aids.fill_balance(frm, inside ? "memorandum_accounts" : "accounts");
			},
		});
		Object.entries(TABLES).forEach(([table, { description }]) => {
			const field = frm.fields_dict[table];
			if (!field) return;
			field.$wrapper.on("click focusin", ".grid-row", (event) => {
				const name = $(event.currentTarget).attr("data-name");
				if (!name) return;
				const panel = panel_of(frm);
				Object.assign(panel, { table, row: name });
				panel.show_soon();
			});
			field.$wrapper.on("focusin", `textarea[data-fieldname='${description}']`, (event) =>
				offer_descriptions(frm, table, event.currentTarget)
			);
		});
	};

	const add_buttons = (frm) => {
		const editable = !frm.doc.docstatus && !frm.doc.reversal_of && frm.doc.company;
		Object.keys(TABLES).forEach((table) => {
			const grid = grid_of(frm, table);
			if (!grid) return;
			const $button = grid.add_custom_button(__("Fill Balancing Amount"), () =>
				aids.fill_balance(frm, table)
			);
			$button.attr("title", "F8").toggleClass("hidden", !editable);
		});
		const group = __("Rows");
		if (editable) {
			frm.add_custom_button(
				__("From Another Voucher"),
				() => aids.rows_from_voucher(frm),
				group
			);
			frm.add_custom_button(__("From Excel"), () => aids.rows_from_excel(frm), group);
			frm.add_custom_button(__("Swap Debit and Credit"), () => aids.swap_ticked(frm), group);
		}
		if (frappe.model.can_create("Journal Entry")) {
			frm.add_custom_button(__("Download to Excel"), () => aids.download_rows(frm), group);
			if (!frm.is_new())
				frm.add_custom_button(__("Copy Voucher"), () => aids.copy_voucher(frm));
		}
	};

	frappe.ui.form.on("Journal Entry", {
		setup: setup_once,
		refresh(frm) {
			sweep_lists();
			Object.keys(texts).forEach((account) => delete texts[account]);
			const panel = panel_of(frm);
			panel.answers = {};
			panel.show_soon();
			add_buttons(frm);
		},
		posting_date: (frm) => panel_of(frm).show_soon(),
	});

	Object.values(TABLES).forEach(({ doctype, company_debit, company_credit }) => {
		const handlers = {};
		[
			"account",
			"party",
			company_debit,
			company_credit,
			...rahparvaz.tafsili.layer_fields(),
		].forEach((field) => (handlers[field] = (frm) => panel_of(frm).show_soon()));
		frappe.ui.form.on(doctype, handlers);
	});
	frappe.ui.form.on("Journal Entry Memorandum Account", {
		memorandum_accounts_add(frm, cdt, cdn) {
			locals[cdt][cdn].source_line_key = null;
			rahparvaz.memorandum.show_balance(frm);
		},
	});
})();
