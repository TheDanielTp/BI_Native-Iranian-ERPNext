"""The process that does the work: ``python -m rahparvaz.app_uninstall.runner <run folder> <lock>``.

``api.start`` launches it in a session of its own, so it goes on when the web server, the workers or ``bench start`` stop. It
deletes the app it belongs to, so everything it needs from this package is imported here, before the first operation, and
nothing is imported from it later.

One step finishes before the next begins. Between two steps it looks for a cancel request; a request never interrupts a step.
"""

import os
import signal
import sys
import time
import traceback

from rahparvaz.app_uninstall import disk, inventory, report
from rahparvaz.app_uninstall.bench_ops import Bench, OperationError
from rahparvaz.app_uninstall.folder import RunFolder, now
from rahparvaz.app_uninstall.policy import final_status, needed_by, note

STEPS_PER_APP = 3


class Run:
	def __init__(self, folder, bench):
		self.folder = folder
		self.bench = bench
		self.request = folder.request()
		self.state = folder.state()
		self.stop_signal = None
		self.requires = {}

	def stop(self, number, _frame):
		"""SIGTERM: treated as a cancel request, so the step in hand is finished."""
		self.stop_signal = {
			"by": f"the server (signal {number})",
			"at": now(),
			"stage": self.state.get("stage"),
		}

	# --- The whole run ---

	def execute(self):
		self.folder.log(
			"started",
			user=self.request["user"],
			site=self.request["site"],
			approved=self.request["apps"],
			backups="none are made",
		)
		try:
			order = self._prepare()
			if not order:
				raise OperationError(note("None of these apps can be uninstalled any more"))
			with self.bench.read_only():
				self._wait_until_read_only()
				self._go_through(order)
		except Exception as error:
			self._fail_run(error)
		self._finish()

	def _prepare(self):
		"""Look again at the site: only an app the administrator was shown, and that is still eligible, is taken."""
		self._stage(note("Checking the apps"))
		order, skipped, self.requires = self.bench.plan()
		order = [app for app in order if app in self.request["apps"]]
		self.state.update(status="Running", skipped=skipped, apps=[_result(app) for app in order])
		self.state.update(done=0, steps=len(order) * STEPS_PER_APP)
		for row in skipped:
			self.folder.log("skipped", app=row["app"], reason=report.english(row["reason"]))
		self._save()
		return order

	def _wait_until_read_only(self):
		"""Until every running web process has read the new configuration, somebody could still post a document while the app
		that checks it is half gone."""
		self._stage(note("Waiting until the whole server treats the site as read-only (about a minute)"))
		end = time.monotonic() + self.bench.config_age
		while time.monotonic() < end and not self._is_cancelled():
			time.sleep(1)

	def _go_through(self, order):
		blocked = {}
		for number, app in enumerate(order):
			result = self.state["apps"][number]
			if self._is_cancelled():
				result.update(status="Not started", error=note("The run was cancelled"))
			elif app in blocked:
				result.update(
					status="Not started",
					error=note("{0} needs it and could not be uninstalled", blocked[app]),
				)
				self.folder.log("not started", app=app, reason=report.english(result["error"]))
			else:
				tables = self._uninstall(app, result)
				if tables is None:
					blocked.update(dict.fromkeys(needed_by(app, self.requires), app))
				else:
					self._clean_up(app, result, tables)
			self.state["done"] = (number + 1) * STEPS_PER_APP
			self._save()

	# --- One app ---

	def _uninstall(self, app, result):
		"""The tables the app had on the site, or None if it could not be uninstalled."""
		result["status"] = "Uninstalling"
		self._stage(note("Uninstalling {0} from the site", app))
		try:
			modules, tables = self.bench.footprint(app)
			self.folder.log("uninstall begins", app=app, tables=len(tables))
			self._uninstall_or_finish(app)
			self.bench.settle(app)
			leftovers = self.bench.leftovers(app, modules)
			if leftovers:
				for left in leftovers:
					self.folder.log("still there", app=app, what=report.english(left))
				said = self.bench.last_output(f"uninstall-{app}")
				raise OperationError(note("{0}. The command said: {1}", report.english(leftovers[0]), said))
		except Exception as error:
			result.update(status="Failed", error=_reason(error))
			self.folder.log("uninstall failed", app=app, error=report.english(result["error"]))
			return None
		result.update(status="Uninstalled", directory={"status": "Waiting", "reason": None})
		self.folder.log("uninstalled and checked", app=app)
		self._step()
		return [f"tab{doctype}" for doctype in tables]

	def _uninstall_or_finish(self, app):
		"""A half-removed app still answers every document that is saved, without its tables, so nothing can be posted. Frappe's
		command goes on where it stopped, so a failure gets one more try before the site is given back."""
		try:
			self.bench.uninstall(app)
		except OperationError as error:
			self.folder.log("uninstall stopped, trying once more", app=app, error=str(error))
			self.bench.uninstall(app)

	def _clean_up(self, app, result, tables):
		"""The app is off the site. Its directory goes only if no site needs it and no work would be lost."""
		partial, unreadable = disk.partial_backups(self.bench.root, self.bench.site, tables)
		result["copies"]["kept"] += [
			{"path": str(path), "reason": note("It could not be read, so what it holds is unknown")}
			for path in unreadable
		]
		self._remove_copies(app, result, partial)
		if self._is_cancelled():
			result["directory"].update(status="Kept", reason=note("The run was cancelled"))
			return

		self._stage(note("Checking the directory of {0}", app))
		kept = self._why_keep_directory(app)
		if kept:
			result["directory"].update(kept)
			self.folder.log("directory kept", app=app, reason=report.english(kept["reason"]))
			return
		if self._is_cancelled():
			result["directory"].update(status="Kept", reason=note("The run was cancelled"))
			return
		self._stage(note("Deleting the directory of {0}", app))
		self.folder.log("directory removal begins", app=app)
		try:
			self.bench.remove_directory(app)
		except Exception as error:
			result["directory"].update(status="Failed", reason=_reason(error))
			self.folder.log("directory removal failed", app=app, error=report.english(_reason(error)))
			return
		result["directory"].update(status="Removed", reason=None)
		self.folder.log("directory removed and checked", app=app)
		self._step()

		self._stage(note("Deleting the backup copies of {0}", app))
		self._remove_copies(app, result, disk.archived_copies(self.bench.root, app))

	def _why_keep_directory(self, app):
		sites = self.bench.sites()
		users, unknown = inventory.users_of(app, sites, but=self.bench.site)
		if users:
			return {"status": "Kept", "in_use": True, "reason": note("Installed on {0}", ", ".join(users))}
		if unknown:
			return {
				"status": "Kept",
				"reason": note("These sites could not be checked: {0}", ", ".join(unknown)),
			}
		if app in (sites.get(self.bench.site) or [app]):
			return {"status": "Kept", "reason": note("This site could not be checked")}
		try:
			path = disk.app_directory(self.bench.root, app)
		except ValueError as error:
			return {"status": "Kept", "reason": note("{0}", error)}
		unsaved = disk.unsaved_work(path) if path else []
		if unsaved:
			return {"status": "Kept", "reason": note("{0}", "; ".join(map(report.english, unsaved)))}
		return None

	def _remove_copies(self, app, result, paths):
		for path in paths:
			if self._is_cancelled():
				result["copies"]["kept"].append({"path": str(path), "reason": note("The run was cancelled")})
				continue
			unsaved = disk.unsaved_work(path) if path.is_dir() else []
			try:
				if unsaved:
					raise OperationError(note("{0}", "; ".join(map(report.english, unsaved))))
				self.bench.remove_copy(path)
			except Exception as error:
				result["copies"]["kept"].append({"path": str(path), "reason": _reason(error)})
				self.folder.log(
					"backup copy kept", app=app, path=str(path), reason=report.english(_reason(error))
				)
			else:
				result["copies"]["removed"].append(str(path))
				self.folder.log("backup copy removed", app=app, path=str(path))
			self._save()

	# --- Cancelling ---

	def _is_cancelled(self):
		if self.state.get("cancelled"):
			return True
		request = self.folder.cancel_request() or self.stop_signal
		if not request:
			return False
		self.state["cancelled"] = request
		self.folder.log(
			"cancelled",
			by=request["by"],
			requested_at=request["at"],
			during=report.english(request.get("stage")),
			stopped_after=report.english(self.state.get("stage")),
		)
		self._save()
		return True

	# --- The end ---

	def _fail_run(self, error):
		traceback.print_exc()
		self.state["error"] = _reason(error)
		self.folder.log("the run failed", error=report.english(self.state["error"]))

	def _finish(self):
		late = None if self.state.get("cancelled") else self.folder.cancel_request()
		if late:
			self.folder.log(
				"the cancel request came after the last step", by=late["by"], requested_at=late["at"]
			)
		self.state.update(status=final_status(self.state), stage=None, finished_at=now())
		self.folder.drop_authorization()
		self.folder.log("ended", status=self.state["status"], failures=report.failures(self.state))
		self._save()
		self._send_report()

	def _send_report(self):
		"""The result is already final and saved: an email that fails changes nothing but this line of the log."""
		email = self.request["email"]
		if not email["enabled"]:
			self.state["email"] = {"status": "Off"}
			self.folder.log("email is switched off")
		else:
			try:
				status = self.bench.send_report(self.state, email["recipients"])
				self.state["email"] = {"status": status, "recipients": email["recipients"]}
				self.folder.log("email", status=status, recipients=email["recipients"])
			except Exception as error:
				self.state["email"] = {"status": "Failed", "error": _reason(error)}
				self.folder.log(
					"email failed", recipients=email["recipients"], error=report.english(_reason(error))
				)
		self._save()

	# --- Keeping the state ---

	def _stage(self, stage):
		self.state["stage"] = stage
		self.folder.log("stage", stage=report.english(stage))
		self._save()

	def _step(self):
		self.state["done"] += 1
		self._save()

	def _save(self):
		"""On the disk first. Telling the browser may fail without harm: the administrator can also ask for the state."""
		self.folder.save_state(self.state)
		try:
			self.bench.publish(self.state, self.request["user"], self.request.get("activity_log"))
		except Exception as error:
			self.folder.log("progress could not be shown", error=report.english(_reason(error)))


def _result(app):
	return {
		"app": app,
		"status": "Waiting",
		"error": None,
		"directory": {"status": "Kept", "reason": note("The app was not uninstalled")},
		"copies": {"removed": [], "kept": []},
	}


def _reason(error):
	return error.note if isinstance(error, OperationError) else note("{0}: {1}", type(error).__name__, error)


def main(folder_path, descriptor):
	os.set_inheritable(
		int(descriptor), False
	)  # the lock stays with this process, not with the commands it runs
	folder = RunFolder(folder_path)
	request = folder.request()
	run = Run(folder, Bench(request["bench"], request["site"], folder.path))
	signal.signal(signal.SIGTERM, run.stop)
	run.execute()


if __name__ == "__main__":
	main(*sys.argv[1:])
