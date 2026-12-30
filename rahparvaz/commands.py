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


@click.command("new-reset-code")
def new_reset_code():
	"""Print the one-time code that "Delete All Sites and Custom Apps" asks for. By itself it deletes nothing."""
	import socket

	from frappe.utils import get_bench_path

	from rahparvaz.app_uninstall import server_code

	bench = get_bench_path()
	click.echo(
		f"This code allows deleting every site, backup and custom app of {bench} on {socket.gethostname()}."
	)
	click.echo("It works once, for 15 minutes. Give it to nobody.\n")
	click.echo(server_code.new(bench))


commands = [set_app_uninstall_password, new_reset_code]
