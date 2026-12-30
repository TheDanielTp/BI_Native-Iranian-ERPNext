"""A whole run on a temporary bench: order, directories, failures, cancelling, backups and the email.

Run without a site: ``env/bin/python -m unittest rahparvaz.app_uninstall.test_runner``.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

import frappe
from frappe import installer

from rahparvaz.app_uninstall import bench_ops, report
from rahparvaz.app_uninstall.fake_bench import (
	CORE,
	OWN_APP,
	PAYROLL,
	SITE,
	TemporaryBench,
	events,
	git,
	new_run,
)


class RunCase(unittest.TestCase):
	sites = None

	def setUp(self):
		self.bench = TemporaryBench(
			{site: list(apps) for site, apps in self.sites.items()} if self.sites else None
		)
		self.addCleanup(self.bench.remove)

	def result(self, run, app):
		return next(row for row in run.state["apps"] if row["app"] == app)

	def assertUntouched(self, *apps):
		for app in apps:
			self.assertTrue((self.bench.app(app) / app / "hooks.py").is_file(), app)


class TestWholeRun(RunCase):
	def test_every_custom_app_goes_and_nothing_else(self):
		self.bench.archive(PAYROLL)
		run = new_run(self.bench)
		run.execute()
		self.assertEqual(run.state["status"], "Success")
		self.assertEqual(self.bench.sites[SITE], CORE)
		self.assertUntouched(*CORE)
		self.assertFalse(self.bench.app(PAYROLL).exists() or self.bench.app(OWN_APP).exists())
		self.assertEqual(os.listdir(self.bench.root / "archived" / "apps"), [])
		self.assertEqual(len(self.result(run, PAYROLL)["copies"]["removed"]), 1)
		self.assertFalse(run.bench.is_read_only)

	def test_the_app_that_needs_the_other_goes_first_with_its_directory(self):
		run = new_run(self.bench)
		run.execute()
		done = [(event["event"], event["app"]) for event in events(run) if "checked" in event["event"]]
		self.assertEqual(
			done,
			[
				("uninstalled and checked", PAYROLL),
				("directory removed and checked", PAYROLL),
				("uninstalled and checked", OWN_APP),
				("directory removed and checked", OWN_APP),
			],
		)

	def test_an_app_the_administrator_was_not_shown_is_not_taken(self):
		run = new_run(self.bench, apps=[PAYROLL])
		run.execute()
		self.assertIn(OWN_APP, self.bench.sites[SITE])
		self.assertUntouched(OWN_APP)

	def test_a_second_run_does_nothing(self):
		new_run(self.bench).execute()
		again = new_run(self.bench)
		again.execute()
		self.assertEqual(again.state["status"], "Failed")
		self.assertIn("None of these apps", report.english(again.state["error"]))
		self.assertEqual(again.bench.commands, [])
		self.assertUntouched(*CORE)

	def test_the_log_names_who_when_and_every_result(self):
		run = new_run(self.bench)
		run.execute()
		log = events(run)
		self.assertEqual((log[0]["event"], log[0]["user"]), ("started", "admin@example.com"))
		self.assertEqual({event["app"] for event in log if event["event"] == "skipped"}, set(CORE))
		self.assertTrue(all(event["at"] for event in log))
		self.assertEqual([event["status"] for event in log if event["event"] == "ended"], ["Success"])

	def test_the_links_to_a_deleted_directory_go_and_other_links_stay(self):
		assets = self.bench.root / "sites" / "assets"
		(assets / PAYROLL).symlink_to(self.bench.app(PAYROLL) / PAYROLL / "public")
		(assets / "hrms").symlink_to(self.bench.app("hrms") / "hrms" / "public")
		new_run(self.bench).execute()
		self.assertEqual([path.name for path in assets.iterdir()], ["hrms"])


class TestSharedApp(RunCase):
	sites: ClassVar = {SITE: [*CORE, OWN_APP, PAYROLL], "two.localhost": [*CORE, OWN_APP]}

	def test_the_directory_of_an_app_another_site_uses_stays(self):
		copy = self.bench.archive(OWN_APP)
		run = new_run(self.bench)
		run.execute()
		self.assertNotIn(OWN_APP, self.bench.sites[SITE])
		self.assertIn(OWN_APP, self.bench.sites["two.localhost"])
		self.assertUntouched(OWN_APP)
		self.assertTrue(copy.exists())
		self.assertEqual(
			report.english(self.result(run, OWN_APP)["directory"]["reason"]), "Installed on two.localhost"
		)
		self.assertFalse(self.bench.app(PAYROLL).exists())
		self.assertEqual(run.state["status"], "Success")

	def test_a_site_that_cannot_be_read_keeps_every_directory(self):
		run = new_run(self.bench)
		run.bench.unreadable = {"two.localhost"}
		run.execute()
		self.assertUntouched(OWN_APP, PAYROLL)
		self.assertEqual(self.bench.sites[SITE], CORE)
		self.assertEqual(run.state["status"], "Partial")


class TestUnsavedWork(RunCase):
	def test_the_directory_stays_and_the_report_says_why(self):
		git(self.bench.app(PAYROLL), "commit", "--allow-empty", "-m", "only here")
		run = new_run(self.bench)
		run.execute()
		self.assertUntouched(PAYROLL)
		self.assertNotIn(PAYROLL, self.bench.sites[SITE])
		self.assertEqual(run.state["status"], "Partial")
		self.assertIn("1 commits are not on a remote", report.html(run.state))
		self.assertFalse(self.bench.app(OWN_APP).exists())


class TestFailures(RunCase):
	def test_what_the_failed_app_needs_is_left_alone(self):
		run = new_run(self.bench)
		run.bench.failing = {PAYROLL}
		run.execute()
		self.assertEqual(self.bench.sites[SITE], [*CORE, OWN_APP, PAYROLL])
		self.assertUntouched(PAYROLL, OWN_APP)
		self.assertEqual(self.result(run, OWN_APP)["status"], "Not started")
		self.assertEqual(run.state["status"], "Failed")
		self.assertIn("the database said no", report.html(run.state))
		self.assertFalse(run.bench.is_read_only)

	def test_an_uninstall_that_stopped_halfway_is_finished_by_a_second_try(self):
		run = new_run(self.bench)
		tries = []

		def stop_the_first(command):
			if "uninstall-app" in command and OWN_APP in command:
				tries.append(command)
				if len(tries) == 1:
					raise bench_ops.OperationError({"text": "too many jobs", "args": []})

		run.bench.before_command = stop_the_first
		run.execute()
		self.assertEqual((len(tries), run.state["status"]), (2, "Success"))
		self.assertTrue(any("once more" in event["event"] for event in events(run)))

	def test_the_report_says_how_to_finish_an_app_that_failed_twice(self):
		run = new_run(self.bench)
		run.bench.failing = {OWN_APP}
		run.execute()
		self.assertIn(
			f"bench --site {SITE} uninstall-app {OWN_APP} --yes --no-backup", report.html(run.state)
		)

	def test_only_the_reason_is_shown_and_the_rest_stays_in_the_log(self):
		run = new_run(self.bench)
		(run.folder.path / "x.log").write_text("Traceback\n  File 1\n\nToo many jobs. Try later.\n\n")
		self.assertEqual(run.bench.last_output("x"), "Too many jobs. Try later.")
		self.assertEqual(run.bench.last_output("never ran"), "")

	def test_an_app_that_has_nothing_to_do_with_it_goes_on(self):
		run = new_run(self.bench, requires={})
		run.bench.failing = {PAYROLL}
		run.execute()
		self.assertEqual(self.bench.sites[SITE], [*CORE, PAYROLL])
		self.assertUntouched(PAYROLL)
		self.assertEqual(run.state["status"], "Partial")

	def test_a_command_that_only_says_it_succeeded_is_not_believed(self):
		run = new_run(self.bench)
		run.bench.surviving = {PAYROLL}
		run.execute()
		self.assertEqual(self.result(run, PAYROLL)["status"], "Failed")
		self.assertUntouched(PAYROLL, OWN_APP)

	def test_a_directory_that_is_still_there_is_not_called_removed(self):
		run = new_run(self.bench)
		command = run.bench._command

		def refuse(args, folder, name):
			if "remove-app" not in args:
				command(args, folder, name)

		run.bench._command = refuse
		run.execute()
		directory = self.result(run, PAYROLL)["directory"]
		self.assertEqual(directory["status"], "Failed")
		self.assertIn("apps.txt", report.english(directory["reason"]))
		self.assertUntouched(PAYROLL)
		self.assertEqual(run.state["status"], "Partial")

	def test_a_removal_that_stops_halfway_does_not_break_the_bench_for_other_sites(self):
		"""Frappe imports every app of apps.txt; one that is no longer there would stop its commands on every site."""
		run = new_run(self.bench)
		command = run.bench._command

		def stop_halfway(args, folder, name):
			if "remove-app" not in args:
				return command(args, folder, name)
			shutil.rmtree(self.bench.app(args[2]) / args[2])
			raise bench_ops.OperationError({"text": "interrupted", "args": []})

		run.bench._command = stop_halfway
		run.execute()
		self.assertEqual(self.result(run, PAYROLL)["directory"]["status"], "Failed")
		listed = (self.bench.root / "sites" / "apps.txt").read_text().split()
		self.assertNotIn(PAYROLL, listed)
		self.assertTrue(set(CORE) <= set(listed))

	def test_a_core_app_is_refused_even_if_a_plan_held_it(self):
		run = new_run(self.bench)
		for app in CORE:
			for operation in (run.bench.uninstall, run.bench.remove_directory):
				with self.assertRaises(bench_ops.OperationError):
					operation(app)
		self.assertEqual(run.bench.commands, [])
		self.assertUntouched(*CORE)

	def test_progress_that_cannot_be_shown_does_not_stop_the_run(self):
		run = new_run(self.bench)
		run.bench.publish = lambda *args: 1 / 0
		run.execute()
		self.assertEqual(run.state["status"], "Success")


class TestCancel(RunCase):
	def cancel_when(self, run, word, app):
		"""The request arrives while the command with this word and app is running."""

		def during(command):
			if word in command and app in command:
				run.folder.request_cancel("boss@example.com", run.folder.state()["stage"])

		run.bench.before_command = during

	def test_before_the_first_app(self):
		run = new_run(self.bench)
		run.folder.request_cancel("boss@example.com", None)
		run.execute()
		self.assertEqual(run.state["status"], "Cancelled")
		self.assertEqual(run.bench.commands, [])
		self.assertUntouched(PAYROLL, OWN_APP)

	def test_while_the_server_turns_read_only(self):
		run = new_run(self.bench)
		run.bench.config_age = 60
		wait = run.bench.read_only

		def cancelled_at_once():
			run.folder.request_cancel("boss@example.com", None)
			return wait()

		run.bench.read_only = cancelled_at_once
		run.execute()
		self.assertEqual((run.state["status"], run.bench.commands), ("Cancelled", []))

	def test_the_running_step_is_finished_and_no_other_begins(self):
		run = new_run(self.bench)
		self.cancel_when(run, "uninstall-app", PAYROLL)
		run.execute()
		self.assertEqual(self.result(run, PAYROLL)["status"], "Uninstalled")
		self.assertUntouched(PAYROLL, OWN_APP)
		self.assertIn(OWN_APP, self.bench.sites[SITE])
		self.assertEqual(run.state["status"], "Cancelled")
		self.assertFalse(run.bench.is_read_only)

	def test_after_partial_deletion_nothing_more_goes_and_nothing_comes_back(self):
		copy = self.bench.archive(PAYROLL)
		run = new_run(self.bench)
		self.cancel_when(run, "remove-app", PAYROLL)
		run.execute()
		self.assertFalse(self.bench.app(PAYROLL).exists())
		self.assertTrue(copy.exists())
		self.assertEqual(self.result(run, OWN_APP)["status"], "Not started")
		self.assertUntouched(OWN_APP, *CORE)
		self.assertEqual(run.state["status"], "Cancelled")

	def test_the_log_and_the_report_name_who_when_and_the_stage(self):
		run = new_run(self.bench)
		self.cancel_when(run, "uninstall-app", PAYROLL)
		run.execute()
		event = next(event for event in events(run) if event["event"] == "cancelled")
		self.assertEqual(event["by"], "boss@example.com")
		self.assertTrue(event["requested_at"])
		self.assertEqual(event["during"], f"Uninstalling {PAYROLL} from the site")
		self.assertIn("boss@example.com", report.html(run.state))

	def test_only_the_first_request_counts(self):
		run = new_run(self.bench)
		self.assertTrue(run.folder.request_cancel("first", None))
		self.assertFalse(run.folder.request_cancel("second", None))
		self.assertEqual(run.folder.cancel_request()["by"], "first")

	def test_a_request_after_the_last_step_changes_nothing(self):
		run = new_run(self.bench)
		self.cancel_when(run, "remove-app", OWN_APP)
		run.execute()
		self.assertEqual(run.state["status"], "Success")
		self.assertTrue(any("after the last step" in event["event"] for event in events(run)))

	def test_the_servers_stop_signal_is_a_cancel_request(self):
		run = new_run(self.bench)
		run.bench.before_command = lambda command: run.stop(signal.SIGTERM, None)
		run.execute()
		self.assertEqual(run.state["status"], "Cancelled")
		self.assertIn(OWN_APP, self.bench.sites[SITE])


class TestNoBackup(RunCase):
	def test_both_commands_are_told_not_to_make_one(self):
		run = new_run(self.bench)
		run.execute()
		self.assertEqual(len(run.bench.commands), 4)
		for command in run.bench.commands:
			self.assertIn("--no-backup", command)

	def test_no_new_backup_and_no_copy_of_an_app_appears(self):
		run = new_run(self.bench)
		run.execute()
		self.assertEqual(os.listdir(self.bench.root / "archived" / "apps"), [])
		self.assertEqual(os.listdir(self.bench.root / "sites" / SITE / "private" / "backups"), [])
		self.assertEqual(list(run.folder.path.rglob("*.py")), [])

	def test_frappes_command_has_the_option_and_obeys_it(self):
		from frappe.commands.site import uninstall

		self.assertIn("--no-backup", {name for option in uninstall.params for name in option.opts})
		self.assertEqual(self.backups_of_frappes_uninstall(no_backup=True), 0)
		self.assertEqual(self.backups_of_frappes_uninstall(no_backup=False), 1)

	def backups_of_frappes_uninstall(self, no_backup):
		"""Frappe's own ``remove_app``, with everything it changes replaced."""
		names = (
			"_delete_modules",
			"_delete_doctypes",
			"_delete_module_defs",
			"release_custom_module_placements",
		)
		patches = [patch.object(installer, name) for name in (*names, "remove_from_installed_apps", "frappe")]
		patches.append(patch.object(installer, "get_app_owned_modules", return_value=[]))
		with patch("frappe.utils.backups.scheduled_backup") as backup:
			mocks = [mock.start() for mock in patches]
			try:
				fake = mocks[len(names) + 1]
				fake.get_installed_apps.return_value = [PAYROLL]
				fake.get_hooks.side_effect = lambda *args, **kwargs: frappe._dict() if kwargs else []
				installer.remove_app(PAYROLL, yes=True, no_backup=no_backup)
			finally:
				for mock in patches:
					mock.stop()
			return backup.call_count


class TestBackupCopies(RunCase):
	def test_dedicated_copies_go_and_all_others_stay(self):
		import gzip

		backups = self.bench.root / "sites" / SITE / "private" / "backups"
		mine = backups / "20261230_100000-one-partial-database.sql.gz"
		shared = backups / "20261230_100001-one-partial-database.sql.gz"
		full = backups / "20261230_100002-one-database.sql.gz"
		for path, contents in {
			mine: "-- Backup contains: tabPay\n",
			shared: "-- Backup contains: tabPay, tabUser\n",
			full: "-- begin\n",
		}.items():
			with gzip.open(path, "wt") as file:
				file.write(contents)
		unrelated = self.bench.archive("somebody_else")
		copy = self.bench.archive(PAYROLL)
		run = new_run(self.bench)
		run.bench.tables = {PAYROLL: ["Pay"]}
		run.execute()
		self.assertFalse(mine.exists() or copy.exists())
		self.assertTrue(shared.exists() and full.exists() and unrelated.exists())
		self.assertEqual(run.state["status"], "Success")

	def test_a_copy_with_work_that_is_nowhere_else_stays_and_is_reported(self):
		copy = self.bench.archive(PAYROLL)
		git(copy, "commit", "--allow-empty", "-m", "only here")
		run = new_run(self.bench)
		run.execute()
		self.assertTrue(copy.exists())
		self.assertEqual(run.state["status"], "Partial")
		self.assertIn(str(copy), report.html(run.state))

	def test_only_a_path_in_a_backup_directory_can_be_deleted(self):
		run = new_run(self.bench)
		for path in (
			self.bench.app("frappe"),
			self.bench.root / "archived" / "apps",
			self.bench.root / "sites" / SITE / "site_config.json",
			self.bench.root / "archived" / "apps" / ".." / ".." / "apps" / "frappe",
		):
			with self.assertRaises(bench_ops.OperationError):
				run.bench.remove_copy(path)
			self.assertTrue(path.exists())


class TestEmail(RunCase):
	def test_every_recipient_gets_the_final_report(self):
		run = new_run(self.bench)
		run.execute()
		((recipients, state),) = run.bench.emails
		self.assertEqual(recipients, ["one@example.com", "two@example.com"])
		self.assertEqual(report.SUBJECT, "ERPNext Custom Apps Uninstallation Report")
		text = report.html(state)
		for part in (
			"Success",
			state["started_at"],
			PAYROLL,
			f"apps/{OWN_APP}",
			"hrms: Core app",
			"Failures",
		):
			self.assertIn(part, text)

	def test_a_partial_a_failed_and_a_cancelled_run_are_reported_too(self):
		for prepare, status in (
			(lambda run: run.bench.failing.add(PAYROLL), "Failed"),
			(lambda run: run.folder.request_cancel("boss", None), "Cancelled"),
		):
			run = new_run(self.bench)
			prepare(run)
			run.execute()
			self.assertEqual(run.bench.emails[0][1]["status"], status)

	def test_switched_off(self):
		run = new_run(self.bench, email={"enabled": False, "recipients": ["one@example.com"]})
		run.execute()
		self.assertEqual(run.bench.emails, [])
		self.assertEqual(run.state["status"], "Success")
		self.assertEqual(run.state["email"], {"status": "Off"})

	def test_an_email_that_fails_is_logged_and_changes_no_result(self):
		run = new_run(self.bench)
		run.bench.email_error = RuntimeError("no outgoing account")
		run.execute()
		self.assertEqual(run.state["status"], "Success")
		self.assertEqual(run.folder.state()["email"]["status"], "Failed")
		event = next(event for event in events(run) if event["event"] == "email failed")
		self.assertIn("no outgoing account", event["error"])

	def test_the_report_cannot_carry_html_from_an_error(self):
		run = new_run(self.bench)
		run.execute()
		run.state["error"] = {"text": "{0}", "args": ["<script>x</script>"]}
		self.assertNotIn("<script>", report.html(run.state))


class TestSurvivesItsOwnRemoval(RunCase):
	SCRIPT = """
import shutil, sys
from rahparvaz.app_uninstall import fake_bench
package, root = sys.argv[1:]
temporary = fake_bench.TemporaryBench()
run = fake_bench.new_run(temporary)
# The package is deleted at the moment the run deletes its own app.
run.bench.before_command = lambda c: "remove-app" in c and "rahparvaz" in c and shutil.rmtree(package)
run.bench.email_error = RuntimeError("no account")
run.execute()
try:
	import rahparvaz.app_uninstall.api
except ImportError:
	print(run.folder.state()["status"], "and the package is gone")
temporary.remove()
"""

	def test_the_run_ends_properly_after_its_own_files_are_deleted(self):
		folder = Path(tempfile.mkdtemp(prefix="app-uninstall-copy-"))
		self.addCleanup(shutil.rmtree, folder, True)
		package = folder / "rahparvaz"
		package.mkdir()
		(package / "__init__.py").touch()
		shutil.copytree(Path(__file__).parent, package / "app_uninstall")
		result = subprocess.run(
			[sys.executable, "-c", self.SCRIPT, str(package), str(folder)],
			env={**os.environ, "PYTHONPATH": str(folder)},
			cwd=folder,
			capture_output=True,
			text=True,
		)
		self.assertEqual(result.stdout.strip(), "Success and the package is gone", result.stderr)


class TestForkedWork(unittest.TestCase):
	def test_an_answer_an_error_and_a_death(self):
		self.assertEqual(bench_ops._fork("adding", lambda a, b: a + b, 1, 2), 3)
		with self.assertRaisesRegex(bench_ops.OperationError, "ZeroDivisionError"):
			with open(os.devnull, "w") as quiet, patch("sys.stderr", quiet):
				bench_ops._fork("dividing", lambda: 1 / 0)
		with self.assertRaisesRegex(bench_ops.OperationError, "dying ended without an answer"):
			bench_ops._fork("dying", lambda: os._exit(3))


if __name__ == "__main__":
	unittest.main()
