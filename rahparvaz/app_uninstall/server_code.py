"""The one-time code that only somebody with access to the server can get: ``bench new-reset-code``.

A browser can't prove that Administrator is the one who types. In Frappe a System Manager can read the session ids of other
users in the System Console, and can add a script to every page that sees what is typed there. So the page alone never starts a
run. This makes the button no more powerful than what its user could do on the server anyway.

Only the code's hash is kept, in a file that no page of Frappe can read.
"""

import hashlib
import hmac
import json
import os
import secrets
import time

from rahparvaz.app_uninstall.folder import private, runs_path

LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # without those that look alike
LENGTH, PER_GROUP = 16, 4  # 80 bits, so nobody can try them all and wrong ones need no counting
VALID_SECONDS = 15 * 60


def new(bench):
	"""Make a code. It replaces the one before."""
	text = "".join(secrets.choice(LETTERS) for _ in range(LENGTH))
	path = _path(bench)
	path.parent.mkdir(mode=0o700, exist_ok=True)
	temporary = path.with_suffix(".tmp")
	with open(temporary, "w", encoding="utf-8", opener=private) as file:
		json.dump({"hash": _hash(text), "until": time.time() + VALID_SECONDS}, file)
	os.replace(temporary, path)
	return "-".join(text[start : start + PER_GROUP] for start in range(0, LENGTH, PER_GROUP))


def is_right(bench, typed):
	try:
		kept = json.loads(_path(bench).read_text(encoding="utf-8"))
	except OSError, ValueError:
		return False
	return time.time() < kept["until"] and hmac.compare_digest(kept["hash"], _hash(typed))


def use(bench, typed):
	"""True for the one request that uses the code up."""
	if not is_right(bench, typed):
		return False
	try:
		_path(bench).unlink()
	except FileNotFoundError:
		return False
	return True


def _path(bench):
	return runs_path(bench) / "code.json"


def _hash(typed):
	letters = "".join(letter for letter in str(typed).upper() if letter in LETTERS)
	return hashlib.sha256(letters.encode()).hexdigest()
