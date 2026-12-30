frappe.ui.form.on("Custom App Uninstall Settings", {
	async refresh(frm) {
		frm.add_custom_button(__("Change the Uninstall Password"), () => change_password(frm));
		const temporary = await frappe.xcall("rahparvaz.app_uninstall.api.password_is_temporary");
		frm.set_intro("");
		if (temporary) {
			frm.set_intro(
				__(
					"The temporary uninstall password is still in use. Change it before this site goes live."
				),
				"orange"
			);
		}
	},
});

function change_password(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Change the Uninstall Password"),
		fields: [
			{
				fieldname: "current",
				fieldtype: "Password",
				label: __("Current Password"),
				reqd: 1,
			},
			{ fieldname: "password", fieldtype: "Password", label: __("New Password"), reqd: 1 },
			{
				fieldname: "again",
				fieldtype: "Password",
				label: __("New Password Again"),
				reqd: 1,
			},
		],
		primary_action_label: __("Change"),
		async primary_action({ current, password, again }) {
			if (password !== again) {
				frappe.msgprint(__("The two new passwords are not the same."));
				return;
			}
			await frappe.xcall("rahparvaz.app_uninstall.api.change_password", {
				current_password: current,
				password,
			});
			dialog.hide();
			frappe.show_alert({
				message: __("The uninstall password was changed."),
				indicator: "green",
			});
			frm.refresh();
		},
	});
	// Without this, Frappe sends what is typed to the server on every key to rate its strength.
	for (const name of ["current", "password", "again"]) {
		dialog.fields_dict[name].disable_password_checks();
	}
	dialog.$wrapper.on("hidden.bs.modal", () => dialog.$wrapper.remove());
	dialog.show();
}
