"""The real operations of a run, through Frappe's and bench's own commands. No backup is made anywhere.

``uninstall-app`` and ``remove-app`` both make a backup unless they are told not to, so both always get ``--no-backup``. A
version of theirs without that option refuses the command, and then nothing was done.

Each piece of Frappe work runs in a forked child with a fresh connection. The runner itself never connects to a site, so no
hook or cached list of an app that is gone can stay in its memory.
"""

import json
import multiprocessing
import os
import shutil
import subprocess
import sys
import traceback
from contextlib import contextmanager
from pathlib import Path

import frappe

from rahparvaz.app_uninstall import disk, inventory, report
from rahparvaz.app_uninstall.policy import CORE_APPS, note

DURING_RUN = {
	"maintenance_mode": 1,
	"allow_reads_during_maintenance": 1,
	# In developer mode Frappe deletes an app's desktop icon files from its source together with the records. A directory
	# that stays for another site must keep them.
	"developer_mode": 0,
	# Frappe queues a job for every record it deletes and stops at 500, halfway through a large app.
	"max_queued_jobs": 100_000,
}
FORK_TIMEOUT = 900
SHOWN_OUTPUT = 500


class OperationError(Exception):
	"""An operation failed; ``note`` says which and why."""

	def __init__(self, message):
		super().__init__(message["text"].format(*message["args"]))
		self.note = message


class Bench:
	config_age = 65  # seconds; a running Frappe process reads the site's configuration again after 60

	def __init__(self, root, site, log_folder):
		self.root = Path(root).resolve()
		self.sites_path = self.root / "sites"
		self.site = site
		self.log_folder = Path(log_folder)

	# --- Looking ---

	def sites(self):
		"""``{site: installed apps, or None if it can't be read}`` for the whole bench."""
		return _fork("Reading the sites", inventory.read_sites, self.sites_path)

	def plan(self):
		return self._on_site(_plan, str(self.root), self.sites())

	def footprint(self, app):
		"""What is needed later to check that the app is gone: ``(its modules, its tables)``."""
		return self._on_site(_footprint, app)

	def leftovers(self, app, modules):
		"""What still ties the app to the site: a list of notes, empty when it is gone."""
		return self._on_site(_leftovers, app, modules)

	# --- The site ---

	def uninstall(self, app):
		"""``bench uninstall-app``: the app's doctypes with their records, modules, reports, fields and the rest of what it
		brought. Frappe's command reports some refusals only in its text, so the caller checks ``leftovers`` afterwards."""
		_refuse_core(app)
		command = [sys.executable, "-m", "frappe.utils.bench_helper", "frappe", "--site", self.site]
		self._command(
			[*command, "uninstall-app", app, "--yes", "--no-backup"], self.sites_path, f"uninstall-{app}"
		)

	def settle(self, app):
		"""What Frappe leaves for the next migrate: the app's scheduled jobs, and the users who had it as their start app."""
		self._on_site(_settle, app)

	@contextmanager
	def read_only(self):
		"""Nobody posts a document while an app that would check or number it is half gone. The scheduler waits too."""
		before = self._on_site(_switch_read_only)
		try:
			yield
		finally:
			try:
				self._on_site(_restore_config, before)
			except OperationError as error:
				raise OperationError(
					note(
						"The site is still read-only. Run on the server: bench --site {0} set-maintenance-mode off",
						self.site,
					)
				) from error

	# --- The bench ---

	def remove_directory(self, app):
		"""``bench remove-app``: the package, the directory and the entries in ``apps.txt`` and ``apps.json``."""
		_refuse_core(app)
		path = disk.app_directory(self.root, app)
		if path is None:
			raise OperationError(note("The directory of {0} was not there", app))
		bench = shutil.which("bench") or shutil.which("bench", path=str(Path.home() / ".local" / "bin"))
		if not bench:
			raise OperationError(note("The bench command was not found"))
		try:
			self._command([bench, "remove-app", app, "--no-backup"], self.root, f"remove-{app}")
			problems = self._remains(app, path)
			if problems:
				raise OperationError(note("{0} is still in {1}", app, ", ".join(problems)))
		except OperationError:
			self._unlist_broken(app)
			raise
		self._forget(app, path, bench)

	def _unlist_broken(self, app):
		"""``bench remove-app`` stopped halfway. Frappe imports every app of ``apps.txt`` for most of its commands, so one that
		can't be imported any more would break them for every site. No site has this app, so its line can go."""
		command = [
			sys.executable,
			"-P",
			"-c",
			"import importlib, sys; importlib.import_module(sys.argv[1])",
			app,
		]
		if not subprocess.run(command, cwd=self.root, capture_output=True).returncode:
			return
		listed = self.sites_path / "apps.txt"
		apps = listed.read_text(encoding="utf-8").split()
		if app in apps:
			temporary = listed.with_name(".apps.txt.tmp")
			temporary.write_text("\n".join(name for name in apps if name != app), encoding="utf-8")
			os.replace(temporary, listed)

	def _remains(self, app, path):
		apps_txt = (self.sites_path / "apps.txt").read_text(encoding="utf-8").split()
		apps_json = self.sites_path / "apps.json"
		states = json.loads(apps_json.read_text(encoding="utf-8") or "{}") if apps_json.exists() else {}
		found = {
			f"apps/{app}": os.path.lexists(path),
			"apps.txt": app in apps_txt,
			"apps.json": app in states,
		}
		return [place for place, is_there in found.items() if is_there]

	def _forget(self, app, path, bench):
		"""The link to the deleted directory's public files, and its entry in the list of apps that ``bench update`` leaves out."""
		assets = self.sites_path / "assets" / app
		if assets.is_symlink() and Path(os.readlink(assets)).is_relative_to(path):
			assets.unlink()
		excluded = self.sites_path / "excluded_apps.txt"
		if excluded.exists() and app in excluded.read_text(encoding="utf-8").split():
			self._command([bench, "include-app", app], self.root, f"include-{app}")

	def remove_copy(self, path):
		"""Delete one backup copy that ``disk`` found: an archived app directory or a partial database backup."""
		path = Path(path)
		allowed = (self.root / "archived" / "apps", self.sites_path / self.site / "private" / "backups")
		if path.is_symlink() or path.parent not in allowed:
			raise OperationError(note("{0} is not in a backup directory", path))
		if path.is_dir():
			shutil.rmtree(path)
		else:
			path.unlink()
		if os.path.lexists(path):
			raise OperationError(note("{0} is still there", path))

	# --- Telling ---

	def publish(self, state, user, entry):
		self._on_site(_publish, state, user, entry)

	def send_report(self, state, recipients):
		"""Send the email now, in this process: "Sent" or what else the Email Queue says. Raises when it can't be sent."""
		return self._on_site(_send_report, state, recipients)

	# --- Running things ---

	def _on_site(self, function, *args):
		name = function.__name__.strip("_").replace("_", " ")
		return _fork(name, _with_site, self.site, str(self.sites_path), function, args)

	def _command(self, command, folder, name):
		"""Run to the end, whatever happens elsewhere: a half-done uninstall is worse than a late one."""
		output = self.log_folder / f"{name}.log"
		with open(output, "ab") as file:
			result = subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=file, stderr=file)
		if result.returncode:
			raise OperationError(note("{0} failed: {1}", " ".join(command[-4:]), self.last_output(name)))

	def last_output(self, name):
		"""The last line a command wrote, where Frappe and bench give the reason. All of it stays in the run's folder."""
		path = self.log_folder / f"{name}.log"
		text = path.read_text(encoding="utf-8", errors="replace").strip() if path.exists() else ""
		return text.splitlines()[-1].strip()[-SHOWN_OUTPUT:] if text else ""


def _refuse_core(app):
	"""The plan never holds one of these. Should it ever, nothing happens."""
	if app in CORE_APPS:
		raise OperationError(note("{0} is a core app", app))


# --- In a forked child --------------------------------------------------------------------------


def _fork(name, function, *args):
	context = multiprocessing.get_context("fork")
	receiver, sender = context.Pipe(duplex=False)
	child = context.Process(target=_child, args=(sender, function, args))
	child.start()
	sender.close()
	try:
		if not receiver.poll(FORK_TIMEOUT):
			child.kill()
			raise OperationError(note("{0} took too long", name))
		done, value = receiver.recv()
	except EOFError as error:
		raise OperationError(note("{0} ended without an answer", name)) from error
	finally:
		receiver.close()
		child.join()
	if not done:
		raise OperationError(note("{0}", value))
	return value


def _child(sender, function, args):
	try:
		answer = (True, function(*args))
	except BaseException as error:
		traceback.print_exc()
		answer = (False, f"{type(error).__name__}: {error}")
	sender.send(answer)
	sender.close()


def _with_site(site, sites_path, function, args):
	frappe.init(site, sites_path=sites_path, force=True)
	try:
		frappe.connect()
		value = function(*args)
		frappe.db.commit()
		return value
	except BaseException:
		if frappe.db:
			frappe.db.rollback()
		raise
	finally:
		frappe.destroy()


def _plan(bench, sites):
	plan = inventory.site_plan(bench, sites)
	return plan.order, plan.skipped, inventory.requirements(plan.order)


def _footprint(app):
	return inventory.app_modules(app), inventory.app_tables(app)


def _leftovers(app, modules):
	found = []
	if app in frappe.get_installed_apps():
		found.append(note("It is still in the site's list of installed apps"))
	if app in (frappe.get_file_json(frappe.get_site_path("site_config.json")).get("installed_apps") or []):
		found.append(note("It is still in the site's configuration file"))
	remaining = frappe.get_all("Module Def", filters={"app_name": app, "custom": 0}, pluck="name")
	if remaining:
		found.append(note("Its modules are still there: {0}", ", ".join(remaining)))
	doctypes = frappe.get_all("DocType", filters={"module": ("in", modules)}, pluck="name") if modules else []
	if doctypes:
		found.append(note("{0} of its doctypes are still there", len(doctypes)))
	jobs = [
		method for method in frappe.get_all("Scheduled Job Type", pluck="method") if _belongs(method, app)
	]
	if jobs:
		found.append(note("{0} of its scheduled jobs are still there", len(jobs)))
	return found


def _belongs(method, app):
	return (method or "").startswith(f"{app}.")


def _settle(app):
	from frappe.core.doctype.scheduled_job_type.scheduled_job_type import sync_jobs

	sync_jobs()
	for user in frappe.get_all("User", filters={"default_app": app}, pluck="name"):
		frappe.db.set_value("User", user, "default_app", "")
	if frappe.db.get_single_value("System Settings", "default_app") == app:
		frappe.db.set_single_value("System Settings", "default_app", "")
	frappe.db.commit()
	frappe.clear_cache()


def _switch_read_only():
	from frappe.installer import update_site_config

	config = frappe.get_file_json(frappe.get_site_path("site_config.json"))
	before = {key: config.get(key) for key in DURING_RUN}
	for key, value in DURING_RUN.items():
		update_site_config(key, value)
	return before


def _restore_config(before):
	from frappe.installer import update_site_config

	for key, value in before.items():
		update_site_config(key, "None" if value is None else value)  # "None" takes the key out


def _publish(state, user, entry):
	if entry and frappe.db.exists("Activity Log", entry):
		values = {"content": report.html(state)}
		if state.get("finished_at"):
			values["status"] = "Success" if state["status"] == "Success" else "Failed"
			values["subject"] = report.subject_line(state)
		frappe.db.set_value("Activity Log", entry, values)
	frappe.publish_realtime(report.EVENT, state, user=user)


def _send_report(state, recipients):
	queue = frappe.sendmail(
		recipients=recipients,
		subject=report.SUBJECT,
		message=report.html(state),
		delayed=False,
		add_unsubscribe_link=0,
	)
	frappe.db.commit()  # sends it
	if not queue:
		return "Not queued"
	return frappe.db.get_value("Email Queue", queue.name, "status")
