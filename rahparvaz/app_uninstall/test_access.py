"""Who may look, start and cancel: roles, passwords, tokens, the lock and what is written down.

Run without a site: ``env/bin/python -m unittest rahparvaz.app_uninstall.test_access``. The database and Redis are replaced;
the password hashing, the role check, the run folder and the lock are the real ones.
"""

import json
import subprocess
import sys
import time
import unittest
from contextlib import contextmanager
from unittest.mock import Mock, patch

import frappe
import frappe.translate
from frappe.utils.password import passlibctx

from rahparvaz.app_uninstall import api, bench_ops, inventory
from rahparvaz.app_uninstall import password as uninstall_password
from rahparvaz.app_uninstall.fake_bench import OWN_APP, PAYROLL, SITE, TemporaryBench
from rahparvaz.app_uninstall.folder import RunFolder, RunLock
from rahparvaz.app_uninstall.policy import CONFIRMATION, Plan

PASSWORD = "a password for the tests only"
WRONG = "not the password at all"
ADMIN, USER = "admin@example.com", "clerk@example.com"
ROLES = {ADMIN: ["System Manager", "All"], USER: ["Accounts Manager", "All"], "Guest": ["Guest"]}
HASH = passlibctx.hash(PASSWORD)


class FakeCache:
	"""The few calls this feature and Frappe's attempt tracker make."""

	def __init__(self):
		self.values, self.hashes = {}, {}

	def make_key(self, key):
		return f"site|{key}"

	def set_value(self, key, value, expires_in_sec=None):
		self.values[self.make_key(key)] = value

	def get_value(self, key, *args, **kwargs):
		return self.values.get(self.make_key(key))

	def delete(self, key):
		return int(self.values.pop(key, None) is not None)

	def hget(self, name, key, *args, **kwargs):
		return self.hashes.get((name, key))

	def hset(self, name, key, value, *args, **kwargs):
		self.hashes[name, key] = value

	def hdel(self, name, key, *args, **kwargs):
		self.hashes.pop((name, key), None)


class AccessCase(unittest.TestCase):
	def setUp(self):
		self.bench = TemporaryBench()
		self.addCleanup(self.bench.remove)
		(self.bench.root / "sites" / "apps.txt").write_text("frappe")  # the others can't be imported
		frappe.init(SITE, sites_path=str(self.bench.root / "sites"), force=True)
		self.addCleanup(frappe.destroy)
		frappe.local.db = Mock()
		frappe.local.lang = "en"
		self.logged = []
		self.plan = [PAYROLL, OWN_APP]
		self.launched = []
		self.sign_in(ADMIN)
		entry = Mock()
		entry.name = "the entry"
		entry.insert.return_value = entry
		logger = Mock()
		logger.info.side_effect = self.logged.append
		for target, name, value in (
			(frappe, "cache", FakeCache()),
			(frappe.translate, "get_all_translations", lambda lang: {}),
			(frappe, "get_roles", lambda *args: ROLES[frappe.session.user]),
			(frappe, "get_doc", Mock(return_value=entry)),
			(frappe, "get_system_settings", lambda key: None),
			(frappe, "logger", lambda *args, **kwargs: logger),
			(api, "get_bench_path", lambda: str(self.bench.root)),
			(api, "_email_settings", lambda: {"enabled": True, "recipients": ["one@example.com"]}),
			(api, "_outgoing_account", lambda: None),
			(api, "_launch", lambda folder, lock: self.launch(folder, lock)),
			(inventory, "read_sites_apart", lambda path: self.bench.sites),
			(inventory, "site_plan", lambda bench, sites: Plan(order=list(self.plan))),
			(inventory, "losses", lambda app: {"records": [], "total": 0, "others": []}),
			(uninstall_password, "stored_hash", lambda: HASH),
		):
			patcher = patch.object(target, name, value)
			patcher.start()
			self.addCleanup(patcher.stop)

	def sign_in(self, user):
		frappe.local.session = frappe._dict(user=user, sid="x", data=frappe._dict())

	def launch(self, folder, lock):
		"""Stands in for the runner: another process that has the lock and does nothing."""
		child = subprocess.Popen(
			[sys.executable, "-c", "import time; time.sleep(60)"], pass_fds=(lock.descriptor,)
		)
		self.launched.append((folder, child))
		self.addCleanup(child.wait)
		self.addCleanup(child.kill)

	def end_run(self):
		folder, child = self.launched[-1]
		child.kill()
		child.wait()
		return folder

	def start(self, password=PASSWORD, confirmation=CONFIRMATION, token=None):
		return api.start(token or api.preview()["token"], confirmation, password)

	def runs(self):
		path = self.bench.root / "logs" / "custom_app_uninstall"
		return list(path.iterdir()) if path.exists() else []

	@contextmanager
	def refused(self, message, error=frappe.ValidationError):
		with self.assertRaisesRegex(error, message):
			yield


class TestRole(AccessCase):
	def test_every_endpoint_refuses_a_user_without_the_role(self):
		run_id = self.start()["run_id"]
		calls = {
			"preview": (),
			"status": (run_id,),
			"start": ("token", CONFIRMATION, PASSWORD),
			"cancel": (run_id, PASSWORD),
			"password_is_temporary": (),
			"change_password": (PASSWORD, "another long password"),
		}
		for user in (USER, "Guest"):
			self.sign_in(user)
			for name, args in calls.items():
				with self.assertRaises(frappe.PermissionError, msg=(user, name)):
					getattr(api, name)(*args)
			self.assertEqual(api.access(), {"allowed": False})
		self.assertEqual(len(self.runs()), 1)
		self.assertIsNone(self.launched[0][0].cancel_request())

	def test_no_endpoint_is_missing_from_that_list_or_open_to_guests(self):
		names = {
			name
			for name, function in vars(api).items()
			if getattr(function, "__module__", "") == api.__name__ and function in frappe.whitelisted
		}
		self.assertEqual(
			names,
			{"access", "preview", "status", "start", "cancel", "password_is_temporary", "change_password"},
		)
		for name in names:
			self.assertNotIn(getattr(api, name), frappe.guest_methods, name)

	def test_what_changes_something_takes_only_post_so_frappe_checks_the_csrf_token(self):
		for name in ("preview", "start", "cancel", "change_password"):
			methods = frappe.allowed_http_methods_for_whitelisted_func[getattr(api, name)]
			self.assertEqual(methods, ["POST"], name)

	def test_a_configured_role_replaces_system_manager(self):
		frappe.local.conf[api.ROLES_KEY] = ["Super Administrator"]
		with self.assertRaises(frappe.PermissionError):
			api.preview()
		with patch.dict(ROLES, {USER: ["Super Administrator"]}):
			self.sign_in(USER)
			self.assertTrue(api.preview()["token"])


class TestStart(AccessCase):
	def test_the_right_password_starts_one_run(self):
		state = self.start()
		self.assertEqual((state["status"], state["started_by"], state["site"]), ("Starting", ADMIN, SITE))
		request = self.launched[0][0].request()
		self.assertEqual(request["apps"], [PAYROLL, OWN_APP])
		self.assertEqual(request["activity_log"], "the entry")

	def test_a_wrong_password_starts_nothing(self):
		for password in (WRONG, "", PASSWORD.upper(), PASSWORD + " ", None, HASH):
			with self.refused("not correct|Too many"):
				self.start(password)
		self.assertEqual((self.launched, self.runs()), ([], []))

	def test_the_typed_text_is_checked_on_the_server(self):
		for text in ("", "uninstall all", "UNINSTALL ALL ", "yes"):
			with self.refused("to confirm"):
				self.start(confirmation=text)
		self.assertEqual(self.launched, [])

	def test_five_wrong_passwords_lock_the_user_and_nobody_else(self):
		token = api.preview()["token"]
		for _attempt in range(uninstall_password.ATTEMPTS):
			with self.refused("not correct"):
				self.start(WRONG, token=token)
		with self.refused("Too many"):
			self.start(PASSWORD, token=token)
		with patch.dict(ROLES, {"other@example.com": ["System Manager"]}):
			self.sign_in("other@example.com")
			self.start()

	def test_the_same_request_twice_starts_one_run(self):
		token = api.preview()["token"]
		self.start(token=token)
		self.end_run()
		with self.refused("already used"):
			self.start(token=token)
		self.assertEqual(len(self.launched), 1)

	def test_a_token_belongs_to_the_user_who_saw_the_list(self):
		token = api.preview()["token"]
		with patch.dict(ROLES, {"other@example.com": ["System Manager"]}):
			self.sign_in("other@example.com")
			with self.refused("already used"):
				self.start(token=token)

	def test_a_list_that_changed_since_is_not_started(self):
		token = api.preview()["token"]
		self.plan = [PAYROLL, "new_app", OWN_APP]
		with self.refused("have changed"):
			self.start(token=token)
		self.assertEqual(self.launched, [])

	def test_a_second_run_is_refused_while_one_is_active(self):
		first, second = api.preview()["token"], api.preview()["token"]
		self.start(token=first)
		with self.refused("already running"):
			self.start(token=second)
		self.assertEqual(len(self.runs()), 1)
		self.end_run()
		self.start()

	def test_nothing_to_uninstall_gives_no_token(self):
		self.plan = []
		self.assertIsNone(api.preview()["token"])

	def test_a_run_that_cannot_be_launched_frees_the_lock(self):
		with patch.object(api, "_launch", side_effect=OSError("no process")), self.assertRaises(OSError):
			self.start()
		self.assertFalse(RunLock(self.bench.root).is_held())


class TestCancel(AccessCase):
	def setUp(self):
		super().setUp()
		self.run_id = self.start()["run_id"]
		self.folder = self.launched[0][0]

	def test_the_right_password_leaves_a_request_with_who_when_and_the_stage(self):
		state = self.folder.state()
		state["stage"] = {"text": "Uninstalling {0} from the site", "args": [PAYROLL]}
		self.folder.save_state(state)
		self.assertTrue(api.cancel(self.run_id, PASSWORD)["cancel_requested"])
		request = self.folder.cancel_request()
		self.assertEqual((request["by"], request["stage"]["args"]), (ADMIN, [PAYROLL]))
		self.assertTrue(request["at"])

	def test_a_wrong_password_does_not_interrupt_the_run(self):
		with self.refused("not correct"):
			api.cancel(self.run_id, WRONG)
		self.assertIsNone(self.folder.cancel_request())
		self.assertFalse(api.status(self.run_id)["cancel_requested"])

	def test_the_password_is_the_one_the_run_was_started_with(self):
		# The site's own copy is deleted while this app is uninstalled.
		with patch.object(uninstall_password, "stored_hash", lambda: None):
			api.cancel(self.run_id, PASSWORD)
		self.assertTrue(self.folder.cancel_request())

	def test_only_a_known_run_of_this_site(self):
		state = self.folder.state()
		for run_id in (
			"",
			"..",
			"../../sites",
			f"{self.run_id}/../{self.run_id}",
			"20261230-100000-" + "0" * 16,
		):
			with self.refused("not found", frappe.DoesNotExistError):
				api.cancel(run_id, PASSWORD)
		self.folder.save_state({**state, "site": "two.localhost"})
		for call in (lambda: api.cancel(self.run_id, PASSWORD), lambda: api.status(self.run_id)):
			with self.refused("not found", frappe.DoesNotExistError):
				call()
		self.assertIsNone(self.folder.cancel_request())

	def test_a_run_that_has_ended_cannot_be_cancelled(self):
		self.end_run()
		with self.refused("already ended"):
			api.cancel(self.run_id, PASSWORD)

	def test_a_run_whose_process_died_is_shown_as_interrupted(self):
		self.assertEqual(api.access()["active"]["run_id"], self.run_id)
		self.end_run()
		self.assertEqual(api.status(self.run_id)["status"], "Interrupted")
		self.assertIsNone(api.access()["active"])


class TestPassword(AccessCase):
	def test_no_answer_log_or_file_holds_a_password_or_shows_the_hash(self):
		preview = api.preview()
		started = api.start(preview["token"], CONFIRMATION, PASSWORD)
		folder = self.launched[0][0]
		for password in (WRONG, PASSWORD):
			try:
				api.cancel(started["run_id"], password)
			except frappe.ValidationError as error:
				self.assertNotIn(password, str(error))
		shown = json.dumps([preview, started, api.status(started["run_id"]), self.logged], default=str)
		files = "".join(path.read_text() for path in folder.path.iterdir())
		for text in (PASSWORD, WRONG):
			self.assertNotIn(text, shown + files)
		self.assertNotIn(HASH, shown)
		self.assertEqual((folder.path / "authorization").stat().st_mode & 0o777, 0o600)
		self.assertEqual(folder.path.stat().st_mode & 0o777, 0o700)

	def test_every_attempt_is_written_down(self):
		self.start()
		with self.refused("not correct"):
			self.start(WRONG)
		self.assertEqual([line["action"] for line in self.logged], ["started", "wrong password"])
		self.assertEqual({line["user"] for line in self.logged}, {ADMIN})

	def test_the_password_is_taken_out_of_the_request_before_anything_can_fail(self):
		frappe.local.form_dict = frappe._dict(password=PASSWORD)
		with self.refused("to confirm"):
			self.start(confirmation="no")
		self.assertNotIn("password", frappe.form_dict)

	def test_changing_it_takes_the_current_one_and_stores_only_a_new_hash(self):
		with patch.object(uninstall_password, "update_password") as update:
			with self.refused("not correct"):
				api.change_password(WRONG, "another long password")
			with self.refused("at least"):
				api.change_password(PASSWORD, "short")
			with self.refused("not used before"):
				api.change_password(PASSWORD, PASSWORD)
			update.assert_not_called()
			api.change_password(PASSWORD, "another long password")
		update.assert_called_once()

	def test_the_first_password_is_known_to_be_temporary(self):
		self.assertFalse(uninstall_password.is_temporary())
		with patch.object(uninstall_password, "stored_hash", lambda: uninstall_password.TEMPORARY_HASH):
			self.assertTrue(uninstall_password.is_temporary())
		self.assertTrue(passlibctx.identify(uninstall_password.TEMPORARY_HASH))

	def test_a_site_without_a_password_starts_nothing(self):
		with patch.object(uninstall_password, "stored_hash", lambda: None), self.refused("not correct"):
			self.start()


class TestSiteDuringTheRun(AccessCase):
	def test_it_is_read_only_without_developer_mode_and_then_as_it_was(self):
		path = self.bench.root / "sites" / SITE / "site_config.json"
		for extra in ({}, {"developer_mode": 1}, {"maintenance_mode": 1, "developer_mode": 0}):
			before = {"db_name": "none", **extra}
			path.write_text(json.dumps(before))
			saved = bench_ops._switch_read_only()
			during = json.loads(path.read_text())
			self.assertEqual((during["maintenance_mode"], during["allow_reads_during_maintenance"]), (1, 1))
			self.assertEqual((during["developer_mode"], during["max_queued_jobs"]), (0, 100_000))
			bench_ops._restore_config(saved)
			self.assertEqual(json.loads(path.read_text()), before)


class TestRealProcess(AccessCase):
	"""The real runner, started as ``api.start`` starts it, on a temporary bench whose site has no database."""

	def test_it_runs_apart_reports_the_failure_and_deletes_nothing(self):
		request = {
			"site": SITE,
			"user": ADMIN,
			"apps": [PAYROLL, OWN_APP],
			"activity_log": None,
			"email": {"enabled": False, "recipients": []},
		}
		folder = RunFolder.create(self.bench.root, request, HASH)
		lock = RunLock(self.bench.root)
		self.assertTrue(lock.take())
		LAUNCH(folder, lock)
		lock.let_go()
		self.assertTrue(RunLock(self.bench.root).is_held())
		for _wait in range(120):
			if not RunLock(self.bench.root).is_held():
				break
			time.sleep(0.5)
		state = folder.state()
		self.assertEqual(state["status"], "Failed", (folder.path / "process.log").read_text()[-2000:])
		self.assertTrue(state["error"])
		self.assertIsNone(folder.password_hash())
		for app in self.bench.sites[SITE]:
			self.assertTrue((self.bench.app(app) / app / "hooks.py").is_file(), app)


LAUNCH = api._launch

if __name__ == "__main__":
	unittest.main()
