"""The process that does the work: ``python -m rahparvaz.app_uninstall.runner <run folder> <lock>``.

``api.start`` launches it in a session of its own, so it goes on when the web server stops. It deletes the site it was started
from and the app it belongs to, so everything it needs is imported here, before the first operation, and Frappe is never
loaded. It gets the database administrator's password and the email account through its standard input.

One step finishes before the next begins. Between two steps it looks for a cancel request; a request never interrupts a step.
"""

import json
import os
import signal
import sys
import traceback

from rahparvaz.app_uninstall import mail, report, survey
from rahparvaz.app_uninstall.cleaning import Bench, CleaningError
from rahparvaz.app_uninstall.database import DatabaseError, Server, place
from rahparvaz.app_uninstall.folder import RunFolder, RunLock, now
from rahparvaz.app_uninstall.policy import RUNNING, SUCCESS, english, final_status, note


class Stopped(Exception):
	"""The run ends here: it was cancelled, or going on would leave a site that no longer works."""


class Run:
	def __init__(self, folder, bench, credentials, server=Server):
		self.folder = folder
		self.bench = bench
		self.request = folder.request()
		self.state = folder.state()
		self.credentials = credentials
		self.server = server
		self.servers = {}
		self.dropped = {}
		self.plan = None
		self.stop_signal = None

	def stop(self, number, _frame):
		"""SIGTERM: treated as a cancel request, so the step in hand is finished."""
		self.stop_signal = {"by": f"the server (signal {number})", "at": now()}

	# --- The whole run ---

	def execute(self):
		self.folder.log("started", user=self.request["user"], address=self.request.get("address"))
		self.state.update(bench=self.request["bench"], address=self.request.get("address"), done=0, steps=1)
		try:
			self._check()
			self._delete_everything()
		except Stopped:
			pass
		except Exception as error:
			self._fail(error)
		finally:
			for server in self.servers.values():
				server.close()
		self._finish()

	def _check(self):
		"""Nothing is deleted before every one of these checks has passed."""
		self._stage(note("Checking the bench, the databases and the rights"))
		self.plan = plan = survey.look(self.bench.root)
		if plan["blockers"]:
			raise CleaningError(plan["blockers"][0])
		if survey.fingerprint(plan) != self.request["fingerprint"]:
			raise CleaningError(note("The bench has changed since the list was shown. Nothing was deleted"))
		locked = self.bench.cannot_delete([*self._site_names(), *self._app_names(), *plan["others"], "logs"])
		if locked:
			raise CleaningError(
				note(
					"{0} directories belong to another user, for example {1}. Run on the server: sudo chown -R {2} {3}",
					len(locked),
					locked[0],
					os.environ.get("USER") or os.getuid(),
					self.bench.root,
				)
			)
		doomed = {}
		for site in plan["sites"]:
			doomed.setdefault(place(site["database"]), []).append(site["database"])
		for where, databases in doomed.items():
			self.servers[where] = self.server(databases[0], **self.credentials["database"])
			self.servers[where].check([database["name"] for database in databases])

	def _delete_everything(self):
		"""The site of the browser goes as late as possible: with it go the page, its progress and its cancel button. The
		backups outside go before the sites, because only a site's settings tell where they are."""
		plan, own = self.plan, self.request["site"]
		kept = {row["app"] for row in plan["kept_apps"]}
		# The page needs its built files for as long as its site is there.
		built = [name for name in plan["others"] if name.startswith("sites/assets/")]
		steps = [(self._delete_path, name) for name in plan["others"] if name not in built]
		steps += [(self._delete_backup, path) for path in plan["backups_outside"]]
		steps += [
			(self._delete_site, site) for site in sorted(plan["sites"], key=lambda site: site["name"] == own)
		]
		steps += [(self._delete_packages, [row["app"] for row in plan["apps"]])]
		steps += [(self._delete_path, name) for name in [*built, *self._app_names()]]
		steps += [(self._put_back, row["app"]) for row in plan["changed"]]
		steps += [
			(self._clean, "clean_lists", kept),
			(self._clean, "clean_settings", plan["settings"]),
			(self._clean, "clean_assets", kept),
			(self._clean, "clean_redis", plan["sites"]),
			(self._renew_nginx,),
			(self._clean, "empty_logs"),
		]
		self.state.update(status=RUNNING, steps=len(steps))
		self.folder.write_report(report.text(self.state))  # so that there is one if this process dies
		self.state["untouched"] = [
			note("{0}, which {1} led to", row["target"], row["link"]) for row in plan["links"]
		] + [
			note("Backups that were copied to another place, for example another computer or a cloud service")
		]
		for step, *arguments in steps:
			self._stop_if_cancelled()
			step(*arguments)
			self.state["done"] += 1
			self._save()
		self._look_again()

	def _site_names(self):
		return [f"sites/{site['name']}" for site in self.plan["sites"]]

	def _app_names(self):
		return [f"apps/{row['app']}" for row in self.plan["apps"]]

	# --- The steps ---

	def _delete_site(self, site):
		name, database = site["name"], site["database"]
		self._stage(note("Deleting the site {0} with its database", name))
		where = place(database)
		try:
			dropped = self.dropped.setdefault(where, set())
			account_is_gone = self.servers[where].drop(database["name"], database["user"], dropped)
		except DatabaseError as error:
			# The site still works. Without its database gone, the apps it needs can't go either.
			self._failed(note("The site {0} was not deleted: {1}", name, error))
			raise Stopped from error
		dropped.add(database["name"])
		self._deleted(note("Database {0} of {1}", database["name"], name))
		if not account_is_gone:
			self.state["untouched"].append(
				note("The database account {0}: it has rights beyond the deleted databases", database["user"])
			)
		self._try(
			lambda: self.bench.delete(f"sites/{name}"), note("Site {0} with its files and backups", name)
		)
		# Now, because a run that goes on after a cancel no longer knows this site.
		self._try(lambda: self.bench.clean_redis([site]), None)

	def _delete_path(self, name):
		self._stage(note("Deleting {0}", name))
		self._try(lambda: self.bench.delete(name), note("{0}", name))

	def _delete_backup(self, path):
		self._stage(note("Deleting {0}", path))
		self._try(lambda: self.bench.delete_backup_outside(path), note("{0}", path))

	def _delete_packages(self, apps):
		self._stage(note("Uninstalling the Python packages of the custom apps"))
		try:
			for name in self.bench.uninstall_packages(apps):
				self._deleted(note("Python package {0}", name))
		except Exception as error:
			self._failed(_reason(error))

	def _put_back(self, app):
		self._stage(note("Putting {0} back to what Frappe published", app))
		self._try(lambda: self.bench.put_back(app), note("Changes that were made to {0}", app))

	def _clean(self, operation, *arguments):
		self._stage(note("Removing what still names the deleted sites and apps"))
		self._try(lambda: getattr(self.bench, operation)(*arguments), None)

	def _renew_nginx(self):
		def renew():
			self.state["has_nginx"] = self.bench.renew_nginx()

		self._stage(note("Removing what still names the deleted sites and apps"))
		self._try(renew, None)

	def _look_again(self):
		"""The same look as before the run. Now it must find nothing."""
		self._stage(note("Checking that nothing is left"))
		plan = survey.look(self.bench.root)
		left = [*plan["blockers"]]
		left += [note("Site {0}", site["name"]) for site in plan["sites"]]
		left += [note("{0}", f"apps/{row['app']}") for row in plan["apps"]]
		left += [note("Changes in apps/{0}", row["app"]) for row in plan["changed"]]
		left += [note("{0}", name) for name in [*plan["others"], *plan["backups_outside"]]]
		left += [note("The setting {0} in common_site_config.json", name) for name in plan["settings"]]
		names = [site["name"] for site in self.plan["sites"]] + [row["app"] for row in self.plan["apps"]]
		left += [
			note("{0} still names {1}", file, name) for file, name in self.bench.still_named_in_config(names)
		]
		for site in self.plan["sites"]:
			if self.servers[place(site["database"])].exists(site["database"]["name"]):
				left.append(note("Database {0} of {1}", site["database"]["name"], site["name"]))
		self.state.update(remaining=left, is_empty=not plan["sites"] and not plan["apps"])

	def _try(self, operation, what):
		"""One thing that can't be deleted doesn't keep the others."""
		try:
			operation()
		except Exception as error:
			self._failed(
				note("{0}: {1}", english(what) or self.state["stage"]["text"], english(_reason(error)))
			)
		else:
			if what:
				self._deleted(what)

	def _deleted(self, what):
		self.state["deleted"].append(what)
		self._save()
		self.folder.log("deleted", what=english(what))

	def _failed(self, why):
		self.state["failures"].append(why)
		self.folder.log("failed", why=english(why))

	# --- Cancelling ---

	def _stop_if_cancelled(self):
		request = self.folder.cancel_request() or self.stop_signal
		if request:
			self.state["cancelled"] = request
			self.folder.log("cancelled", by=request["by"], requested_at=request["at"])
			raise Stopped

	# --- The end ---

	def _fail(self, error):
		if not isinstance(error, (CleaningError, DatabaseError)):
			traceback.print_exc()
		self._failed(_reason(error))

	def _finish(self):
		self.state.update(status=final_status(self.state), stage=None, finished_at=now())
		self.folder.drop_authorization()
		is_empty = self.state.get("is_empty")
		if is_empty:
			RunLock(self.bench.root).remove()
			self.state["restart"] = "Requested"
		if self.state["status"] == SUCCESS:
			self.folder.remove_program()
		self.folder.log("ended", status=self.state["status"])
		self._save()
		self.folder.write_report(report.text(self.state))
		self._send_report()
		if is_empty:
			self._restart()

	def _restart(self):
		"""The very last step: some servers end this process together with the ones they restart."""
		try:
			self.state["restart"] = "Done" if self.bench.restart() else "Not managed"
			# Until then the old processes still answered, and may have cached the names of the deleted apps again.
			self.bench.clean_redis(self.plan["sites"])
		except Exception as error:
			self.state["restart"] = "Failed"
			self.folder.log("restart failed", why=english(_reason(error)))
		self._save()
		self.folder.write_report(report.text(self.state))

	def _send_report(self):
		"""The result is already final and saved: an email that fails changes nothing but this line."""
		email = self.request["email"]
		if not email["enabled"] or not self.credentials.get("mail"):
			self.state["email"] = {"status": "Off"}
		else:
			try:
				mail.send(
					self.credentials["mail"], email["recipients"], report.SUBJECT, report.text(self.state)
				)
				self.state["email"] = {"status": "Sent"}
			except Exception as error:
				# Only its kind: a mail server's answer may quote what it was sent.
				self.state["email"] = {"status": "Failed", "error": note("{0}", type(error).__name__)}
		self.folder.log("email", **self.state["email"])
		self._save()

	# --- Keeping the state ---

	def _stage(self, stage):
		self.state["stage"] = stage
		self.folder.log("stage", stage=english(stage))
		self._save()

	def _save(self):
		self.folder.save_state(self.state)


def _reason(error):
	if isinstance(error, CleaningError):
		return error.note
	return (
		note("{0}", error)
		if isinstance(error, DatabaseError)
		else note("{0}: {1}", type(error).__name__, error)
	)


def main(folder_path, descriptor):
	os.set_inheritable(
		int(descriptor), False
	)  # the lock stays with this process, not with the commands it runs
	credentials = json.load(sys.stdin)
	folder = RunFolder(folder_path)
	run = Run(folder, Bench(folder.request()["bench"], folder.path), credentials)
	signal.signal(signal.SIGTERM, run.stop)
	run.execute()


if __name__ == "__main__":
	main(*sys.argv[1:])
