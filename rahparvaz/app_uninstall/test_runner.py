"""Whole runs on a temporary bench: what is left, what a failure or a cancel leaves behind, and what is written down.

Run without a site: ``env/bin/python -m unittest rahparvaz.app_uninstall.test_runner``.
"""

import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from rahparvaz.app_uninstall import finish, mail, report, survey
from rahparvaz.app_uninstall.fake_bench import (
	CORE,
	CREDENTIALS,
	OTHER,
	OWN,
	FakeBench,
	FakeServer,
	TemporaryBench,
	events,
	git,
	new_run,
)
from rahparvaz.app_uninstall.folder import RunFolder, RunLock
from rahparvaz.app_uninstall.policy import confirmation, english

MAIL = {
	"server": "mail",
	"port": 25,
	"security": None,
	"login": "a",
	"password": "mail secret",
	"sender": "a@b.c",
}


class RunCase(unittest.TestCase):
	def setUp(self):
		self.bench = TemporaryBench()
		self.addCleanup(self.bench.remove)
		self.run_ = new_run(self.bench)

	def go(self):
		self.run_.execute()
		return self.run_.folder.state()

	def failures(self, state):
		return " ".join(map(english, state["failures"]))

	def report(self):
		return (self.run_.folder.path / "report.txt").read_text()


class TestSuccess(RunCase):
	def test_the_bench_is_like_a_new_one(self):
		self.bench.write("apps/erpnext/erpnext/ours.py", "ours")
		self.run_ = new_run(self.bench)
		lock = RunLock(self.bench.root)
		self.assertTrue(lock.take())
		self.addCleanup(lock.let_go)
		state = self.go()
		self.assertEqual((state["status"], state["failures"], state["remaining"]), ("Success", [], []))
		self.assertEqual(
			sorted(path.name for path in self.bench.root.iterdir()),
			["Procfile", "apps", "config", "env", "logs", "patches.txt", "sites"],
		)
		self.assertEqual(sorted(path.name for path in (self.bench.root / "apps").iterdir()), sorted(CORE))
		self.assertEqual(
			sorted(path.name for path in (self.bench.root / "sites").iterdir()),
			["apps.json", "apps.txt", "assets", "common_site_config.json"],
		)
		self.assertEqual(list((self.bench.root / "logs").iterdir()), [])
		self.assertEqual([path.name for path in (self.bench.root / "config").iterdir()], ["pids"])
		self.assertEqual(git(self.bench.app("erpnext"), "status", "--porcelain"), "")
		for path in self.bench.root.rglob("*"):
			if path.is_file() and ".git/" not in str(path):
				for name in (OWN, OTHER, "rahparvaz", "custom_payroll"):
					self.assertNotIn(name, f"{path.name} {path.read_text()}", path)

	def test_only_the_databases_of_this_bench_go(self):
		self.go()
		self.assertEqual(FakeServer.databases, {"_another_bench"})
		self.assertTrue(all(server.closed for server in self.run_.servers.values()))

	def test_the_site_of_the_page_goes_after_everything_it_does_not_need(self):
		self.go()
		deleted = [event["what"] for event in events(self.run_) if event["event"] == "deleted"]
		own = deleted.index(f"Site {OWN} with its files and backups")
		self.assertLess(deleted.index(f"Site {OTHER} with its files and backups"), own)
		self.assertLess(deleted.index("archived"), own)
		self.assertLess(own, deleted.index("sites/assets/rahparvaz"))
		self.assertLess(own, deleted.index("apps/rahparvaz"))

	def test_the_processes_are_restarted_last_and_what_they_cached_goes_too(self):
		self.go()
		self.assertEqual(self.run_.bench.commands[-2:], [["bench", "restart"], ["clean Redis"]])
		self.assertEqual(self.run_.folder.state()["restart"], "Done")
		self.assertNotIn("Restart the web", self.report())

	def test_the_report_is_outside_the_bench_and_says_who_and_what(self):
		self.go()
		self.assertFalse(self.run_.folder.path.is_relative_to(self.bench.root))
		text = self.report()
		for part in (
			"Success",
			"old-server",
			"Administrator",
			"192.0.2.7",
			f"Site {OTHER}",
			"Database _one",
			"new-site",
		):
			self.assertIn(part, text)

	def test_the_finished_run_can_not_be_cancelled_or_reused(self):
		self.go()
		self.assertIsNone(self.run_.folder.password_hash())


class TestChecks(RunCase):
	def nothing_happened(self, state, before, message):
		self.assertEqual((state["status"], state["deleted"]), ("Failed", []))
		self.assertIn(message, self.failures(state))
		self.assertEqual(self.bench.files(), before)
		self.assertEqual(FakeServer.databases, {"_one", "_two", "_another_bench"})
		self.assertIn("Nothing was deleted", self.report())
		self.assertNotIn(["bench", "restart"], self.run_.bench.commands)

	def test_a_bench_that_changed_since_the_list_was_shown(self):
		self.bench.add_site("new.localhost")
		self.nothing_happened(self.go(), self.bench.files(), "The bench has changed")

	def test_a_wrong_database_password(self):
		self.run_.credentials = {"database": {"login": "root", "password": "wrong"}}
		self.nothing_happened(self.go(), self.bench.files(), "Access denied")

	def test_a_directory_of_another_user(self):
		with patch.object(self.run_.bench, "cannot_delete", lambda names: ["/bench/sites/x"]):
			self.nothing_happened(self.go(), self.bench.files(), "sudo chown")

	def test_a_blocker(self):
		git(self.bench.app("rahparvaz"), "worktree", "add", str(self.bench.top / "work"), "-b", "work")
		self.nothing_happened(self.go(), self.bench.files(), "worktrees")


class TestFailures(RunCase):
	def failing_server(self, *names):
		def make(database, login, password):
			server = FakeServer(database, login, password)
			server.failing = set(names)
			return server

		self.run_.server = make

	def test_a_database_that_stays_ends_the_run_and_its_site_still_works(self):
		self.failing_server("_two")
		state = self.go()
		self.assertEqual(state["status"], "Partial")
		self.assertIn(f"The site {OTHER} was not deleted", self.failures(state))
		for name in (f"sites/{OWN}/site_config.json", f"sites/{OTHER}/site_config.json", "apps/rahparvaz"):
			self.assertTrue((self.bench.root / name).exists(), name)
		self.assertNotIn(["bench", "restart"], self.run_.bench.commands)

	def test_the_own_site_failing_leaves_the_page_and_its_app_to_try_again(self):
		self.failing_server("_one")
		state = self.go()
		self.assertEqual(state["status"], "Partial")
		self.assertTrue((self.bench.root / "sites" / OWN).exists())
		self.assertTrue(self.bench.app("rahparvaz").exists())
		self.assertTrue((self.bench.root / "sites" / "assets" / "rahparvaz").exists())
		self.run_ = new_run(self.bench)
		self.assertEqual(self.go()["status"], "Success")

	def test_one_thing_that_stays_does_not_keep_the_others_and_is_reported(self):
		real = self.run_.bench.delete

		def delete(name):
			if name == "archived":
				raise PermissionError("not yours")
			real(name)

		with patch.object(self.run_.bench, "delete", delete):
			state = self.go()
		self.assertEqual(state["status"], "Partial")
		self.assertIn("archived: PermissionError", self.failures(state))
		self.assertEqual([english(row) for row in state["remaining"]], ["archived"])
		self.assertFalse(self.bench.app("rahparvaz").exists())
		self.assertIn("Still on the bench\n  - archived", self.report())


class TestCancelling(RunCase):
	def cancel_at(self, what):
		"""The request comes while this thing is being deleted."""
		real = self.run_._deleted

		def deleted(note):
			real(note)
			if english(note).startswith(what):
				self.run_.folder.request_cancel("Administrator")

		self.run_._deleted = deleted

	def test_nothing_more_is_deleted_after_the_step_in_hand(self):
		self.cancel_at("archived")
		state = self.go()
		self.assertEqual(state["status"], "Cancelled")
		self.assertFalse((self.bench.root / "archived").exists())
		self.assertTrue((self.bench.root / "sites" / OWN / "site_config.json").exists())
		self.assertTrue((self.bench.root / "sites" / OTHER / "site_config.json").exists())
		self.assertTrue((self.bench.root / "sites" / "old-dump.sql.gz").exists())
		self.assertIn("Stopped by Administrator", self.report())

	def test_a_stop_from_the_server_counts_as_a_cancel(self):
		self.run_.stop(15, None)
		state = self.go()
		self.assertEqual((state["status"], state["deleted"]), ("Cancelled", []))


class Killed(BaseException):
	"""The process ends here, without any of its own endings."""


class TestFinishing(RunCase):
	def kill_after(self, what):
		def log(event, **details):
			real(event, **details)
			if event == "deleted" and details["what"].startswith(what):
				raise Killed

		real = self.run_.folder.log
		self.run_.folder.log = log
		with self.assertRaises(Killed):
			self.run_.execute()

	def finish(self, *answers, secret="the database secret"):
		answers = iter(answers)
		with patch("builtins.print"), patch.object(finish.signal, "signal"):
			return finish.finish(
				RunFolder(self.run_.folder.path),
				ask=lambda question: next(answers),
				ask_secret=lambda question: secret,
				make_bench=lambda root, folder: FakeBench(self.bench, folder),
				server=FakeServer,
			)

	def phrase(self):
		return confirmation(survey.socket.gethostname())

	def test_wherever_the_process_dies_the_run_can_be_finished(self):
		for what in (
			"archived",
			"Database _two",
			f"Site {OTHER}",
			"Database _one",
			f"Site {OWN}",
			"apps/custom",
			"apps/rah",
		):
			with self.subTest(what):
				self.bench = TemporaryBench()
				self.addCleanup(self.bench.remove)
				self.run_ = new_run(self.bench)
				self.kill_after(what)
				self.assertIn("rahparvaz.app_uninstall.finish", self.report())
				run = self.finish(self.phrase(), "")
				state = run.folder.state()
				self.assertEqual((state["status"], state["remaining"]), ("Success", []))
				self.assertEqual(FakeServer.databases, {"_another_bench"})
				self.assertIn("archived", self.report())
				self.assertFalse((run.folder.path / "program").exists())

	def test_a_run_that_left_something_can_be_finished_too(self):
		real = self.run_.bench.delete

		def delete(name):
			if name == "archived":
				raise PermissionError("not yours")
			real(name)

		with patch.object(self.run_.bench, "delete", delete):
			self.assertEqual(self.go()["status"], "Partial")
		self.assertIn("then: env PYTHONPATH", self.report())
		self.assertEqual(self.finish(self.phrase()).folder.state()["status"], "Success")
		self.assertFalse((self.bench.root / "archived").exists())

	def test_it_asks_like_the_page_does(self):
		self.kill_after("archived")
		self.bench.write("config/custom_app_uninstall.lock", "")
		before = self.bench.files()
		with self.assertRaisesRegex(SystemExit, "Nothing was done"):
			self.finish("yes")
		self.assertEqual(self.finish(self.phrase(), "", secret="wrong").folder.state()["status"], "Partial")
		self.assertEqual(self.bench.files(), before)

	def test_not_while_the_run_goes_on_and_not_twice(self):
		lock = RunLock(self.bench.root)
		lock.take()
		with self.assertRaisesRegex(SystemExit, "still going on"):
			self.finish()
		lock.let_go()
		self.go()
		with self.assertRaisesRegex(SystemExit, "already finished"):
			self.finish()

	def test_the_copy_of_the_program_works_by_itself(self):
		program = self.run_.folder.path / "program"
		self.assertFalse([path for path in program.rglob("*") if "test" in path.name or "fake" in path.name])
		done = subprocess.run(
			[sys.executable, "-c", "import rahparvaz.app_uninstall.finish as f; print(f.__file__)"],
			env={"PYTHONPATH": str(program)},
			cwd=self.bench.top,
			capture_output=True,
			text=True,
		)
		self.assertEqual(
			done.stdout.strip(), str(program / "rahparvaz" / "app_uninstall" / "finish.py"), done.stderr
		)


class TestSecrets(RunCase):
	def test_no_file_of_a_run_holds_a_password(self):
		email = {"enabled": True, "recipients": ["x@example.com"]}
		self.run_ = new_run(self.bench, email, {**CREDENTIALS, "mail": MAIL})
		with patch.object(mail.smtplib, "SMTP", side_effect=OSError("refused: mail secret")):
			self.go()
		for path in self.run_.folder.path.rglob("*"):
			if path.is_file():
				for secret in ("the database secret", "mail secret"):
					self.assertNotIn(secret, path.read_text(), path)
				self.assertEqual(path.stat().st_mode & 0o077, 0, path)
		self.assertEqual(self.run_.folder.path.stat().st_mode & 0o077, 0)


class TestEmail(RunCase):
	def test_the_report_is_sent_and_a_failure_does_not_change_the_result(self):
		email = {"enabled": True, "recipients": ["x@example.com", "y@example.com"]}
		for error, expected in ((None, "Sent"), (OSError("no route"), "Failed")):
			with self.subTest(expected), patch.object(mail, "send", side_effect=error) as send:
				bench = TemporaryBench()
				self.addCleanup(bench.remove)
				self.run_ = new_run(bench, email, {**CREDENTIALS, "mail": MAIL})
				state = self.go()
				self.assertEqual((state["status"], state["email"]["status"]), ("Success", expected))
				account, recipients, subject, text = send.call_args.args
				self.assertEqual((account, recipients, subject), (MAIL, email["recipients"], report.SUBJECT))
				self.assertIn("Success", text)

	def test_no_password_is_sent_before_the_certificate_was_checked(self):
		server = unittest.mock.MagicMock()
		server.__enter__.return_value = server
		server.starttls.side_effect = mail.ssl.SSLCertVerificationError("self-signed")
		with patch.object(mail.smtplib, "SMTP", return_value=server), self.assertRaises(mail.ssl.SSLError):
			mail.send({**MAIL, "security": "starttls"}, ["x@example.com"], "s", "t")
		server.login.assert_not_called()


class TestProcess(unittest.TestCase):
	def test_the_runner_never_loads_frappe(self):
		"""It deletes the sites and apps under itself, so nothing may be loaded from them later."""
		code = "import sys, rahparvaz.app_uninstall.runner; print(json.dumps(sorted(sys.modules)))"
		done = subprocess.run(
			[sys.executable, "-c", f"import json; {code}"], capture_output=True, text=True, check=True
		)
		loaded = json.loads(done.stdout)
		self.assertNotIn("frappe", loaded)
		self.assertIn("rahparvaz.app_uninstall.mail", loaded)


if __name__ == "__main__":
	unittest.main()
