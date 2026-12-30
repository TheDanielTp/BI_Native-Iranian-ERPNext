"""What the browser may call. Each function first checks who asks; nothing here deletes anything.

Starting a run takes, in this order: the user Administrator in a session of their own, a one-time code from the server's command
line, the typed confirmation with the server's name, an uninstall password that is not the temporary one, a bench that is still
as it was shown, the database administrator's password, a one-time token from the preview, and the bench's only run lock. The
browser never names a site, an app or a path.
"""

import functools
import json
import os
import secrets
import subprocess
import sys
from urllib.parse import unquote

import frappe
from frappe import _
from frappe.utils import cint, get_bench_path

from rahparvaz.app_uninstall import mail, server_code, survey
from rahparvaz.app_uninstall import password as uninstall_password
from rahparvaz.app_uninstall.database import DatabaseError, Server, place
from rahparvaz.app_uninstall.folder import RunFolder, RunLock
from rahparvaz.app_uninstall.policy import ACTIVE, confirmation

ADMINISTRATOR = "Administrator"
TOKEN_SECONDS = 15 * 60


def require_administrator():
	"""The user Administrator, signed in with this browser. No role is enough, because every site of the bench is at stake.

	Refused, although Frappe calls the user Administrator then: API keys and bearer tokens, a session in which somebody
	impersonates Administrator, server scripts and background jobs.
	"""
	if not _is_administrator():
		frappe.throw(
			_("Only the user Administrator, signed in with their own password, may do this."),
			frappe.PermissionError,
		)


def _is_administrator():
	request, session = getattr(frappe.local, "request", None), frappe.session
	return bool(
		request
		and not frappe.flags.in_safe_exec
		and not request.headers.get("Authorization")
		and session.user == ADMINISTRATOR
		and session.sid == unquote(request.cookies.get("sid") or "")
		and session.data.get("user") == ADMINISTRATOR  # only a session that began with a login has it
		and not session.data.get("impersonated_by")
	)


def takes_secrets(function):
	"""For a function whose arguments hold passwords or the code. In developer mode Frappe writes the arguments of every call into its
	error report, so there is none for this request."""

	@functools.wraps(function)
	def call(*args, **kwargs):
		for name in [name for name in frappe.form_dict if "password" in name or name == "code"]:
			frappe.form_dict.pop(name)
		try:
			return function(*args, **kwargs)
		except Exception as error:
			error.skip_error_log = True
			raise

	return call


# --- Looking ------------------------------------------------------------------------------------


@frappe.whitelist()
def access():
	"""For the form: may this user see the button, and is a run active?"""
	if not _is_administrator():
		return {"allowed": False}
	return {"allowed": True, "active": _active_run()}


@frappe.whitelist(methods=["POST"])
def preview():
	"""What a run would delete now, and the token to start exactly that."""
	require_administrator()
	plan = survey.look(get_bench_path())
	if not plan["blockers"]:
		plan["token"] = _new_token(survey.fingerprint(plan))
		plan["losses"] = survey.losses(plan)
	account, problem = mail.outgoing_account()
	return {
		**plan,
		"site": frappe.local.site,
		"confirmation": confirmation(plan["host"]),
		"temporary_password": uninstall_password.is_temporary(),
		"email": {**_email_settings(), "ready": bool(account), "problem": problem},
		"active": _active_run(),
	}


@frappe.whitelist()
def status(run_id: str):
	require_administrator()
	return _shown(_find(run_id))


# --- Starting -----------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@takes_secrets
def start(
	token: str,
	code: str,
	confirmation: str,
	password: str,
	database_login: str,
	database_password: str,
	accept_losses: int = 0,
):
	require_administrator()
	bench = get_bench_path()
	# First, so that without it no password can be tried here.
	if not server_code.is_right(bench, code):
		_refuse_code()
	plan = survey.look(bench)
	_check_confirmation(confirmation, plan["host"])
	if uninstall_password.is_temporary():
		frappe.throw(_("Set an uninstall password of your own first. The temporary one can't start this."))
	uninstall_password.check(password, "start")

	if plan["blockers"]:
		blocker = plan["blockers"][0]
		frappe.throw(_(blocker["text"]).format(*blocker["args"]))
	approved = survey.fingerprint(plan)
	if _approved_by(token) != approved:
		frappe.throw(
			_("The bench has changed, or this list was already used or is too old. Open the dialog again.")
		)
	if survey.losses(plan) and not cint(accept_losses):
		frappe.throw(_("Some code exists only on this server. Agree to lose it, or save it first."))
	_check_database_administrator(plan, database_login, database_password)
	lock = RunLock(bench)
	if not lock.take():
		frappe.throw(_("This bench is already being emptied."))
	try:
		_use(token)
		if not server_code.use(bench, code):
			_refuse_code()
		folder = _create_run(bench, plan, approved)
		account, _problem = mail.outgoing_account()
		credentials = {"database": {"login": database_login, "password": database_password}, "mail": account}
		_launch(folder, lock, json.dumps(credentials))
	finally:
		lock.let_go()
	uninstall_password.audit("started", run=folder.path.name, sites=[site["name"] for site in plan["sites"]])
	return _shown(folder)


def _refuse_code():
	uninstall_password.audit("wrong server code")
	frappe.throw(
		_(
			"The code from the server is not correct, was already used or is too old. Get a new one with {0}."
		).format("bench new-reset-code")
	)


def _check_confirmation(typed, host):
	if typed != confirmation(host):
		frappe.throw(_("Type {0} to confirm.").format(confirmation(host)))


def _check_database_administrator(plan, login, password):
	"""Before the run starts, on every server that has a database of this bench. The run checks it again itself."""
	doomed = {}
	for site in plan["sites"]:
		doomed.setdefault(place(site["database"]), []).append(site["database"])
	with uninstall_password.counted_attempt("start", "database password"):
		for databases in doomed.values():
			try:
				server = Server(databases[0], login, password)
				try:
					server.check([database["name"] for database in databases])
				finally:
					server.close()
			except DatabaseError as error:
				raise uninstall_password.WrongPassword(str(error)) from None


def _create_run(bench, plan, approved):
	return RunFolder.create(
		bench,
		{
			"site": frappe.local.site,
			"host": plan["host"],
			"user": frappe.session.user,
			"address": getattr(frappe.local, "request_ip", None),
			"fingerprint": approved,
			"email": _email_settings(),
		},
		uninstall_password.stored_hash(),
	)


def _launch(folder, lock, credentials):
	"""In a session of its own: it outlives this request and the web server. It inherits the lock, and reads the passwords from
	a pipe, so that they are in no file, no command line and no environment."""
	module = "rahparvaz.app_uninstall.runner"
	command = [sys.executable, "-P", "-m", module, str(folder.path), str(lock.descriptor)]
	try:
		with open(folder.path / "process.log", "ab") as output:
			process = subprocess.Popen(
				command,
				cwd=os.path.join(folder.request()["bench"], "sites"),
				stdin=subprocess.PIPE,
				stdout=output,
				stderr=output,
				start_new_session=True,
				pass_fds=(lock.descriptor,),
			)
		with process.stdin as pipe:
			pipe.write(credentials.encode())
	except OSError:
		folder.discard()
		raise


# --- Cancelling ---------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@takes_secrets
def cancel(run_id: str, password: str):
	"""Leave a request for the runner. It finishes the step it is in and begins no other."""
	require_administrator()
	folder = _find(run_id)
	expected = folder.password_hash()
	if not expected or not _is_active(folder):
		frappe.throw(_("This run has already ended."))
	uninstall_password.check(password, "cancel", expected)
	first = folder.request_cancel(frappe.session.user)
	uninstall_password.audit("cancel requested", run=run_id, first=first)
	return _shown(folder)


# --- The password -------------------------------------------------------------------------------


@frappe.whitelist()
def password_is_temporary():
	require_administrator()
	return uninstall_password.is_temporary()


@frappe.whitelist(methods=["POST"])
@takes_secrets
def change_password(current_password: str, password: str):
	require_administrator()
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
	return folder.state()["status"] in ACTIVE and RunLock(get_bench_path()).is_held()


def _active_run():
	folder = RunFolder.latest(get_bench_path(), frappe.local.site)
	return _shown(folder) if folder and _is_active(folder) else None


def _shown(folder):
	state = folder.state()
	if state["status"] in ACTIVE and not _is_active(folder):
		# Read again: it may have ended between the two looks.
		state = folder.state()
		if state["status"] in ACTIVE:
			state["status"] = "Interrupted"
	state["cancel_requested"] = (folder.path / "cancel.json").exists()
	state["report"] = str(folder.path / "report.txt")
	return state


def _email_settings():
	settings = frappe.get_single(uninstall_password.SETTINGS)
	recipients = settings.addresses()
	return {"enabled": bool(cint(settings.send_email) and recipients), "recipients": recipients}


def _token_key(token):
	return f"custom_app_uninstall_token:{token}"


def _new_token(approved):
	token = secrets.token_urlsafe(32)
	value = {"sid": frappe.session.sid, "approved": approved}
	frappe.cache.set_value(_token_key(token), value, expires_in_sec=TOKEN_SECONDS)
	return token


def _approved_by(token):
	"""What the user saw in this same session, or None."""
	value = frappe.cache.get_value(_token_key(token), expires=True)
	return value["approved"] if value and value["sid"] == frappe.session.sid else None


def _use(token):
	"""A token works once: of two equal requests, only one deletes it and goes on."""
	if not frappe.cache.delete(frappe.cache.make_key(_token_key(token))):
		frappe.throw(
			_("The bench has changed, or this list was already used or is too old. Open the dialog again.")
		)
