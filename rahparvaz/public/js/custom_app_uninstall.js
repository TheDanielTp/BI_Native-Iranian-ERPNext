// "Delete All Sites and Custom Apps" on the Installed Applications form: empties the whole bench.
//
// The server decides everything: who may see this, what goes, whether the text and the passwords are right. The passwords are
// only passed on; they are never kept here.
frappe.provide("rahparvaz.app_uninstall");

(() => {
	const API = "rahparvaz.app_uninstall.api.";
	const LABEL = () => __("Delete All Sites and Custom Apps");
	const ACTIVE = ["Starting", "Running"];
	const POLL_MS = 2000;
	const LOST_AFTER = 5; // failed looks in a row, before the page says that its site is gone
	const escape = (value) => frappe.utils.escape_html(String(value ?? ""));

	// A sentence from the server: {text, args}.
	const say = (note) =>
		note
			? escape(__(note.text)).replace(/\{(\d+)\}/g, (_match, n) => {
					const value = note.args[n];
					// Names and paths keep their direction and their digits in a Persian sentence.
					const is_name = note.text === "{0}" || /^\S*[/._]\S*$/.test(value);
					return is_name ? code(value) : escape(value);
			  })
			: "";
	const list = (lines) => `<ul>${lines.map((line) => `<li>${line}</li>`).join("")}</ul>`;
	const section = (title, lines) =>
		lines.length ? `<h5>${escape(title)}</h5>${list(lines)}` : "";
	const code = (text) => `<code dir="ltr">${escape(text)}</code>`;
	const is_encrypted = () =>
		window.location.protocol === "https:" ||
		/^(localhost|127\.0\.0\.1|.*\.localhost)$/.test(window.location.hostname);

	// --- What the dialogs show ---

	function preview_html(preview) {
		const sites = preview.sites.map(
			({ name, database, backups }) =>
				`<b>${escape(name)}</b>${
					name === preview.site ? ` (${__("this site")})` : ""
				}: ${__("database {0} on {1}, all files, {2} files in its backup folder", [
					code(database.name),
					code(database.socket || database.host),
					backups,
				])}`
		);
		const apps = preview.apps.map(({ app }) => `<b>${escape(app)}</b>`);
		const others = preview.others.map(code);
		const outside = preview.backups_outside.map(code);
		if (outside.length)
			outside.push(
				`<b>${__(
					"If another server keeps its backups in the same place under the same site name, they are deleted too."
				)}</b>`
			);
		const settings = preview.settings.length
			? [
					__("Settings in common_site_config.json: {0}", [
						preview.settings.map(code).join(", "),
					]),
			  ]
			: [];
		const untouched = [
			...preview.kept_apps.map((row) => `<b>${escape(row.app)}</b>: ${say(row.reason)}`),
			...preview.links.map((row) =>
				__("{0}, which {1} leads to", [code(row.target), code(row.link)])
			),
			__(
				"Backups that were copied to another place, for example another computer or a cloud service"
			),
		];
		return (
			`<div class="alert alert-danger"><h5>${__("Server: {0}", [
				escape(preview.host),
			])}</h5>${__("Bench: {0}", [code(preview.bench)])}<p><b>${__(
				"This cannot be undone, and no backup is made."
			)}</b> ${__(
				"Every site on this bench is deleted with its database, its files and all its backups, also this one. If you need a copy, put it on another computer first."
			)}</p></div>` +
			section(__("Sites That Are Deleted ({0})", [preview.sites.length]), sites) +
			section(__("Custom Apps That Are Deleted"), apps) +
			section(__("Other Things That Are Deleted"), [
				...others,
				...outside,
				...settings,
				__("All logs of the bench"),
			]) +
			section(__("What Stays"), untouched) +
			(preview.container
				? `<p class="text-warning">${__(
						"This bench runs in a Docker container. If the custom apps are a part of its image, they come back when the container is made again."
				  )}</p>`
				: "") +
			`<p>${email_text(preview.email)}</p>`
		);
	}

	function email_text(email) {
		if (!email.enabled) return __("The report by email is switched off.");
		if (!email.ready)
			return `${__("The report can't be sent by email:")} ${escape(__(email.problem))}`;
		return __("The report is sent to {0}.", [escape(email.recipients.join(", "))]);
	}

	function losses_html(losses) {
		return `<div class="alert alert-warning">${__(
			"As far as git can tell, this code exists only on this server:"
		)}${list(
			losses.map((row) => `<b>${escape(row.app)}</b>: ${row.unsaved.map(say).join("; ")}`)
		)}</div>`;
	}

	function progress_html(state) {
		const active = ACTIVE.includes(state.status);
		return (
			`<p><b>${escape(__(state.status))}</b>${
				state.stage ? ` · ${say(state.stage)}` : ""
			}</p>` +
			(state.cancel_requested && active
				? `<p class="text-warning">${__(
						"Cancelling: the current step is finished first. What is already deleted is not restored."
				  )}</p>`
				: "") +
			(state.status === "Interrupted"
				? `<div class="alert alert-warning">${__(
						"The process ended before the run did. You can start it again: it goes on with what is still there."
				  )}</div>`
				: "") +
			section(__("Failures"), state.failures.map(say)) +
			section(__("Deleted"), state.deleted.map(say)) +
			section(__("Still on the Bench"), state.remaining.map(say)) +
			(active
				? `<p>${__(
						"This site is deleted too, and then this page can't show the progress any more. The report is written to {0} on the server.",
						[code(state.report)]
				  )}</p>`
				: `<p>${__("The report is in {0} on the server.", [code(state.report)])}</p>`)
		);
	}

	function lost_html(state) {
		return (
			`<div class="alert alert-info"><h5>${__("This site no longer answers")}</h5>${__(
				"It was most likely deleted, as planned. The rest of the run goes on without this page."
			)}</div>` +
			`<p>${__("Read the result on the server:")}</p><pre dir="ltr">cat ${escape(
				state.report
			)}</pre>`
		);
	}

	const percent = (state) =>
		state.steps ? Math.round((100 * (state.done || 0)) / state.steps) : 0;

	const can_cancel = (state) =>
		ACTIVE.includes(state.status) && !state.cancel_requested && !state.cancelled;

	// --- The dialogs ---

	function make_dialog(options, passwords = []) {
		const dialog = new frappe.ui.Dialog(options);
		// Without this, Frappe sends what is typed to the server on every key to rate its strength.
		for (const name of passwords) dialog.fields_dict[name].disable_password_checks();
		dialog.$wrapper.on("hidden.bs.modal", () => dialog.$wrapper.remove());
		dialog.show();
		return dialog;
	}

	function refuse(message) {
		frappe.msgprint({ title: LABEL(), message, indicator: "red" });
	}

	async function open(frm) {
		const preview = await frappe.xcall(`${API}preview`, {}, "POST", {
			freeze: true,
			freeze_message: __("Looking at the whole bench..."),
		});
		if (preview.active) return show_progress(preview.active, frm);
		if (preview.blockers.length) {
			return refuse(
				`${__("This bench can't be emptied from here:")}${list(preview.blockers.map(say))}`
			);
		}
		if (preview.temporary_password) {
			return refuse(
				__(
					"Set an uninstall password of your own first. The temporary one can't start this. You can do it in {0}.",
					[
						`<a href="/desk/custom-app-uninstall-settings">${__(
							"Custom App Uninstall Settings"
						)}</a>`,
					]
				)
			);
		}
		const agreements = [
			[
				"understood",
				__("I understand that every site and backup on this server is deleted"),
			],
		];
		if (preview.losses.length) {
			agreements.push([
				"accept_losses",
				__("I agree to lose the code that exists only here"),
			]);
		}
		const dialog = make_dialog({
			title: LABEL(),
			size: "large",
			fields: [
				{ fieldname: "what", fieldtype: "HTML", options: preview_html(preview) },
				...(preview.losses.length
					? [
							{
								fieldname: "lost",
								fieldtype: "HTML",
								options: losses_html(preview.losses),
							},
					  ]
					: []),
				...agreements.map(([fieldname, label]) => ({
					fieldname,
					fieldtype: "Check",
					label,
				})),
			],
			primary_action_label: __("Continue"),
			primary_action(values) {
				if (!agreements.every(([name]) => values[name])) {
					frappe.msgprint(__("Tick every box to go on."));
					return;
				}
				dialog.hide();
				confirm(preview, frm);
			},
		});
		dialog.get_primary_btn().removeClass("btn-primary").addClass("btn-danger");
	}

	function confirm(preview, frm) {
		const dialog = make_dialog(
			{
				title: LABEL(),
				fields: [
					...(is_encrypted()
						? []
						: [
								{
									fieldname: "warning",
									fieldtype: "HTML",
									options: `<div class="alert alert-warning">${__(
										"This page is not encrypted (no https). Others on the network could read the passwords you type here."
									)}</div>`,
								},
						  ]),
					{
						fieldname: "code",
						fieldtype: "Data",
						label: __("Code from the Server"),
						description: __(
							"Run {0} in the bench's folder on this server. The code works once, for 15 minutes.",
							[code("bench new-reset-code")]
						),
						reqd: 1,
					},
					{
						fieldname: "confirmation",
						fieldtype: "Data",
						label: __("Type {0} to confirm", [preview.confirmation]),
						reqd: 1,
					},
					{
						fieldname: "password",
						fieldtype: "Password",
						label: __("Uninstall Password"),
						reqd: 1,
					},
					{
						fieldname: "database_login",
						fieldtype: "Data",
						label: __("Database Administrator"),
						default: "root",
						reqd: 1,
					},
					{
						fieldname: "database_password",
						fieldtype: "Password",
						label: __("Password of the Database Administrator"),
						description: __(
							"The one that bench new-site asks for. It is not saved anywhere."
						),
						reqd: 1,
					},
				],
				primary_action_label: LABEL(),
				async primary_action(values) {
					if (values.confirmation !== preview.confirmation) {
						frappe.msgprint(__("Type {0} to confirm.", [preview.confirmation]));
						return;
					}
					dialog.disable_primary_action();
					try {
						const state = await frappe.xcall(`${API}start`, {
							token: preview.token,
							code: values.code,
							confirmation: values.confirmation,
							password: values.password,
							database_login: values.database_login,
							database_password: values.database_password,
							accept_losses: preview.losses.length ? 1 : 0,
						});
						dialog.hide();
						show_progress(state, frm);
					} catch (error) {
						dialog.set_value("password", "");
						dialog.set_value("database_password", "");
						dialog.enable_primary_action();
					}
				},
			},
			["password", "database_password"]
		);
		dialog.get_primary_btn().removeClass("btn-primary").addClass("btn-danger");
	}

	function ask_cancel(state, on_done) {
		const dialog = make_dialog(
			{
				title: __("Stop the Run"),
				fields: [
					{
						fieldtype: "HTML",
						fieldname: "what",
						options: `<p>${__(
							"The current step is finished, then nothing more is deleted. This is not an undo: what is already deleted is not restored."
						)}</p>`,
					},
					{
						fieldname: "password",
						fieldtype: "Password",
						label: __("Uninstall Password"),
						reqd: 1,
					},
				],
				primary_action_label: __("Stop the Run"),
				async primary_action({ password }) {
					dialog.disable_primary_action();
					try {
						on_done(
							await frappe.xcall(`${API}cancel`, { run_id: state.run_id, password })
						);
						dialog.hide();
					} catch (error) {
						dialog.set_value("password", "");
						dialog.enable_primary_action();
					}
				},
			},
			["password"]
		);
	}

	// Asks how the run goes until it ends, or until this site no longer answers because it was deleted.
	function show_progress(state, frm) {
		let current = state;
		let failed_looks = 0;
		let stopped = false;
		const dialog = make_dialog({
			title: LABEL(),
			size: "large",
			static: true,
			fields: [{ fieldname: "progress", fieldtype: "HTML" }],
		});
		const body = dialog.fields_dict.progress.$wrapper;
		dialog.set_secondary_action_label(__("Stop the Run"));
		dialog.set_secondary_action(() => ask_cancel(current, draw));
		dialog.get_close_btn().show(); // a static dialog hides it, and nothing else would close this one

		function draw(next) {
			current = next;
			const active = ACTIVE.includes(current.status);
			const bar = `<div class="progress"><div class="progress-bar" style="width: ${percent(
				current
			)}%"></div></div>`;
			body.html((active ? bar : "") + progress_html(current));
			dialog.get_secondary_btn().toggle(can_cancel(current));
			if (!active) {
				stop();
				frm.refresh();
			}
		}

		async function ask() {
			try {
				const next = await quietly(`${API}status`, { run_id: state.run_id });
				failed_looks = 0;
				if (!stopped) draw(next);
			} catch (error) {
				failed_looks += 1;
				if (failed_looks < LOST_AFTER || stopped) return;
				stop();
				body.html(lost_html(current));
				dialog.get_secondary_btn().toggle(false);
			}
		}

		function stop() {
			stopped = true;
			clearInterval(timer);
		}
		const timer = setInterval(ask, POLL_MS);
		dialog.$wrapper.on("hidden.bs.modal", stop); // the run goes on; the form's button shows it again
		draw(state);
	}

	// A call whose failure is expected and is not shown.
	function quietly(method, args) {
		return new Promise((resolve, reject) => {
			$.ajax({
				url: `/api/method/${method}`,
				data: args,
				headers: { Accept: "application/json" },
			}).then((answer) => resolve(answer.message), reject);
		});
	}

	Object.assign(rahparvaz.app_uninstall, {
		preview_html,
		progress_html,
		lost_html,
		percent,
		can_cancel,
		open,
	});

	frappe.ui.form.on("Installed Applications", {
		async refresh(frm) {
			const { allowed, active } = await frappe.xcall(`${API}access`);
			if (!allowed) return;
			if (active) {
				frm.add_custom_button(__("Show the Running Deletion"), () =>
					show_progress(active, frm)
				);
				return;
			}
			frm.add_custom_button(LABEL(), () => open(frm)).addClass("btn-danger");
		},
	});
})();
