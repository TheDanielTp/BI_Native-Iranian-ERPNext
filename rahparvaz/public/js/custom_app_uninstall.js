// "Uninstall All Custom Apps" on the Installed Applications form.
//
// The server decides everything: who may see this, which apps are taken, whether the text and the password are right. The
// password is only passed on; it is never kept here.
frappe.provide("rahparvaz.app_uninstall");

(() => {
	const API = "rahparvaz.app_uninstall.api.";
	const LABEL = () => __("Uninstall All Custom Apps");
	const ACTIVE = ["Starting", "Running"];
	const POLL_MS = 2000;
	const escape = (value) => frappe.utils.escape_html(String(value ?? ""));

	// A sentence from the server: {text, args}.
	const say = (note) => (note ? escape(__(note.text, note.args)) : "");
	const list = (lines) => `<ul>${lines.map((line) => `<li>${line}</li>`).join("")}</ul>`;
	const section = (title, lines) =>
		lines.length ? `<h5>${escape(title)}</h5>${list(lines)}` : "";

	// --- What the dialogs show ---

	function preview_html(preview) {
		const apps = preview.apps.map(({ app, losses, directory }) => {
			const counts = [
				...losses.records
					.slice(0, 8)
					.map((row) => `${escape(__(row.doctype))}: ${row.count}`),
				...losses.others.map((row) => `${escape(__(row.doctype))}: ${row.count}`),
			];
			const fate = directory
				? __("Its directory stays: {0}", [say(directory)])
				: __("Its directory and its archived copies are deleted for good.");
			return (
				`<b>${escape(app)}</b><br>` +
				`${__("{0} records are deleted with their tables.", [losses.total])}` +
				`${counts.length ? list(counts) : "<br>"}${fate}`
			);
		});
		const email = !preview.email.enabled
			? __("The report by email is switched off.")
			: preview.email.ready
			? __("The report is sent to {0}.", [escape(preview.email.recipients.join(", "))])
			: __(
					"The report can't be sent: this site has no default outgoing email account. It is kept in the log."
			  );
		return (
			`<div class="alert alert-danger"><b>${__("This cannot be undone.")}</b> ` +
			`${__(
				"All the custom apps below are uninstalled from {0}, and their directories are permanently removed.",
				[escape(preview.site)]
			)} ` +
			`<b>${__(
				"No backup is made. If you need one, make it yourself before you start."
			)}</b></div>` +
			section(__("Apps to Uninstall"), apps) +
			section(
				__("Apps That Stay"),
				preview.skipped.map((row) => `<b>${escape(row.app)}</b>: ${say(row.reason)}`)
			) +
			`<p>${__(
				"The site is read-only until about a minute after the run ends."
			)} ${email}</p>` +
			(preview.temporary_password
				? `<p class="text-warning">${__(
						"The temporary uninstall password is still in use. Change it in the settings."
				  )}</p>`
				: "")
		);
	}

	function progress_html(state) {
		const rows = state.apps.map((row) => {
			const lines = [];
			if (row.error) lines.push(say(row.error));
			if (row.status === "Uninstalled" && row.directory.status !== "Waiting") {
				lines.push(
					row.directory.status === "Removed"
						? __("Directory removed")
						: `${
								row.directory.status === "Failed"
									? __("Directory not removed")
									: __("Directory kept")
						  }: ${say(row.directory.reason)}`
				);
			}
			lines.push(
				...row.copies.removed.map((path) => __("Backup copy removed: {0}", [escape(path)]))
			);
			lines.push(
				...row.copies.kept.map(
					(copy) =>
						`${__("Backup copy kept: {0}", [escape(copy.path)])}: ${say(copy.reason)}`
				)
			);
			return `<b>${escape(row.app)}</b>: ${escape(__(row.status))}${list(lines)}`;
		});
		return (
			`<p><b>${escape(__(state.status))}</b>${
				state.stage ? ` · ${say(state.stage)}` : ""
			}</p>` +
			(state.error ? `<div class="alert alert-danger">${say(state.error)}</div>` : "") +
			(state.cancel_requested && ACTIVE.includes(state.status)
				? `<p class="text-warning">${__(
						"Cancelling: the current step is finished first. What is already removed is not restored."
				  )}</p>`
				: "") +
			section(__("Apps"), rows) +
			(ACTIVE.includes(state.status) ? "" : ending_html(state))
		);
	}

	function ending_html(state) {
		const lines = [];
		if (state.status === "Interrupted") {
			lines.push(
				__(
					"The process ended before the run did. If the site is still read-only, run on the server: {0}",
					[`<code>bench --site ${escape(state.site)} set-maintenance-mode off</code>`]
				)
			);
		}
		for (const { app } of state.apps.filter((row) => row.status === "Failed")) {
			const command = `bench --site ${state.site} uninstall-app ${app} --yes --no-backup`;
			lines.push(
				__("{0} may be half uninstalled. Finish it on the server: {1}", [
					escape(app),
					`<code>${escape(command)}</code>`,
				])
			);
		}
		if (state.apps.some((row) => row.directory.status === "Removed")) {
			lines.push(__("Run bench build on the server and restart the bench."));
		}
		if (state.status !== "Interrupted") {
			lines.push(__("The site accepts changes again within a minute."));
		}
		if (state.email?.status === "Failed") {
			lines.push(`${__("The email was not sent")}: ${say(state.email.error)}`);
		}
		if (state.folder)
			lines.push(__("The full log is in {0}", [`<code>${escape(state.folder)}</code>`]));
		return section(__("After the Run"), lines);
	}

	const percent = (state) =>
		state.steps ? Math.round((100 * (state.done || 0)) / state.steps) : 0;

	const can_cancel = (state, tool_is_gone) =>
		ACTIVE.includes(state.status) &&
		!state.cancel_requested &&
		!state.cancelled &&
		!tool_is_gone;

	// --- The dialogs ---

	function make_dialog(options, passwords = []) {
		const dialog = new frappe.ui.Dialog(options);
		// Without this, Frappe sends what is typed to the server on every key to rate its strength.
		for (const name of passwords) dialog.fields_dict[name].disable_password_checks();
		dialog.$wrapper.on("hidden.bs.modal", () => dialog.$wrapper.remove());
		dialog.show();
		return dialog;
	}

	async function open(frm) {
		const preview = await frappe.xcall(`${API}preview`, {}, "POST", {
			freeze: true,
			freeze_message: __("Looking at every site of this bench..."),
		});
		if (preview.active) return show_progress(preview.active, frm);
		if (!preview.apps.length) {
			frappe.msgprint({
				title: LABEL(),
				message:
					__("There is no custom app to uninstall on this site.") +
					section(
						__("Apps That Stay"),
						preview.skipped.map(
							(row) => `<b>${escape(row.app)}</b>: ${say(row.reason)}`
						)
					),
			});
			return;
		}
		const dialog = make_dialog({
			title: LABEL(),
			size: "large",
			fields: [
				{ fieldname: "what", fieldtype: "HTML", options: preview_html(preview) },
				{
					fieldname: "understood",
					fieldtype: "Check",
					label: __("I understand that these apps and their data are deleted for good"),
				},
			],
			primary_action_label: __("Continue"),
			primary_action({ understood }) {
				if (!understood) {
					frappe.msgprint(__("Tick the box to go on."));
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
				],
				primary_action_label: LABEL(),
				async primary_action({ confirmation, password }) {
					if (confirmation !== preview.confirmation) {
						frappe.msgprint(__("Type {0} to confirm.", [preview.confirmation]));
						return;
					}
					dialog.disable_primary_action();
					try {
						const state = await frappe.xcall(`${API}start`, {
							token: preview.token,
							confirmation,
							password,
						});
						dialog.hide();
						show_progress(state, frm);
					} catch (error) {
						dialog.set_value("password", "");
						dialog.enable_primary_action();
					}
				},
			},
			["password"]
		);
		dialog.get_primary_btn().removeClass("btn-primary").addClass("btn-danger");
	}

	function ask_cancel(state, on_done) {
		const dialog = make_dialog(
			{
				title: __("Cancel the Uninstallation"),
				fields: [
					{
						fieldtype: "HTML",
						fieldname: "what",
						options: `<p>${__(
							"The current step is finished, then nothing more is removed. This is not an undo: what is already removed is not restored."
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

	// Follows the run by realtime messages and by asking. This app is uninstalled last, and its own endpoint goes with it: from
	// then on the Activity Log entry, which belongs to Frappe, tells how it goes on.
	function show_progress(state, frm) {
		let current = state;
		let tool_is_gone = false;
		const dialog = make_dialog({
			title: LABEL(),
			size: "large",
			static: true,
			fields: [{ fieldname: "progress", fieldtype: "HTML" }],
		});
		const body = dialog.fields_dict.progress.$wrapper;
		dialog.set_secondary_action_label(__("Cancel the Run"));
		dialog.set_secondary_action(() => ask_cancel(current, draw));
		dialog.get_close_btn().show(); // a static dialog hides it, and nothing else would close this one

		function draw(next, html) {
			current = { ...current, ...next };
			const active = ACTIVE.includes(current.status);
			const bar = `<div class="progress"><div class="progress-bar" style="width: ${percent(
				current
			)}%"></div></div>`;
			body.html((active ? bar : "") + (html || progress_html(current)));
			dialog.get_secondary_btn().toggle(can_cancel(current, tool_is_gone));
			// The email comes after the result, so the last look is at what became of it.
			if (!active && (current.email || current.status === "Interrupted" || html)) stop();
		}

		async function ask() {
			try {
				const next = await quietly(`${API}status`, { run_id: state.run_id });
				tool_is_gone = false;
				return draw(next);
			} catch (error) {
				tool_is_gone = true;
			}
			try {
				const entry = await quietly("frappe.client.get_value", {
					doctype: "Activity Log",
					filters: state.activity_log,
					fieldname: JSON.stringify(["content", "status"]),
				});
				draw(entry.status ? { status: entry.status } : {}, entry.content);
			} catch (error) {
				// The server is restarting; the next round asks again.
			}
		}

		const on_message = (next) => next.run_id === state.run_id && draw(next);
		let stopped = false;
		function stop() {
			if (stopped) return;
			stopped = true;
			clearInterval(timer);
			frappe.realtime.off("custom_app_uninstall", on_message);
			if (!tool_is_gone) frm.refresh();
		}
		const timer = setInterval(ask, POLL_MS);
		frappe.realtime.on("custom_app_uninstall", on_message);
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
		percent,
		can_cancel,
		open,
	});

	frappe.ui.form.on("Installed Applications", {
		async refresh(frm) {
			const { allowed, active } = await frappe.xcall(`${API}access`);
			if (!allowed) return;
			if (active) {
				frm.add_custom_button(__("Show the Running Uninstallation"), () =>
					show_progress(active, frm)
				);
				return;
			}
			frm.add_custom_button(LABEL(), () => open(frm)).addClass("btn-danger");
		},
	});
})();
