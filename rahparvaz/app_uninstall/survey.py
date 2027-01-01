"""What is on the bench and what a run would delete. Everything here only looks, and needs no site or database."""

import hashlib
import json
import os
import re
import socket
import subprocess
from pathlib import Path

from rahparvaz.app_uninstall.policy import (
	BEING_DELETED,
	CORE_APPS,
	KEPT_IN_ASSETS,
	KEPT_IN_BENCH,
	KEPT_IN_SITES,
	KEPT_SETTINGS,
	note,
)

PROTECTED_KEY = "custom_app_uninstall_protected_apps"
OFFICIAL_REMOTE = re.compile(r"(https?://|ssh://|git://)?([^@/\s]+@)?github\.com[:/]frappe/", re.IGNORECASE)
DATABASE_NAME = re.compile(r"[A-Za-z0-9_$-]{1,64}")
SYSTEM_DATABASES = {"mysql", "information_schema", "performance_schema", "sys"}
BACKUP_NAME = (
	r"\d{{8}}_\d{{6}}-{}(-partial)?-(database|files|private-files|site_config_backup)(-enc)?\.[a-z.]+"
)
# Ignored files that a build or a tool makes again. Any other ignored file exists only here.
REBUILT = {"__pycache__", "node_modules", "dist", ".ruff_cache", ".pytest_cache", ".mypy_cache"}
GIT_TIMEOUT = 300


class GitError(Exception):
	pass


def look(bench):
	"""The plan: what goes, what stays, what is lost for good and what forbids a run. It can be written as JSON."""
	bench = Path(bench).resolve()
	blockers = _misplaced(bench)
	if blockers:
		return {"bench": str(bench), "host": socket.gethostname(), "blockers": blockers}
	common = _read_config(bench / "sites" / "common_site_config.json")
	sites, links = _sites(bench, common, blockers)
	apps, kept_apps, changed = _apps(bench, common, sites, blockers)
	return {
		"bench": str(bench),
		"host": socket.gethostname(),
		"container": Path("/.dockerenv").exists(),
		"sites": sites,
		"apps": apps,
		"kept_apps": kept_apps,
		"changed": changed,
		"others": _others(bench, sites, apps, kept_apps),
		"backups_outside": _backups_outside(bench, sites),
		"links": links,
		"settings": sorted(set(common) - KEPT_SETTINGS),
		"blockers": blockers,
	}


def fingerprint(plan):
	"""Two plans with the same one delete the same things. Counts that change by the hour are left out."""
	approved = {
		**plan,
		"sites": [{key: site[key] for key in ("name", "database")} for site in plan["sites"]],
		"backups_outside": sorted({os.path.dirname(path) for path in plan["backups_outside"]}),
	}
	return hashlib.sha256(json.dumps(approved, sort_keys=True).encode()).hexdigest()


def losses(plan):
	"""The apps whose code would be lost for good, as far as git can tell."""
	return [row for row in [*plan["apps"], *plan["changed"]] if row["unsaved"]]


# --- The bench ----------------------------------------------------------------------------------


def _misplaced(bench):
	found = []
	for name in ("apps", "sites", "sites/assets", "env", "config", "logs"):
		path = bench / name
		if path.is_symlink() or not path.is_dir():
			found.append(note("{0} is not a directory of this bench", name))
	if not os.access(bench.parent, os.W_OK | os.X_OK):
		found.append(note("The report can't be written: {0} is not writable", bench.parent))
	return found


def _others(bench, sites, apps, kept_apps):
	"""The paths, relative to the bench, that a new installation doesn't have and that are neither a site nor an app."""
	names = {site["name"] for site in sites}
	known = {row["app"] for row in [*apps, *kept_apps]}
	kept = {row["app"] for row in kept_apps}
	found = [name for name in sorted(os.listdir(bench)) if name not in KEPT_IN_BENCH]
	for folder, stays in (
		("apps", known),
		("sites", KEPT_IN_SITES | names),
		("sites/assets", KEPT_IN_ASSETS | kept),
	):
		found += [f"{folder}/{name}" for name in sorted(os.listdir(bench / folder)) if name not in stays]
	return found


# --- The sites ----------------------------------------------------------------------------------


def _sites(bench, common, blockers):
	sites, links = [], []
	for name in sorted(os.listdir(bench / "sites")):
		path = bench / "sites" / name
		if name in KEPT_IN_SITES or not (path / "site_config.json").is_file():
			continue
		if path.is_symlink():
			# Another name for a site of this bench: only the link goes, with the other files.
			if path.resolve().parent != bench / "sites":
				blockers.append(
					note("The site {0} is a link to {1}, outside this bench", name, path.resolve())
				)
			continue
		try:
			config = {**common, **_read_config(path / "site_config.json")}
			database = _database(config)
		except ValueError as error:
			blockers.append(note("The site {0} can't be deleted: {1}", name, error))
			continue
		site = {"name": name, "database": database, "backups": len(_files(path / "private" / "backups"))}
		if config.get("backup_path"):
			site["backup_path"] = str((path / config["backup_path"]).resolve())
		sites.append(site)
		links += _links_outside(bench, path)
	blockers += _shared_databases(bench, sites)
	return sites, links


def _shared_databases(bench, sites):
	"""A site's directory that was copied has the same database as the original, so deleting the one breaks the other. Looks
	in this bench and in the benches beside it; ``database.Server.check`` looks for other computers."""
	users = {}
	for folder in [bench, *(path for path in sorted(bench.parent.iterdir()) if path != bench)]:
		try:
			for path in sorted(folder.glob("sites/*/site_config.json")):
				if not path.parent.is_symlink():
					users.setdefault(_read_config(path).get("db_name"), []).append(path.parent)
		except OSError, ValueError:
			continue  # another user's, or not a bench
	found = {}
	for site in sites:
		paths = users.get(site["database"]["name"], [])
		if len(paths) > 1:
			found[site["database"]["name"]] = ", ".join(map(str, paths))
	return [note("The database {0} belongs to more than one site: {1}", *item) for item in found.items()]


def _database(config):
	"""Where the site's database is, as Frappe's ``get_site_config`` works it out. Never its password."""
	kind = os.environ.get("FRAPPE_DB_TYPE") or config.get("db_type") or "mariadb"
	if kind != "mariadb":
		raise ValueError(f"its database is {kind}, and only MariaDB is supported")
	if config.get("extra_config"):
		raise ValueError("a part of its configuration comes from a program (extra_config)")
	user = str(os.environ.get("FRAPPE_DB_USER") or config.get("db_user") or "")
	name = str(os.environ.get("FRAPPE_DB_NAME") or config.get("db_name") or user)
	if not DATABASE_NAME.fullmatch(name) or name.lower() in SYSTEM_DATABASES:
		raise ValueError(f"{name!r} is not the name of a site's database")
	return {
		"name": name,
		"user": user or name,
		"host": str(os.environ.get("FRAPPE_DB_HOST") or config.get("db_host") or "127.0.0.1"),
		"port": int(os.environ.get("FRAPPE_DB_PORT") or config.get("db_port") or 3306),
		"socket": os.environ.get("FRAPPE_DB_SOCKET") or config.get("db_socket"),
		"ssl": {key: config.get(f"db_ssl_{key}") for key in ("ca", "cert", "key", "check_hostname")}
		if config.get("db_ssl_ca")
		else None,
	}


def _links_outside(bench, site):
	"""Links in the site's directory to a place outside the bench. The link goes, what it leads to stays."""
	folders = [site, site / "public", site / "private"]
	return [
		{"link": str(path.relative_to(bench)), "target": str(path.resolve())}
		for folder in folders
		if folder.is_dir()
		for path in sorted(folder.iterdir())
		if path.is_symlink() and not path.resolve().is_relative_to(bench)
	]


def _backups_outside(bench, sites):
	"""Frappe's backups of these sites in a ``backup_path`` outside the bench. Only files with the site's own name."""
	found = []
	for site in sites:
		folder = Path(site.get("backup_path") or bench)
		if folder.is_relative_to(bench):
			continue
		name = re.compile(BACKUP_NAME.format(re.escape(site["name"].replace(".", "_"))))
		found += [str(folder / file) for file in _files(folder) if name.fullmatch(file)]
	return found


def _files(folder):
	return sorted(entry.name for entry in os.scandir(folder) if entry.is_file()) if folder.is_dir() else []


def _read_config(path):
	if not path.is_file():
		return {}
	value = json.loads(path.read_text(encoding="utf-8") or "{}")
	if not isinstance(value, dict):
		raise ValueError(f"{path.name} is not a list of settings")
	return value


# --- The apps -----------------------------------------------------------------------------------


def _apps(bench, common, sites, blockers):
	"""``(apps to delete, apps that stay, apps that stay and were changed)``."""
	protected = _protected(bench, common, sites)
	doomed, kept, changed = [], [], []
	for path in sorted((bench / "apps").iterdir()):
		if not path.is_dir():
			continue
		app = path.name
		if path.is_symlink():
			if app in CORE_APPS:
				blockers.append(note("{0} is a link to another place", f"apps/{app}"))
			doomed.append({"app": app, "unsaved": []})
			continue
		if app not in CORE_APPS and (path / BEING_DELETED).exists():
			doomed.append({"app": app, "unsaved": []})  # a run died here, and git can't read what is left
			continue
		reason = _why_kept(path, protected)
		if not reason:
			doomed.append({"app": app, "unsaved": unsaved_work(path)})
			if worktrees := linked_worktrees(path):
				blockers.append(
					note(
						"apps/{0} has {1} linked git worktrees, whose work would be destroyed", app, worktrees
					)
				)
			continue
		kept.append({"app": app, "reason": reason})
		# Only an official repository can be put back to what Frappe published. What git ignores there is made by the build.
		if app not in protected and (path / ".git").exists():
			unsaved = unsaved_work(path, with_ignored=False)
			if unsaved:
				changed.append({"app": app, "unsaved": unsaved})
	return doomed, kept, changed


def _protected(bench, common, sites):
	found = set()
	for config in [
		common,
		*(_read_config(bench / "sites" / site["name"] / "site_config.json") for site in sites),
	]:
		names = config.get(PROTECTED_KEY) or []
		found |= {names} if isinstance(names, str) else set(names)
	return found


def _why_kept(path, protected):
	if path.name in CORE_APPS:
		return note("Core app")
	if path.name in protected:
		return note("Protected in the configuration")
	try:
		return note("Official Frappe app") if is_official(path) else None
	except GitError as error:
		return note("Its origin could not be checked: {0}", error)


def git(path, *args):
	# No hook of the repository runs, and a repository of another user is read too.
	settings = ["-c", "safe.directory=*", "-c", "core.quotePath=false", "-c", "core.hooksPath=/dev/null"]
	try:
		result = subprocess.run(
			["git", *settings, "-C", str(path), *args],
			capture_output=True,
			text=True,
			errors="replace",
			timeout=GIT_TIMEOUT,
			env={**os.environ, "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0"},
		)
	except (OSError, subprocess.TimeoutExpired) as error:
		raise GitError(type(error).__name__) from error
	if result.returncode:
		raise GitError(result.stderr.strip().splitlines()[-1] if result.stderr.strip() else "git failed")
	return result.stdout


def official_remotes(path):
	"""The names of its git remotes that are a repository of Frappe's own organisation."""
	if not (Path(path) / ".git").exists():
		return []
	lines = [line.split("\t") for line in git(path, "remote", "-v").splitlines()]
	return list(dict.fromkeys(name for name, url in lines if OFFICIAL_REMOTE.match(url)))


def is_official(path):
	return bool(official_remotes(path))


def linked_worktrees(path):
	folder = path / ".git" / "worktrees"
	return len(list(folder.iterdir())) if folder.is_dir() else 0


def unsaved_work(path, with_ignored=True):
	"""What exists only in this directory: a list of notes, empty when nothing would be lost."""
	try:
		return _unsaved_work(Path(path), with_ignored)
	except (GitError, OSError) as error:
		return [note("Its git state could not be checked: {0}", error)]


def _unsaved_work(path, with_ignored):
	if not (path / ".git").exists():
		return [note("It is not a git repository, so its code may exist only here")]
	found = []
	if not git(path, "remote").strip():
		found.append(note("It has no git remote, so its commits exist only here"))
	else:
		commits = int(git(path, "rev-list", "--count", "HEAD", "--branches", "--tags", "--not", "--remotes"))
		if commits:
			found.append(note("{0} commits are not on a remote", commits))
	stashes = len(git(path, "stash", "list").splitlines())
	if stashes:
		found.append(note("{0} stashed changes", stashes))
	changed, ignored = _changes(path)
	if changed:
		found.append(note("{0} files have changes that are not committed", changed))
	if ignored and with_ignored:
		found.append(note("Files that git ignores exist only here: {0}", _first(ignored)))
	return found


def _changes(path):
	"""``(how many files git would show as changed or new, ignored files that no tool makes again)``."""
	changed, ignored = 0, []
	# -z: names with spaces or quotes stay whole. A rename is followed by its old name, which has no status of its own.
	entries = iter(
		git(path, "status", "--porcelain", "-z", "--ignored", "--untracked-files=normal").split("\0")
	)
	for entry in entries:
		if not entry:
			continue
		status, name = entry[:2], entry[3:]
		if status == "!!":
			if not is_rebuilt(name):
				ignored.append(name)
			continue
		if status == "??" and is_python_cache(name):  # an app without a .gitignore
			continue
		changed += 1
		if "R" in status or "C" in status:
			next(entries, None)
	return changed, ignored


def is_rebuilt(name):
	parts = name.rstrip("/").split("/")
	return bool(REBUILT & set(parts)) or parts[-1].endswith((".pyc", ".egg-info"))


def is_python_cache(name):
	return name.endswith(".pyc") or "__pycache__" in name.rstrip("/").split("/")


def _first(names, count=5):
	shown = ", ".join(names[:count])
	return f"{shown}, …" if len(names) > count else shown
