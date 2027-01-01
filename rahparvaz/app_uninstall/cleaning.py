"""Every change a run makes on the disk, in the Python environment and in Redis. Databases are in ``database``.

Nothing here decides what goes: that is the plan of ``survey``. ``Bench.delete`` still refuses a path that must stay.
"""

import errno
import importlib.metadata
import importlib.util
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

import redis
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from rahparvaz.app_uninstall import survey
from rahparvaz.app_uninstall.policy import BEING_DELETED, CORE_APPS, KEPT_IN_BENCH, KEPT_IN_SITES, note

TOOLS = {"pip", "setuptools", "wheel", "uv"}
SHOWN_OUTPUT = 500
RESTART_TIMEOUT = 300


class CleaningError(Exception):
	"""An operation failed; ``note`` says which and why."""

	def __init__(self, message):
		super().__init__(message["text"].format(*message["args"]))
		self.note = message


class Bench:
	def __init__(self, root, log_folder):
		self.root = Path(root).resolve()
		self.sites = self.root / "sites"
		self.log_folder = Path(log_folder)

	# --- Deleting ---

	def cannot_delete(self, names):
		"""Directories among these, at any depth, that this user may not empty. Files of another user are no obstacle."""
		found = []
		for name in names:
			path = self.root / name
			if path.is_symlink() or not path.is_dir():
				continue
			for folder, folders, files in os.walk(path):
				if (folders or files) and not os.access(folder, os.W_OK | os.X_OK):
					found.append(folder)
		return found

	def delete(self, name):
		"""Delete one file, link or directory of the bench, named by its path in it. A link goes without its target."""
		path = self.root / name
		# Without "..", and with no link on the way to it, the path is really inside the bench.
		if ".." in path.parts or not path.is_relative_to(self.root) or path.parent.resolve() != path.parent:
			raise CleaningError(note("{0} is not a path of this bench", name))
		if _must_stay(path.relative_to(self.root).as_posix()):
			raise CleaningError(note("{0} is a part of the bench", name))
		if path.is_dir() and not path.is_symlink():
			self._delete_folder(path)
		else:
			path.unlink(missing_ok=True)

	def _delete_folder(self, path):
		"""Moved out of its place first, in one step. If this process dies meanwhile, the next look finds rubbish in the
		bench's folder, and not half an app or site that it can't recognise."""
		aside = path
		if path.parent != self.root:
			aside = self.root / f"being-deleted-{path.name}-{secrets.token_hex(4)}"
			try:
				path.rename(aside)
			except OSError:
				# A mounted directory, or one that comes from a Docker image, can't be moved. So it gets a mark that goes last.
				aside = path
				(path / BEING_DELETED).touch()
				for entry in list(path.iterdir()):
					if entry.name != BEING_DELETED:
						_delete_tree(entry) if entry.is_dir() and not entry.is_symlink() else entry.unlink()
		_delete_tree(aside)
		if os.path.lexists(path):
			_delete_tree(path)  # a process that still ran made it again

	def delete_backup_outside(self, path):
		"""One backup file in a site's ``backup_path`` outside the bench."""
		path = Path(path)
		if path.is_symlink() or not path.is_file():
			raise CleaningError(note("{0} is not a backup file", path))
		path.unlink()

	def empty_logs(self):
		for name in sorted(os.listdir(self.root / "logs")):
			self.delete(f"logs/{name}")

	# --- Apps ---

	def uninstall_packages(self, apps):
		"""The Python packages of these apps, and those that only they needed. The names of what was removed."""
		names = packages_only_for(apps, self.root / "apps")
		if not names:
			return []
		if importlib.util.find_spec("pip"):
			command = [sys.executable, "-m", "pip", "uninstall", "-y", *names]
		elif uv := _find("uv"):
			command = [uv, "pip", "uninstall", "--python", sys.executable, *names]
		else:
			raise CleaningError(note("Neither pip nor uv was found"))
		self._command(command, "packages")
		return names

	def put_back(self, app):
		"""An official app as Frappe published it: without edits, added files, stashes, local commits and local branches."""
		path = self.root / "apps" / app
		try:
			branch = survey.git(path, "rev-parse", "--abbrev-ref", "HEAD").strip()
			target = "HEAD"
			if int(survey.git(path, "rev-list", "--count", "HEAD", "--not", "--remotes")):
				target = self._published(path, branch)
			survey.git(path, "reset", "--hard", target)
			survey.git(path, "clean", "-ffd")
			survey.git(path, "stash", "clear")
			for other in survey.git(path, "for-each-ref", "--format=%(refname:short)", "refs/heads").split():
				if other != branch:
					survey.git(path, "branch", "-D", other)
		except survey.GitError as error:
			raise CleaningError(note("apps/{0} could not be put back: {1}", app, error)) from error

	def _published(self, path, branch):
		known = survey.git(path, "for-each-ref", "--format=%(refname:short)", "refs/remotes").split()
		for remote in survey.official_remotes(path):
			if f"{remote}/{branch}" in known:
				return f"{remote}/{branch}"
		raise CleaningError(
			note(
				"apps/{0} has local commits, and what Frappe published for its branch is not known here",
				path.name,
			)
		)

	# --- What names the deleted sites and apps ---

	def clean_lists(self, kept):
		listed = self.sites / "apps.txt"
		apps = listed.read_text(encoding="utf-8").split() if listed.exists() else []
		_replace(listed, "\n".join(app for app in apps if app in kept))
		states = self.sites / "apps.json"
		if states.exists():
			known = json.loads(states.read_text(encoding="utf-8") or "{}")
			_replace(
				states, json.dumps({app: state for app, state in known.items() if app in kept}, indent=4)
			)

	def clean_settings(self, keys):
		path = self.sites / "common_site_config.json"
		if keys and path.exists():
			config = json.loads(path.read_text(encoding="utf-8"))
			config = {key: value for key, value in config.items() if key not in keys}
			_replace(path, json.dumps(config, indent=1, sort_keys=True))

	def clean_assets(self, kept):
		"""The built files of the deleted apps in the lists of ``bench build``, and their translations."""
		for name in ("assets.json", "assets-rtl.json"):
			path = self.sites / "assets" / name
			if not path.exists():
				continue
			built = json.loads(path.read_text(encoding="utf-8") or "{}")
			built = {bundle: file for bundle, file in built.items() if file.split("/")[2] in kept}
			_replace(path, json.dumps(built, indent=4))
		for path in (self.sites / "assets" / "locale").glob("*/LC_MESSAGES/*.mo"):
			if path.stem not in kept:
				path.unlink()

	def clean_redis(self, sites):
		"""What the deleted sites left in Redis: cached records, sessions and background jobs. Other benches may share it."""
		config = json.loads((self.sites / "common_site_config.json").read_text(encoding="utf-8"))
		queue = config.get("bench_id") or str(self.root).strip("/").replace("/", "-")
		patterns = [f"rq:{kind}:{_literal(queue)}:*" for kind in ("queue", "finished", "failed", "wip")]
		patterns += [f"rq:{kind}:{_literal(queue)}:*" for kind in ("deferred", "scheduled", "canceled")]
		# What Frappe caches for the whole bench, and for a request whose site doesn't exist. It makes both again.
		patterns += ["assets_json", "None|*"]
		for site in sites:
			patterns += [f"{_literal(site['database']['name'])}|*", f"rq:*:{_literal(site['name'])}||*"]
		for url in sorted(
			{config[key] for key in ("redis_cache", "redis_queue", "redis_socketio") if config.get(key)}
		):
			try:
				with redis.from_url(url, socket_timeout=60, socket_connect_timeout=10) as client:
					for pattern in patterns:
						for keys in _batches(client.scan_iter(match=pattern, count=1000)):
							client.unlink(*keys)
					_forget_on_disk(client)
			except redis.RedisError as error:
				raise CleaningError(note("Redis could not be cleaned: {0}", type(error).__name__)) from None

	def renew_nginx(self):
		"""The web server's configuration names every site. False if the bench has none."""
		if not (self.root / "config" / "nginx.conf").exists():
			return False
		self._bench("nginx", "setup", "nginx", "--yes")
		return True

	def still_named_in_config(self, names):
		"""``[(file, name)]`` for the configuration files that still name a deleted site or app."""
		found = []
		files = [
			path for path in (self.root / "config").rglob("*") if path.is_file() and path.suffix != ".rdb"
		]
		for path in [*files, self.root / "Procfile", self.sites / "common_site_config.json"]:
			text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
			found += [
				(path.relative_to(self.root).as_posix(), name)
				for name in names
				if re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", text)
			]
		return found

	# --- The processes ---

	def restart(self):
		"""Restart the web server and the workers, which still run the deleted code. False if nothing here manages them."""
		config = json.loads((self.sites / "common_site_config.json").read_text(encoding="utf-8"))
		if not shutil.which("supervisorctl") and not config.get("restart_systemd_on_update"):
			return False
		self._bench("restart", "restart", timeout=RESTART_TIMEOUT)
		return True

	def _bench(self, name, *arguments, timeout=None):
		bench = _find("bench")
		if not bench:
			raise CleaningError(note("The bench command was not found"))
		self._command([bench, *arguments], name, timeout)

	def _command(self, command, name, timeout=None):
		output = self.log_folder / f"{name}.log"
		with open(output, "ab") as file:
			try:
				result = subprocess.run(
					command,
					cwd=self.root,
					stdin=subprocess.DEVNULL,
					stdout=file,
					stderr=file,
					timeout=timeout,
				)
			except subprocess.TimeoutExpired as error:
				raise CleaningError(note("{0} took too long", Path(command[0]).name)) from error
		if result.returncode:
			text = output.read_text(encoding="utf-8", errors="replace").strip()
			said = text.splitlines()[-1].strip()[-SHOWN_OUTPUT:] if text else ""
			shown = " ".join([Path(command[0]).name, *command[1:4]])
			raise CleaningError(note("{0} failed: {1}", shown, said))


def _must_stay(name):
	kept = {
		*KEPT_IN_BENCH,
		*(f"sites/{part}" for part in KEPT_IN_SITES),
		*(f"apps/{app}" for app in CORE_APPS),
	}
	return name in (".", *kept)


def _delete_tree(path):
	"""A process may still write into the directory while it is being deleted, so it gets a few more tries."""
	for attempt in range(5):
		try:
			shutil.rmtree(path)
		except FileNotFoundError:
			pass
		except OSError as error:
			if error.errno != errno.ENOTEMPTY or attempt == 4:
				raise
		if not os.path.lexists(path):
			return
		time.sleep(1)
	raise CleaningError(note("{0} is still there", path))


def _replace(path, text):
	"""Write the file in one step, with the rights it had."""
	temporary = path.with_name(f".{path.name}.tmp")
	temporary.write_text(text, encoding="utf-8")
	if path.exists():
		shutil.copymode(path, temporary)
	os.replace(temporary, path)


def _find(program):
	return shutil.which(program) or shutil.which(program, path=str(Path.home() / ".local" / "bin"))


# --- Redis --------------------------------------------------------------------------------------


def _literal(text):
	"""The text inside a Redis pattern, where some characters have a meaning."""
	return re.sub(r"([\\*?\[\]])", r"\\\1", text)


def _batches(keys, size=1000):
	batch = []
	for key in keys:
		batch.append(key)
		if len(batch) == size:
			yield batch
			batch = []
	if batch:
		yield batch


def _forget_on_disk(client):
	"""Redis keeps the queue in a file too, and writes it again only now and then."""
	try:
		client.save()
	except redis.ResponseError:
		pass  # it is being written right now, or this server allows no such command


# --- Python packages ----------------------------------------------------------------------------


def packages_only_for(apps, apps_folder):
	"""The packages installed from these apps' directories, and their requirements that no other package asks for."""
	installed = {}
	for package in importlib.metadata.distributions():
		if package.metadata["Name"]:
			installed.setdefault(canonicalize_name(package.metadata["Name"]), package)
	doomed = {name for name, package in installed.items() if name in map(canonicalize_name, apps)}
	doomed |= {name for name, package in installed.items() if _installed_from(package, apps_folder) in apps}
	doomed -= {canonicalize_name(app) for app in CORE_APPS}

	wanted = {name: _requirements(package) for name, package in installed.items()}
	waiting = list(doomed)
	candidates = set()
	while waiting:
		for name, is_optional in wanted[waiting.pop()]:
			if not is_optional and name in installed and name not in candidates | doomed | TOOLS:
				candidates.add(name)
				waiting.append(name)
	while free := {
		name
		for name in candidates
		if not any(
			name == needed
			for other in set(installed) - doomed - {name}
			for needed, _optional in wanted[other]
		)
	}:
		doomed |= free
		candidates -= free
	return sorted(doomed)


def _requirements(package):
	"""``[(name, whether only an extra asks for it)]``."""
	parsed = [Requirement(text) for text in package.requires or []]
	return [(canonicalize_name(row.name), "extra" in str(row.marker or "")) for row in parsed]


def _installed_from(package, apps_folder):
	"""The app whose directory the package was installed from, or None."""
	source = json.loads(package.read_text("direct_url.json") or "{}").get("url", "")
	if not source.startswith("file://"):
		return None
	path = Path(unquote(urlparse(source).path))
	return (
		path.relative_to(apps_folder).parts[0]
		if path.is_relative_to(apps_folder) and path != apps_folder
		else None
	)
