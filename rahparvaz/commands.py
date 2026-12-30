import click
import frappe
from frappe.commands import get_site, pass_context


@click.command("set-app-uninstall-password")
@pass_context
def set_app_uninstall_password(context):
	"""Set a new password for "Delete All Sites and Custom Apps" (asked for, never an argument)."""
	from rahparvaz.app_uninstall import password

	new = click.prompt("New password", hide_input=True, confirmation_prompt=True)
	frappe.init(get_site(context))
	frappe.connect()
	try:
		password.change(new)
		frappe.db.commit()
	except frappe.ValidationError as error:
		raise click.ClickException(str(error)) from error
	finally:
		frappe.destroy()
	click.echo("The password was changed.")


commands = [set_app_uninstall_password]
