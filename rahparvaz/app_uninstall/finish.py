"""Finish a run whose process died or that left something behind: on the server, when the page's own site is already gone.

``report.txt`` of the run names the whole command. It works from the copy of this package in the run's folder, so it doesn't
matter how much of the app is still there. It asks for the text with the server's name and for the database administrator.
"""

import getpass
import signal
import sys

from rahparvaz.app_uninstall import survey
from rahparvaz.app_uninstall.cleaning import Bench
from rahparvaz.app_uninstall.folder import RunFolder, RunLock
from rahparvaz.app_uninstall.policy import SUCCESS, confirmation, english
from rahparvaz.app_uninstall.runner import Run


def finish(folder, ask=input, ask_secret=getpass.getpass, make_bench=Bench, **options):
	"""Returns the finished run, or raises ``SystemExit`` with the reason."""
	bench = folder.request()["bench"]
	if folder.state()["status"] == SUCCESS:
		raise SystemExit("This run is already finished.")
	lock = RunLock(bench)
	if not lock.take():
		raise SystemExit("A run is still going on.")
	try:
		plan = survey.look(bench)
		if plan["blockers"]:
			raise SystemExit("\n".join(map(english, plan["blockers"])))
		print(f"Still there on {plan['host']}, in {bench}:")
		for name in [
			*(f"site {site['name']} with database {site['database']['name']}" for site in plan["sites"]),
			*(f"custom app {row['app']}" for row in plan["apps"]),
			*(f"changes in {row['app']}" for row in plan["changed"]),
			*plan["others"],
			*plan["backups_outside"],
			"names of deleted sites and apps in lists, settings and logs",
		]:
			print(f"  - {name}")
		if ask(f"Type {confirmation(plan['host'])} to delete it: ") != confirmation(plan["host"]):
			raise SystemExit("Nothing was done.")
		database = {}
		if plan["sites"]:
			database = {
				"login": ask("Database administrator [root]: ") or "root",
				"password": ask_secret("Password of the database administrator: "),
			}
		folder.go_on(survey.fingerprint(plan))
		run = Run(folder, make_bench(bench, folder.path), {"database": database, "mail": None}, **options)
		signal.signal(signal.SIGTERM, run.stop)
		signal.signal(signal.SIGINT, run.stop)
		signal.signal(signal.SIGHUP, signal.SIG_IGN)  # a lost connection to the server doesn't end it
		run.execute()
		return run
	finally:
		lock.let_go()


if __name__ == "__main__":
	finish(RunFolder(sys.argv[1]))
	print((RunFolder(sys.argv[1]).path / "report.txt").read_text(encoding="utf-8"))
