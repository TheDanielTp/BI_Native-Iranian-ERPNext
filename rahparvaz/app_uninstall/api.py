"""What the browser may call. Each function checks the role first; nothing here deletes anything.

Starting a run takes, in this order: the role, the typed confirmation, the password, a one-time token from the preview, a plan
that is still the one the administrator saw, and the bench's only run lock. The browser never names an app or a path.
"""

import os
import secrets
import subprocess
import sys

import frappe
from frappe import _
from frappe.utils import cint, get_bench_path

from rahparvaz.app_uninstall import disk, inventory, report
from rahparvaz.app_uninstall import password as uninstall_password
from rahparvaz.app_uninstall.folder import RunFolder, RunLock
from rahparvaz.app_uninstall.policy import CONFIRMATION, RUNNING, note

ROLES_KEY = "custom_app_uninstall_roles"
TOKEN_SECONDS = 15 * 60


def require_administrator():
	"""System Manager, or the roles that ``custom_app_uninstall_roles`` in the site's configuration names instead."""
	roles = frappe.conf.get(ROLES_KEY) or ["System Manager"]
	frappe.only_for([roles] if isinstance(roles, str) else roles, message=True)


# --- Looking ------------------------------------------------------------------------------------


@frappe.whitelist()
def access():
	"""For the form: may this user see the button, and is a run active?"""
	try:
		require_administrator()
	except frappe.PermissionError:
		frappe.clear_messages()
		return {"allowed": False}
	return {"allowed": True, "active": _active_run()}


@frappe.whitelist(methods=["POST"])
def preview():
	"""What a run would do now, and the token to start exactly that."""
	require_administrator()
	bench = get_bench_path()
	sites = inventory.read_sites_apart(os.path.join(bench, "sites"))
	plan = inventory.site_plan(bench, sites)
	settings = _email_settings()
	return {
		"site": frappe.local.site,
		"apps": [
			{"app": app, "losses": inventory.losses(app), "directory": _directory_forecast(bench, app, sites)}
			for app in plan.order
		],
		"skipped": plan.skipped,
		"confirmation": CONFIRMATION,
		"temporary_password": uninstall_password.is_temporary(),
		"email": {**settings, "ready": bool(_outgoing_account())},
		"active": _active_run(),
		"token": _new_token(plan.order) if plan.order else None,
	}


def _directory_forecast(bench, app, sites):
	"""None when the directory would be deleted, else why it would stay. The run checks this again itself."""
	users, unknown = inventory.users_of(app, sites, but=frappe.local.site)
	if users:
		return note("Installed on {0}", ", ".join(users))
	if unknown:
		return note("These sites could not be checked: {0}", ", ".join(unknown))
	try:
		path = disk.app_directory(bench, app)
	except ValueError as error:
		return note("{0}", error)
	unsaved = disk.unsaved_work(path) if path else []
	return note("{0}", "; ".join(map(report.english, unsaved))) if unsaved else None


@frappe.whitelist()
def status(run_id: str):
	require_administrator()
	return _shown(_find(run_id))


# --- Starting -----------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def start(token: str, confirmation: str, password: str):
	require_administrator()
	frappe.form_dict.pop("password", None)  # so that no error report of this request can hold it
	if confirmation != CONFIRMATION:
		frappe.throw(_("Type {0} to confirm.").format(CONFIRMATION))
	uninstall_password.check(password, "start")

	approved = _claim_token(token)
	bench = get_bench_path()
	plan = inventory.site_plan(bench, {})
	if plan.order != approved:
		frappe.throw(_("The installed apps have changed. Look at the list again before you start."))

	lock = RunLock(bench)
	if not lock.take():
		frappe.throw(_("An uninstallation is already running on this bench."))
	try:
		folder = _create_run(bench, approved)
		_launch(folder, lock)
	finally:
		lock.let_go()
	uninstall_password.audit("started", run=folder.path.name, apps=approved)
	return _shown(folder)


def _create_run(bench, apps):
	user = frappe.session.user
	entry = frappe.get_doc(
		{
			"doctype": "Activity Log",
			"subject": f"Uninstall All Custom Apps: started by {user}",
			"content": f"Apps: {', '.join(apps)}",
			"user": user,
		}
	).insert(ignore_permissions=True)
	folder = RunFolder.create(
		bench,
		{
			"site": frappe.local.site,
			"user": user,
			"apps": apps,
			"activity_log": entry.name,
			"email": _email_settings(),
		},
		uninstall_password.stored_hash(),
	)
	frappe.db.commit()  # the runner writes to this entry from another connection
	return folder


def _launch(folder, lock):
	"""In a session of its own: it outlives this request, the web server and ``bench start``. It inherits the lock."""
	command = [
		sys.executable,
		"-P",
		"-m",
		"rahparvaz.app_uninstall.runner",
		str(folder.path),
		str(lock.descriptor),
	]
	try:
		with open(folder.path / "process.log", "ab") as output:
			subprocess.Popen(
				command,
				cwd=os.path.join(folder.request()["bench"], "sites"),
				stdin=subprocess.DEVNULL,
				stdout=output,
				stderr=output,
				start_new_session=True,
				pass_fds=(lock.descriptor,),
			)
	except OSError:
		folder.discard()
		raise


# --- Cancelling ---------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def cancel(run_id: str, password: str):
	"""Leave a request for the runner. It finishes the step it is in and begins no other."""
	require_administrator()
	frappe.form_dict.pop("password", None)
	folder = _find(run_id)
	# The hash the run was started with: the site's own copy is deleted together with this app, during the run.
	expected = folder.password_hash()
	if not expected or not _is_active(folder):
		frappe.throw(_("This run has already ended."))
	uninstall_password.check(password, "cancel", expected)
	stage = folder.state().get("stage")
	first = folder.request_cancel(frappe.session.user, stage)
	uninstall_password.audit("cancel requested", run=run_id, stage=report.english(stage), first=first)
	return _shown(folder)


# --- The password -------------------------------------------------------------------------------


@frappe.whitelist()
def password_is_temporary():
	require_administrator()
	return uninstall_password.is_temporary()


@frappe.whitelist(methods=["POST"])
def change_password(current_password: str, password: str):
	require_administrator()
	for name in ("current_password", "password"):
		frappe.form_dict.pop(name, None)
	uninstall_password.check(current_password, "change the password")
	uninstall_password.change(password)


# --- Shared -------------------------------------------------------------------------------------


def _find(run_id):
	"""A run of this site; one of another site is answered like one that doesn't exist."""
	folder = RunFolder.find(get_bench_path(), run_id)
	if not folder or folder.state()["site"] != frappe.local.site:
		frappe.throw(_("This run was not found."), frappe.DoesNotExistError)
	return folder


def _is_active(folder):
	return folder.state()["status"] in RUNNING and RunLock(get_bench_path()).is_held()


def _active_run():
	folder = RunFolder.latest(get_bench_path(), frappe.local.site)
	return _shown(folder) if folder and _is_active(folder) else None


def _shown(folder):
	state = folder.state()
	if state["status"] in RUNNING and not _is_active(folder):
		# Read again: it may have ended between the two looks.
		state = folder.state()
		if state["status"] in RUNNING:
			state["status"] = "Interrupted"
	state["cancel_requested"] = (folder.path / "cancel.json").exists()
	state["activity_log"] = folder.request().get("activity_log")
	state["folder"] = os.path.relpath(folder.path, get_bench_path())
	return state


def _email_settings():
	settings = frappe.get_single(uninstall_password.SETTINGS)
	recipients = settings.addresses()
	return {"enabled": bool(cint(settings.send_email) and recipients), "recipients": recipients}


def _outgoing_account():
	return frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1})


def _token_key(token):
	return f"custom_app_uninstall_token:{token}"


def _new_token(apps):
	token = secrets.token_urlsafe(32)
	value = {"user": frappe.session.user, "apps": apps}
	frappe.cache.set_value(_token_key(token), value, expires_in_sec=TOKEN_SECONDS)
	return token


def _claim_token(token):
	"""The apps the user approved. A token works once: of two equal requests, only one deletes it and goes on."""
	key = _token_key(token)
	value = frappe.cache.get_value(key, expires=True)
	if (
		not value
		or value["user"] != frappe.session.user
		or not frappe.cache.delete(frappe.cache.make_key(key))
	):
		frappe.throw(_("This confirmation was already used or has expired. Open the dialog again."))
	return value["apps"]
