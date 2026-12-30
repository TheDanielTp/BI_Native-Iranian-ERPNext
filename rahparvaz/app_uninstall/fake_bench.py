"""A bench in a temporary directory for the tests, with real git repositories and no site.

Nothing here connects to a database, runs ``bench`` or touches the bench the tests run from.
"""

import json
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from rahparvaz.app_uninstall import bench_ops
from rahparvaz.app_uninstall.folder import RunFolder
from rahparvaz.app_uninstall.inventory import OWN_APP
from rahparvaz.app_uninstall.policy import CORE_APPS, build_plan, note
from rahparvaz.app_uninstall.runner import Run

SITE = "one.localhost"
PAYROLL = "custom_payroll"
CORE = ["frappe", "erpnext", "hrms"]


def git(path, *args):
	who = ["-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "init.defaultBranch=main"]
	subprocess.run(["git", *who, "-C", str(path), *args], check=True, capture_output=True)


class TemporaryBench:
	"""``apps``, ``sites``, ``archived`` and ``config`` as bench lays them out."""

	def __init__(self, sites=None):
		self.root = Path(tempfile.mkdtemp(prefix="app-uninstall-test-")).resolve()
		for name in ("apps", "sites/assets", "archived/apps", "config", "logs", "remotes"):
			(self.root / name).mkdir(parents=True)
		self.sites = sites or {SITE: [*CORE, OWN_APP, PAYROLL]}
		for site in self.sites:
			(self.root / "sites" / site / "private" / "backups").mkdir(parents=True)
			(self.root / "sites" / site / "site_config.json").write_text("{}")
		for app in sorted({app for apps in self.sites.values() for app in apps or []}):
			self.add_app(app)

	def add_app(self, app, folder=None, name=None):
		"""An app whose only commit is on its remote, so nothing would be lost with it."""
		path = (folder or self.root / "apps") / (name or app)
		(path / app).mkdir(parents=True)
		(path / app / "hooks.py").write_text(f'app_name = "{app}"\n')
		(path / ".gitignore").write_text("__pycache__/\nsecret.txt\n")
		remote = self.root / "remotes" / f"{path.name}.git"
		git(self.root, "init", "--bare", str(remote))
		git(path, "init")
		git(path, "add", ".")
		git(path, "commit", "-m", "first")
		git(path, "remote", "add", "origin", str(remote))
		git(path, "push", "origin", "HEAD")
		git(path, "fetch", "origin")
		self.write_apps()
		return path

	def write_apps(self):
		apps = sorted(path.name for path in (self.root / "apps").iterdir())
		(self.root / "sites" / "apps.txt").write_text("\n".join(apps))
		(self.root / "sites" / "apps.json").write_text(json.dumps({app: {} for app in apps}))

	def archive(self, app, date="2026-08-24"):
		return self.add_app(app, self.root / "archived" / "apps", f"{app}-{date}")

	def app(self, app):
		return self.root / "apps" / app

	def remove(self):
		shutil.rmtree(self.root, ignore_errors=True)


class FakeBench(bench_ops.Bench):
	"""The real class with its two doors to the outside replaced: the commands it runs, and the work it does on a site.

	``remove_directory``, ``remove_copy`` and their checks are the real ones, on the temporary bench.
	"""

	config_age = 0

	def __init__(self, temporary, log_folder, requires=None):
		super().__init__(temporary.root, SITE, log_folder)
		self.temporary = temporary
		self.requires = (
			requires if requires is not None else {PAYROLL: [OWN_APP, "hrms"], OWN_APP: ["erpnext"]}
		)
		self.commands, self.published, self.emails = [], [], []
		self.failing, self.surviving, self.unreadable = set(), set(), set()
		self.tables = {}
		self.email_error = None
		self.is_read_only = False
		self.before_command = lambda command: None

	def sites(self):
		return {
			site: None if site in self.unreadable else list(apps)
			for site, apps in self.temporary.sites.items()
		}

	def plan(self):
		installed = self.temporary.sites[self.site]
		protected = {app: note("Core app") for app in CORE_APPS}
		plan = build_plan(installed, self.requires, protected, OWN_APP)
		return plan.order, plan.skipped, self.requires

	def footprint(self, app):
		return [app.title()], self.tables.get(app, [])

	def leftovers(self, app, modules):
		if app in self.temporary.sites[self.site]:
			return [note("It is still in the site's list of installed apps")]
		return []

	def settle(self, app):
		pass

	@contextmanager
	def read_only(self):
		self.is_read_only = True
		try:
			yield
		finally:
			self.is_read_only = False

	def publish(self, state, user, entry):
		self.published.append(json.loads(json.dumps(state)))

	def send_report(self, state, recipients):
		if self.email_error:
			raise self.email_error
		self.emails.append((recipients, json.loads(json.dumps(state))))
		return "Sent"

	def _command(self, command, folder, name):
		self.before_command(command)
		self.commands.append(command)
		verb = next(word for word in ("uninstall-app", "remove-app") if word in command)
		app = command[command.index(verb) + 1]
		if app in self.failing:
			(self.log_folder / f"{name}.log").write_text("the database said no")
			raise bench_ops.OperationError(note("{0} failed: {1}", name, "the database said no"))
		if app in self.surviving:
			return  # like Frappe's command, which only prints that it refused
		if verb == "uninstall-app":
			self.temporary.sites[self.site].remove(app)
		else:
			shutil.rmtree(self.temporary.app(app))
			self.temporary.write_apps()


def new_run(temporary, apps=(PAYROLL, OWN_APP), email=None, **options):
	request = {
		"site": SITE,
		"user": "admin@example.com",
		"apps": list(apps),
		"activity_log": None,
		"email": email or {"enabled": True, "recipients": ["one@example.com", "two@example.com"]},
	}
	folder = RunFolder.create(temporary.root, request, "a hash")
	return Run(folder, FakeBench(temporary, folder.path, **options))


def events(run):
	lines = (run.folder.path / "log.jsonl").read_text(encoding="utf-8").splitlines()
	return [json.loads(line) for line in lines]
