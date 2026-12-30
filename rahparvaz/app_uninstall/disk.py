"""Which directories and backup copies a run may delete. These functions only look; the deleting is in ``bench_ops``."""

import ast
import gzip
import os
import re
import stat
import subprocess
from pathlib import Path

from rahparvaz.app_uninstall.policy import note

APP_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
OFFICIAL_REMOTE = re.compile(r"(https?://|ssh://|git://)?([^@/\s]+@)?github\.com[:/]frappe/", re.IGNORECASE)
# Ignored files that a build or a tool makes again. Any other ignored file exists only here.
REBUILT = {"__pycache__", "node_modules", "dist", ".ruff_cache", ".pytest_cache", ".mypy_cache"}
GIT_TIMEOUT = 300


class GitError(Exception):
	pass


def git(path, *args):
	command = ["git", "-c", "safe.directory=*", "-c", "core.quotePath=false", "-C", str(path), *args]
	try:
		result = subprocess.run(
			command,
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


def app_directory(bench, app):
	"""The app's directory, or None. Raises if the name or the place is not what an app's directory looks like."""
	if not APP_NAME.fullmatch(app):
		raise ValueError(f"{app!r} is not an app name")
	apps = Path(bench).resolve() / "apps"
	path = apps / app
	if path.is_symlink():
		raise ValueError(f"{path} is a link to another place")
	if not path.exists():
		return None
	if not path.is_dir() or path.resolve().parent != apps:
		raise ValueError(f"{path} is not a directory of this bench")
	return path


def is_official(path):
	"""One of its git remotes is a repository of Frappe's own organisation."""
	if not (Path(path) / ".git").exists():
		return False
	return any(OFFICIAL_REMOTE.match(line.split("\t")[-1]) for line in git(path, "remote", "-v").splitlines())


def unsaved_work(path):
	"""Why deleting this directory would lose work that is nowhere else: a list of notes, empty when nothing would be lost."""
	path = Path(path)
	try:
		return _unsaved_work(path)
	except (GitError, OSError) as error:
		return [note("Its git state could not be checked: {0}", error)]


def _unsaved_work(path):
	repository = path / ".git"
	if not repository.exists():
		return [note("It is not a git repository, so its code may exist only here")]
	if not repository.is_dir():
		return [note("It is a linked worktree of another repository")]

	found = []
	worktrees = repository / "worktrees"
	if worktrees.is_dir() and any(worktrees.iterdir()):
		found.append(note("{0} linked worktrees depend on it", len(list(worktrees.iterdir()))))
	if not git(path, "remote").strip():
		found.append(note("It has no git remote, so its commits exist only here"))
	else:
		commits = int(git(path, "rev-list", "--count", "HEAD", "--branches", "--tags", "--not", "--remotes"))
		if commits:
			found.append(note("{0} commits are not on a remote", commits))
	stashes = len(git(path, "stash", "list").splitlines())
	if stashes:
		found.append(note("{0} stashed changes", stashes))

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
	if changed:
		found.append(note("{0} files have changes that are not committed", changed))
	if ignored:
		found.append(note("Files that git ignores exist only here: {0}", _first(ignored)))
	return found


def is_rebuilt(name):
	parts = name.rstrip("/").split("/")
	return bool(REBUILT & set(parts)) or parts[-1].endswith((".pyc", ".egg-info"))


def is_python_cache(name):
	return name.endswith(".pyc") or "__pycache__" in name.rstrip("/").split("/")


def _first(names, count=5):
	shown = ", ".join(names[:count])
	return f"{shown}, …" if len(names) > count else shown


# --- Backup copies ------------------------------------------------------------------------------


def archived_copies(bench, app):
	"""The copies of this one app that ``bench remove-app`` made earlier: ``archived/apps/<app>-<date>``.

	The name alone doesn't decide: the copy's own ``hooks.py`` must name the app.
	"""
	folder = Path(bench).resolve() / "archived" / "apps"
	name = re.compile(re.escape(app) + r"-\d{4}-\d{2}-\d{2}(_\d+)?")
	if not folder.is_dir() or folder.is_symlink():
		return []
	return [
		path
		for path in sorted(folder.iterdir())
		if name.fullmatch(path.name)
		and not path.is_symlink()
		and path.is_dir()
		and _hooks_name(path / app / "hooks.py") == app
	]


def _hooks_name(hooks):
	"""``app_name`` in a hooks file, read without running it."""
	try:
		tree = ast.parse(hooks.read_text(encoding="utf-8"))
	except OSError, SyntaxError, ValueError:
		return None
	for line in tree.body:
		if isinstance(line, ast.Assign) and any(
			isinstance(target, ast.Name) and target.id == "app_name" for target in line.targets
		):
			return line.value.value if isinstance(line.value, ast.Constant) else None
	return None


def partial_backups(bench, site, tables):
	"""``(dedicated, unreadable)``: this site's partial database backups that hold nothing but the app's own tables.

	Frappe writes the tables of a partial backup into its first lines. A full backup, one that only leaves tables out, and one
	with a single foreign table hold other data and are not returned.
	"""
	folder = Path(bench).resolve() / "sites" / site / "private" / "backups"
	dedicated, unreadable = [], []
	if not tables or not folder.is_dir():
		return dedicated, unreadable
	for path in sorted(folder.glob("*-partial-database*.sql.gz")):
		if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
			continue
		contents = backup_tables(path)
		if contents is None:
			unreadable.append(path)
		elif contents and contents <= set(tables):
			dedicated.append(path)
	return dedicated, unreadable


def backup_tables(path):
	"""The tables a partial backup says it contains; an empty set when it doesn't say, None when it can't be read."""
	try:
		with gzip.open(path, "rt", encoding="utf-8", errors="replace") as backup:
			for _line in range(20):
				line = backup.readline()
				if not line.startswith("--"):
					return set()
				if line.startswith("-- Backup contains: "):
					return {name.strip() for name in line.removeprefix("-- Backup contains: ").split(",")}
	except OSError, EOFError:
		return None
	return set()
