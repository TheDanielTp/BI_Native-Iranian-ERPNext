"""A bench in a temporary directory for the tests, with real git repositories and no site, database or service.

Nothing here runs ``bench`` or ``pip``, connects anywhere, or touches the bench the tests run from.
"""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from rahparvaz.app_uninstall import cleaning, survey
from rahparvaz.app_uninstall.database import DatabaseError
from rahparvaz.app_uninstall.folder import RunFolder
from rahparvaz.app_uninstall.runner import Run

OWN, OTHER = "one.localhost", "two.localhost"
CORE = ["frappe", "erpnext", "hrms"]
CUSTOM = ["custom_payroll", "rahparvaz"]
CREDENTIALS = {"database": {"login": "root", "password": "the database secret"}, "mail": None}


def git(path, *args):
	who = ["-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "init.defaultBranch=main"]
	done = subprocess.run(["git", *who, "-C", str(path), *args], check=True, capture_output=True, text=True)
	return done.stdout.strip()


class TemporaryBench:
	"""Laid out as bench does it, with what a used bench collects: backups, archives, logs, notes and settings."""

	def __init__(self):
		self.top = Path(tempfile.mkdtemp(prefix="bench-reset-test-")).resolve()
		self.root = self.top / "the-bench"
		for name in (
			"apps",
			"sites/assets/js",
			"archived/apps/old-2026-01-01",
			"archived/sites/gone",
			"config/pids",
		):
			(self.root / name).mkdir(parents=True)
		for name in ("logs", "env/bin", "sites/assets/locale/fa/LC_MESSAGES"):
			(self.root / name).mkdir(parents=True)
		self.write("Procfile", "web: bench serve\n")
		self.write("patches.txt", "")
		self.write("notes about our server.txt", "ours")
		self.write("logs/web.log", "custom_payroll failed")
		self.write("sites/old-dump.sql.gz", "a dump")
		self.write("sites/currentsite.txt", OWN)
		for app in [*CORE, *CUSTOM]:
			self.add_app(app)
			(self.root / "sites" / "assets" / app).symlink_to(self.root / "apps" / app / app)
			self.write(f"sites/assets/locale/fa/LC_MESSAGES/{app}.mo", "")
		self.write("sites/apps.txt", "\n".join([*CORE, *CUSTOM]))
		self.write("sites/apps.json", json.dumps({app: {} for app in [*CORE, *CUSTOM]}))
		self.write("sites/excluded_apps.txt", "custom_payroll")
		built = {f"{app}.bundle.js": f"/assets/{app}/dist/js/{app}.js" for app in [*CORE, *CUSTOM]}
		self.write("sites/assets/assets.json", json.dumps(built))
		self.write(
			"sites/common_site_config.json",
			json.dumps({"webserver_port": 8000, "db_host": "db", "default_site": OWN, "our_key": "x"}),
		)
		for site in (OWN, OTHER):
			self.add_site(site)

	def write(self, name, text):
		path = self.root / name
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_text(text)
		return path

	def add_site(self, site, **config):
		database = "_" + site.split(".")[0]
		self.write(
			f"sites/{site}/site_config.json", json.dumps({"db_name": database, "db_password": "p", **config})
		)
		self.write(f"sites/{site}/private/backups/20260101_010101-{site}-database.sql.gz", "all the books")
		self.write(f"sites/{site}/private/files/contract.pdf", "a contract")
		self.write(f"sites/{site}/public/files/logo.png", "a logo")

	def add_app(self, app):
		"""An app whose only commit is on its remote, so nothing would be lost with it."""
		path = self.root / "apps" / app
		self.write(f"apps/{app}/{app}/hooks.py", f'app_name = "{app}"\n')
		self.write(f"apps/{app}/.gitignore", "__pycache__/\nsecret.txt\nnode_modules/\n")
		remote = self.top / "remotes" / f"{app}.git"
		remote.mkdir(parents=True)
		git(remote, "init", "--bare")
		git(path, "init")
		git(path, "add", ".")
		git(path, "commit", "-m", "first")
		git(path, "remote", "add", "upstream", str(remote))
		git(path, "push", "upstream", "HEAD")
		git(path, "fetch", "upstream")
		if app in CORE:
			git(path, "remote", "set-url", "upstream", f"https://github.com/frappe/{app}")
		return path

	def app(self, app):
		return self.root / "apps" / app

	def files(self):
		"""Every path of the bench outside git's own directories."""
		paths = (path.relative_to(self.root).as_posix() for path in self.root.rglob("*"))
		return sorted(path for path in paths if ".git/" not in path)

	def remove(self):
		shutil.rmtree(self.top, ignore_errors=True)


class FakeBench(cleaning.Bench):
	"""The real class on the temporary bench, without its doors to the outside: commands and Redis."""

	def __init__(self, temporary, log_folder):
		super().__init__(temporary.root, log_folder)
		self.commands, self.cleaned_from_redis = [], []
		self.manages_processes = True

	def uninstall_packages(self, apps):
		self.commands.append(["pip", "uninstall", *apps])
		return [app.replace("_", "-") for app in apps]

	def clean_redis(self, sites):
		self.commands.append(["clean Redis"])
		self.cleaned_from_redis += [site["name"] for site in sites]

	def restart(self):
		self.commands.append(["bench", "restart"])
		return self.manages_processes

	def _command(self, command, name, timeout=None):
		raise AssertionError(f"A test tried to run {command}")


class FakeServer:
	"""The database server: which databases exist, and what was asked of it."""

	databases = frozenset()

	def __init__(self, database, login, password):
		self.dropped, self.failing, self.closed = [], set(), False
		if password != CREDENTIALS["database"]["password"]:
			raise DatabaseError("db:3306: Access denied")

	def check(self, names):
		pass

	def drop(self, name, user, gone):
		if name in self.failing:
			raise DatabaseError(f"db:3306: {name} is still in use")
		self.dropped.append(name)
		type(self).databases = self.databases - {name}
		return True

	def exists(self, name):
		return name in self.databases

	def close(self):
		self.closed = True


def new_run(temporary, email=None, credentials=CREDENTIALS, server=None):
	plan = survey.look(temporary.root)
	folder = RunFolder.create(
		temporary.root,
		{
			"site": OWN,
			"host": "old-server",
			"user": "Administrator",
			"address": "192.0.2.7",
			"fingerprint": survey.fingerprint(plan) if not plan["blockers"] else None,
			"email": email or {"enabled": False, "recipients": []},
		},
		"a hash",
	)
	FakeServer.databases = {"_one", "_two", "_another_bench"}
	return Run(folder, FakeBench(temporary, folder.path), credentials, server or FakeServer)


def events(run):
	lines = (run.folder.path / "log.jsonl").read_text(encoding="utf-8").splitlines()
	return [json.loads(line) for line in lines]
