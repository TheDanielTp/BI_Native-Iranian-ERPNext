"""Who may look, start and stop: Administrator, passwords, tokens, the lock, and what is written down.

Run without a site: ``env/bin/python -m unittest rahparvaz.app_uninstall.test_access``. The database and Redis are replaced;
the password hashing, the survey, the run folder and the lock are the real ones.
"""

import importlib
import inspect
import json
import subprocess
import sys
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

import frappe
import frappe.translate
from frappe.utils.password import passlibctx

from rahparvaz.app_uninstall import api, mail, server_code
from rahparvaz.app_uninstall import password as uninstall_password
from rahparvaz.app_uninstall.database import DatabaseError
from rahparvaz.app_uninstall.fake_bench import OTHER, OWN, TemporaryBench, git
from rahparvaz.app_uninstall.folder import RunFolder, RunLock, runs_path

PASSWORD = "a password for the tests only"
DATABASE_PASSWORD = "the database secret"
WRONG = "not the password at all"
HASH = passlibctx.hash(PASSWORD)
SID = "a session"
MAIL = {"server": "mail", "password": "the mail secret"}


class FakeCache:
	"""The few calls this feature and Frappe's attempt tracker make."""

	def __init__(self):
		self.values = {}

	def make_key(self, key):
		return f"site|{key}"

	def set_value(self, key, value, expires_in_sec=None):
		self.values[self.make_key(key)] = value

	def get_value(self, key, *args, **kwargs):
		return self.values.get(self.make_key(key))

	def delete(self, key):
		return int(self.values.pop(key, None) is not None)

	@contextmanager
	def pipeline(self):
		yield self

	def set(self, key, value, nx, ex):
		self.values.setdefault(key, value)

	def incr(self, key):
		self.values[key] += 1
		self.counted = self.values[key]

	def execute(self):
		return [None, self.counted]


class FakeServer:
	def __init__(self, database, login, password):
		if (login, password) != ("root", DATABASE_PASSWORD):
			raise DatabaseError("db:3306: Access denied for user 'root'")

	def check(self, names):
		pass

	def close(self):
		pass


class AccessCase(unittest.TestCase):
	def setUp(self):
		self.bench = TemporaryBench()
		self.addCleanup(self.bench.remove)
		listed = self.bench.root / "sites" / "apps.txt"
		apps = listed.read_text()
		listed.write_text("frappe")  # the others can't be imported
		frappe.init(OWN, sites_path=str(self.bench.root / "sites"), force=True)
		listed.write_text(apps)
		self.addCleanup(frappe.destroy)
		frappe.local.db = Mock()
		frappe.local.lang = "en"
		frappe.local.request_ip = "192.0.2.7"
		self.host = api.survey.socket.gethostname()
		self.phrase = f"DELETE EVERYTHING ON {self.host}"
		self.logged, self.launched = [], []
		self.sign_in("Administrator")
		logger = Mock()
		logger.info.side_effect = self.logged.append
		for target, name, value in (
			(frappe, "cache", FakeCache()),
			(frappe.translate, "get_all_translations", lambda lang: {}),
			(frappe, "get_system_settings", lambda key: None),
			(frappe, "logger", lambda *args, **kwargs: logger),
			(api, "get_bench_path", lambda: str(self.bench.root)),
			(api, "_email_settings", lambda: {"enabled": True, "recipients": ["one@example.com"]}),
			(api, "_launch", self.launch),
			(api, "Server", FakeServer),
			(mail, "outgoing_account", lambda: (MAIL, None)),
			(uninstall_password, "stored_hash", lambda: HASH),
		):
			patcher = patch.object(target, name, value)
			patcher.start()
			self.addCleanup(patcher.stop)

	def sign_in(self, user, cookie=SID, sid=SID, headers=None, **data):
		frappe.local.session = frappe._dict(user=user, sid=sid, data=frappe._dict({"user": user, **data}))
		frappe.local.request = SimpleNamespace(headers=headers or {}, cookies={"sid": cookie})

	def launch(self, folder, lock, credentials):
		"""Stands in for the runner: another process that has the lock and does nothing."""
		code = "import time; time.sleep(60)"
		child = subprocess.Popen([sys.executable, "-c", code], pass_fds=(lock.descriptor,))
		self.launched.append((folder, child, json.loads(credentials)))
		self.addCleanup(child.wait)
		self.addCleanup(child.kill)

	def end_run(self):
		folder, child, _credentials = self.launched[-1]
		child.kill()
		child.wait()
		return folder

	def start(self, **changes):
		values = {
			"confirmation": self.phrase,
			"password": PASSWORD,
			"database_login": "root",
			"database_password": DATABASE_PASSWORD,
			**changes,
		}
		if "code" not in values:
			values["code"] = server_code.new(self.bench.root)
		if "token" not in values:
			values["token"] = api.preview()["token"]
		return api.start(**values)

	def runs(self):
		path = runs_path(self.bench.root)
		return [run for run in path.iterdir() if run.is_dir()] if path.exists() else []

	@contextmanager
	def refused(self, message, error=frappe.ValidationError):
		launched = len(self.launched)
		with self.assertRaisesRegex(error, message):
			yield
		self.assertEqual(len(self.launched), launched)


class TestWho(AccessCase):
	def calls(self, run_id="x"):
		return {
			"preview": (),
			"status": (run_id,),
			"start": ("token", "code", self.phrase, PASSWORD, "root", DATABASE_PASSWORD),
			"cancel": (run_id, PASSWORD),
			"password_is_temporary": (),
			"change_password": (PASSWORD, "another long password"),
		}

	def assert_all_refused(self):
		for name, arguments in self.calls().items():
			with self.subTest(call=name), self.refused("Only the user Administrator", frappe.PermissionError):
				getattr(api, name)(*arguments)
		self.assertEqual(api.access(), {"allowed": False})
		self.assertEqual(self.runs(), [])

	def test_this_list_of_calls_is_complete(self):
		callable_ = {
			name
			for name, value in vars(api).items()
			if inspect.isfunction(value) and value in frappe.whitelisted and value.__module__ == api.__name__
		}
		self.assertEqual(callable_, {*self.calls(), "access"})
		for name in callable_:
			self.assertNotIn(getattr(api, name), frappe.guest_methods)
		for name in ("preview", "start", "cancel", "change_password"):
			self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[getattr(api, name)], ["POST"])

	def test_no_other_user_whatever_their_roles(self):
		with patch.object(frappe, "get_roles", lambda *args: ["System Manager", "Administrator"]):
			for user in ("manager@example.com", "Guest", "administrator", ""):
				with self.subTest(user=user):
					self.sign_in(user)
					self.assert_all_refused()

	def test_not_with_an_api_key_or_token_of_administrator(self):
		self.sign_in("Administrator", cookie="", sid="Administrator", headers={"Authorization": "token a:b"})
		self.assert_all_refused()
		self.sign_in("Administrator", headers={"Authorization": "Bearer x"})
		self.assert_all_refused()

	def test_not_when_the_session_is_not_the_one_of_the_cookie(self):
		self.sign_in("Administrator", cookie="", sid="Administrator")
		self.assert_all_refused()
		self.sign_in("Administrator", cookie="other")
		self.assert_all_refused()

	def test_not_in_a_session_that_did_not_begin_with_a_login(self):
		self.sign_in("Administrator", cookie="Administrator", sid="Administrator")
		frappe.session.data = frappe._dict()
		self.assert_all_refused()

	def test_not_while_somebody_impersonates_administrator(self):
		self.sign_in("Administrator", impersonated_by="manager@example.com")
		self.assert_all_refused()

	def test_not_from_a_server_script_or_a_background_job(self):
		frappe.flags.in_safe_exec = True
		self.assert_all_refused()
		frappe.flags.in_safe_exec = False
		frappe.local.request = None
		self.assert_all_refused()

	def test_administrator_may_look(self):
		self.assertEqual(api.access(), {"allowed": True, "active": None})
		shown = api.preview()
		self.assertEqual([site["name"] for site in shown["sites"]], [OWN, OTHER])
		self.assertEqual(shown["confirmation"], self.phrase)
		self.assertNotIn("secret", json.dumps(shown))


class TestStarting(AccessCase):
	def test_everything_right_starts_one_run(self):
		state = self.start()
		self.assertEqual(state["status"], "Starting")
		folder, _child, credentials = self.launched[0]
		self.assertEqual(
			credentials, {"database": {"login": "root", "password": DATABASE_PASSWORD}, "mail": MAIL}
		)
		self.assertEqual(folder.request()["user"], "Administrator")
		self.assertEqual(self.logged[-1]["action"], "started")
		self.assertEqual(self.logged[-1]["address"], "192.0.2.7")

	def test_each_thing_that_is_wrong_is_refused(self):
		cases = {
			"the text": ({"confirmation": "DELETE EVERYTHING ON new-server"}, "Type DELETE EVERYTHING ON"),
			"no text": ({"confirmation": ""}, "Type DELETE EVERYTHING ON"),
			"the uninstall password": ({"password": WRONG}, "uninstall password is not correct"),
			"no uninstall password": ({"password": ""}, "uninstall password is not correct"),
			"the database password": ({"database_password": WRONG}, "Access denied"),
			"the code": ({"code": "AAAA-AAAA-AAAA-AAAA"}, "code from the server is not correct"),
			"no code": ({"code": ""}, "code from the server is not correct"),
			"the token": ({"token": "made up"}, "already used or is too old"),
		}
		for name, (changes, message) in cases.items():
			with self.subTest(name), self.refused(message):
				self.start(**changes)
		self.assertEqual(self.runs(), [])

	def test_the_temporary_password_never_starts_a_run(self):
		with (
			patch.object(uninstall_password, "stored_hash", lambda: uninstall_password.TEMPORARY_HASH),
			patch.object(uninstall_password, "matches", lambda *args: True),
			self.refused("Set an uninstall password of your own first"),
		):
			self.start()

	def test_a_token_works_once_and_only_in_its_own_session(self):
		token = api.preview()["token"]
		self.sign_in("Administrator", cookie="second session", sid="second session")
		with self.refused("already used or is too old"):
			self.start(token=token)
		self.sign_in("Administrator")
		self.start(token=token)
		self.end_run()
		with self.refused("already used or is too old"):
			self.start(token=token)

	def test_a_mistyped_password_does_not_use_up_the_token_or_the_code(self):
		once = {"token": api.preview()["token"], "code": server_code.new(self.bench.root)}
		for wrong in ({"password": WRONG}, {"database_password": WRONG}):
			with self.refused("password is not correct|Access denied"):
				self.start(**once, **wrong)
		self.start(**once)

	def test_a_code_works_once_and_not_for_long(self):
		code = server_code.new(self.bench.root)
		self.start(code=code.lower().replace("-", " "))
		self.end_run()
		with self.refused("code from the server"):
			self.start(code=code)
		code = server_code.new(self.bench.root)
		with patch.object(server_code.time, "time", lambda: 2**40), self.refused("code from the server"):
			api.start("t", code, self.phrase, PASSWORD, "root", DATABASE_PASSWORD)
		server_code.new(self.bench.root)
		with self.refused("code from the server"):
			self.start(code=code)

	def test_without_the_code_no_password_can_be_tried(self):
		for _attempt in range(10):
			with self.refused("code from the server"):
				self.start(code="wrong", password=WRONG, database_password=WRONG)
		self.start()

	def test_the_code_itself_is_kept_nowhere(self):
		code = server_code.new(self.bench.root)
		kept = runs_path(self.bench.root) / "code.json"
		self.assertNotIn(code, kept.read_text())
		self.assertNotIn(code.replace("-", ""), kept.read_text())
		self.assertEqual(kept.stat().st_mode & 0o077, 0)

	def test_a_bench_that_changed_after_the_list_was_shown_is_refused(self):
		token = api.preview()["token"]
		self.bench.add_site("new.localhost")
		with self.refused("The bench has changed"):
			self.start(token=token)

	def test_code_that_exists_only_here_needs_a_yes_of_its_own(self):
		self.bench.write("apps/rahparvaz/new.py", "x")
		with self.refused("exists only on this server"):
			self.start()
		self.start(accept_losses=1)

	def test_a_blocked_bench_gets_no_token(self):
		token = api.preview()["token"]
		git(self.bench.app("rahparvaz"), "worktree", "add", str(self.bench.top / "w"), "-b", "w")
		self.assertNotIn("token", api.preview())
		with self.refused("linked git worktrees"):
			self.start(token=token, accept_losses=1)

	def test_one_run_at_a_time(self):
		self.start()
		with self.refused("already being emptied"):
			self.start()
		self.end_run()
		self.assertEqual(api.access()["active"], None)

	def test_when_the_process_cannot_start_nothing_stays_behind(self):
		def fail(folder, lock, credentials):
			folder.discard()
			raise OSError("no memory")

		with patch.object(api, "_launch", fail), self.assertRaises(OSError):
			self.start()
		self.assertFalse(RunLock(self.bench.root).is_held())
		self.assertEqual(self.runs(), [])


class TestAttempts(AccessCase):
	def test_five_wrong_passwords_lock_the_right_one_out_too(self):
		for kind, wrong in (("password", {"password": WRONG}), ("database", {"database_password": WRONG})):
			with self.subTest(kind):
				frappe.cache.values.clear()
				for _attempt in range(5):
					with self.refused("not correct|Access denied"):
						self.start(**wrong)
				with self.refused("Too many wrong passwords"):
					self.start()

	def test_the_right_password_ends_the_counting(self):
		for _round in range(3):
			for _attempt in range(4):
				with self.refused("not correct"):
					uninstall_password.check(WRONG, "test")
			uninstall_password.check(PASSWORD, "test")

	def test_clearing_the_cache_does_not_end_the_lock(self):
		with self.refused("not correct"):
			uninstall_password.check(WRONG, "test")
		[key] = [key for key in frappe.cache.values if "custom_app_uninstall" in key]
		self.assertTrue(key.startswith("site|rl:"))
		self.assertIn("rl:*", importlib.import_module("frappe.hooks").persistent_cache_keys)

	def test_a_wrong_password_is_written_down_without_the_password(self):
		with self.refused("not correct"):
			self.start(password=WRONG)
		self.assertEqual(self.logged[-1]["action"], "wrong uninstall password")
		self.assertNotIn(WRONG, json.dumps(self.logged))


class TestSecrets(AccessCase):
	def test_passwords_are_taken_out_of_the_request_and_out_of_error_reports(self):
		frappe.local.form_dict = frappe._dict(
			password=PASSWORD, database_password=DATABASE_PASSWORD, code="c", token="t"
		)
		with patch.object(api.survey, "look", side_effect=RuntimeError("unexpected")):
			with self.assertRaises(RuntimeError) as caught:
				self.start(token="t")
		self.assertEqual(frappe.form_dict, {"token": "t"})
		self.assertTrue(caught.exception.skip_error_log)

	def test_every_call_with_a_password_is_protected(self):
		for name in ("start", "cancel", "change_password"):
			self.assertIn("takes_secrets", inspect.getsource(getattr(api, name)).split("def ")[0])

	def test_nothing_a_run_writes_or_logs_holds_a_password(self):
		self.start()
		written = json.dumps(self.logged)
		for path in self.runs()[0].rglob("*"):
			written += path.read_text() if path.is_file() else ""
		for secret in (PASSWORD, DATABASE_PASSWORD, MAIL["password"]):
			self.assertNotIn(secret, written)

	def test_the_runner_gets_them_through_a_pipe_only(self):
		folder = RunFolder.create(self.bench.root, {"site": OWN, "user": "x", "host": "h"}, HASH)
		lock = RunLock(self.bench.root)
		lock.take()
		self.addCleanup(lock.let_go)
		pipe = Mock(__enter__=lambda self: self, __exit__=lambda *error: None)
		with patch.object(subprocess, "Popen", return_value=SimpleNamespace(stdin=pipe)) as popen:
			AccessCase.real_launch(folder, lock, '{"password": "the pipe secret"}')
		self.assertNotIn("the pipe secret", repr(popen.call_args))
		pipe.write.assert_called_once_with(b'{"password": "the pipe secret"}')


AccessCase.real_launch = staticmethod(api._launch)


class TestStopping(AccessCase):
	def test_only_the_right_password_stops_a_run(self):
		run_id = self.start()["run_id"]
		with self.refused("not correct"):
			api.cancel(run_id, WRONG)
		self.assertFalse(api.status(run_id)["cancel_requested"])
		self.assertTrue(api.cancel(run_id, PASSWORD)["cancel_requested"])

	def test_a_run_that_ended_can_not_be_stopped(self):
		run_id = self.start()["run_id"]
		self.end_run()
		self.assertEqual(api.status(run_id)["status"], "Interrupted")
		with self.refused("already ended"):
			api.cancel(run_id, PASSWORD)

	def test_a_run_is_found_only_by_a_real_id(self):
		self.start()
		for run_id in ("../../etc", "", "20260101-000000-0000000000000000"):
			with self.subTest(run_id=run_id), self.refused("not found", frappe.DoesNotExistError):
				api.status(run_id)


class TestChangingThePassword(AccessCase):
	def change(self, current, new):
		with patch.object(uninstall_password, "update_password") as update:
			api.change_password(current, new)
			return update.call_args

	def test_it_needs_the_current_one(self):
		with self.refused("not correct"):
			self.change(WRONG, "a completely new password")
		self.assertEqual(
			self.change(PASSWORD, "a completely new password").args[1], "a completely new password"
		)

	def test_a_short_or_repeated_one_is_refused(self):
		for new, message in (("short", "at least 12"), (PASSWORD, "not used before")):
			with self.subTest(new), self.refused(message):
				self.change(PASSWORD, new)


if __name__ == "__main__":
	unittest.main()
