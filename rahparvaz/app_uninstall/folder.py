"""A run's own directory, ``<bench>-reset-runs/<run id>`` beside the bench, and the lock that allows one run at a time.

It is outside the bench, because the bench must hold nothing of the run when it ends. Only the runner writes ``state.json``,
``log.jsonl`` and ``report.txt``; the browser's side only adds the cancel request. No file of a run ever holds a password. The
hash of the uninstall password is in ``authorization`` until the run ends, because the site's own copy goes away.
"""

import fcntl
import json
import os
import re
import secrets
import shlex
import shutil
import time
from datetime import datetime
from pathlib import Path

from rahparvaz.app_uninstall.policy import STARTING

PROGRAM = "program"
RUN_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{16}")


def now():
	return datetime.now().astimezone().isoformat(sep=" ", timespec="seconds")


def runs_path(bench):
	bench = Path(bench).resolve()
	return bench.parent / f"{bench.name}-reset-runs"


def finish_command(state):
	"""For a run that ended before the bench was empty. Written for a shell, to be copied from the report."""
	folder = runs_path(state["bench"]) / state["run_id"]
	return shlex.join(
		[
			"env",
			f"PYTHONPATH={folder / PROGRAM}",
			f"{state['bench']}/env/bin/python",
			"-m",
			"rahparvaz.app_uninstall.finish",
			str(folder),
		]
	)


class RunFolder:
	def __init__(self, path):
		self.path = Path(path)

	@classmethod
	def create(cls, bench, request, password_hash):
		run_id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(8)}"
		folder = cls(runs_path(bench) / run_id)
		folder.path.parent.mkdir(mode=0o700, exist_ok=True)
		folder.path.mkdir(mode=0o700)
		request = {**request, "run_id": run_id, "bench": str(bench)}
		folder._write("request.json", request)
		folder._write_text("authorization", password_hash)
		folder.save_state(
			{
				"run_id": run_id,
				"site": request["site"],
				"host": request["host"],
				"status": STARTING,
				"started_by": request["user"],
				"started_at": now(),
				"deleted": [],
				"failures": [],
				"remaining": [],
			}
		)
		folder._copy_program()
		return folder

	def _copy_program(self):
		"""The run deletes the app it belongs to. With this copy ``finish`` works at any time; see ``finish_command``."""
		package = Path(__file__).parent
		shutil.copytree(
			package,
			self.path / PROGRAM / "rahparvaz" / package.name,
			ignore=lambda _folder, names: [
				name for name in names if not name.endswith(".py") or name.startswith(("test_", "fake_"))
			],
		)
		(self.path / PROGRAM / "rahparvaz" / "__init__.py").touch()  # or Python prefers the installed app

	@classmethod
	def find(cls, bench, run_id):
		"""The run with this id, or None. The id comes from the browser, so its form is checked before it becomes a path."""
		if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
			return None
		folder = cls(runs_path(bench) / run_id)
		return folder if (folder.path / "state.json").is_file() else None

	@classmethod
	def latest(cls, bench, site):
		"""The site's newest run, or None."""
		path = runs_path(bench)
		names = (
			sorted((name for name in os.listdir(path) if RUN_ID.fullmatch(name)), reverse=True)
			if path.is_dir()
			else []
		)
		for name in names:
			folder = cls.find(bench, name)
			if folder and folder.state()["site"] == site:
				return folder
		return None

	def request(self):
		return self._read("request.json")

	def state(self):
		return self._read("state.json")

	def save_state(self, state):
		self._write("state.json", state)

	def discard(self):
		"""Forget a run that never started."""
		shutil.rmtree(self.path)

	def go_on(self, fingerprint):
		"""Make a run that didn't reach its end ready for another start. What it already deleted stays in its report."""
		self._write("request.json", {**self.request(), "fingerprint": fingerprint})
		(self.path / "cancel.json").unlink(missing_ok=True)
		state = {**self.state(), "status": STARTING, "failures": [], "remaining": []}
		for name in ("cancelled", "finished_at", "email", "restart"):
			state.pop(name, None)
		self.save_state(state)
		self.log("started again")

	def remove_program(self):
		shutil.rmtree(self.path / PROGRAM, ignore_errors=True)

	# --- The password's hash, for cancelling ---

	def password_hash(self):
		try:
			return (self.path / "authorization").read_text(encoding="utf-8")
		except FileNotFoundError:
			return None

	def drop_authorization(self):
		(self.path / "authorization").unlink(missing_ok=True)

	# --- The report ---

	def write_report(self, text):
		self._write_text("report.txt", text)

	# --- The log ---

	def log(self, event, **details):
		"""One line per event, on the disk before the next operation begins."""
		line = json.dumps({"at": now(), "event": event, **details}, ensure_ascii=False, default=str)
		with open(self.path / "log.jsonl", "a", encoding="utf-8", opener=private) as log:
			log.write(line + "\n")
			log.flush()
			os.fsync(log.fileno())

	# --- The cancel request ---

	def request_cancel(self, user):
		"""Leave the request for the runner. False if there is one already: the first one counts."""
		try:
			descriptor = os.open(self.path / "cancel.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
		except FileExistsError:
			return False
		with os.fdopen(descriptor, "w", encoding="utf-8") as file:
			json.dump({"by": user, "at": now()}, file, ensure_ascii=False)
		return True

	def cancel_request(self):
		"""The request, or None. The file alone means "stop", even in the moment before its text is written."""
		path = self.path / "cancel.json"
		for _attempt in range(20):
			if not path.exists():
				return None
			try:
				return json.loads(path.read_text(encoding="utf-8"))
			except ValueError:
				time.sleep(0.05)
		return {"by": "unknown", "at": now()}

	# --- Files ---

	def _read(self, name):
		return json.loads((self.path / name).read_text(encoding="utf-8"))

	def _write(self, name, value):
		self._write_text(name, json.dumps(value, ensure_ascii=False, indent=1))

	def _write_text(self, name, text):
		"""Replace the file in one step, so that a reader never sees half of it."""
		temporary = self.path / f".{name}.tmp"
		with open(temporary, "w", encoding="utf-8", opener=private) as file:
			file.write(text)
		os.replace(temporary, self.path / name)


def private(path, flags):
	"""For ``open``: a new file that only the bench user can read."""
	return os.open(path, flags, 0o600)


# --- One run at a time --------------------------------------------------------------------------


class RunLock:
	"""A lock on ``config/custom_app_uninstall.lock``. The runner inherits it and holds it until it ends, however it ends."""

	def __init__(self, bench):
		self.path = Path(bench) / "config" / "custom_app_uninstall.lock"
		self.descriptor = None

	def take(self):
		descriptor = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
		try:
			fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
		except BlockingIOError:
			os.close(descriptor)
			return False
		self.descriptor = descriptor
		return True

	def let_go(self):
		"""Close this process's copy; a process that inherited the lock keeps it."""
		if self.descriptor is not None:
			os.close(self.descriptor)
			self.descriptor = None

	def remove(self):
		"""At the end of a run that emptied the bench: no other run can start here, because this app is gone too."""
		self.path.unlink(missing_ok=True)

	def is_held(self):
		if self.take():
			self.let_go()
			return False
		return True
