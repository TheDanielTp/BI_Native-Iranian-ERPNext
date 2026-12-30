"""The uninstall password: a second check, besides being Administrator, before a run starts and before it is cancelled.

Only its hash is kept, in Frappe's own ``__Auth`` table, where it can't be read back. An administrator changes it on
"Custom App Uninstall Settings", which asks for the current one. Who has lost it sets a new one on the server:
``bench --site <site> set-app-uninstall-password``.
"""

import secrets
from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils.password import Auth, passlibctx, update_password

SETTINGS = "Custom App Uninstall Settings"
FIELD = "execution_password"
MIN_LENGTH, MAX_LENGTH = 12, 512
ATTEMPTS, LOCKED_SECONDS = 5, 300

# The hash of the first, temporary password. A site gets it once, when it has none. It is the same on every site and several
# people know it, so it can only be used to set another one: no run starts with it.
TEMPORARY_HASH = "$pbkdf2-sha256$600000$i1FKaU3JeS8lZOzd.59zjg$lMW3adwcvGKSc4H3Bpr1PeobAt2f17FHPgwSuyo4/ak"


class WrongPassword(frappe.ValidationError):
	"""Not an AuthenticationError: Frappe answers that one by logging the user out."""


def audit(action, **details):
	"""The attempts, in ``logs/custom_app_uninstall.log``. Never the password, right or wrong."""
	logger = frappe.logger("custom_app_uninstall")
	logger.setLevel("INFO")
	where = {"site": frappe.local.site, "address": getattr(frappe.local, "request_ip", None)}
	logger.info({"action": action, "user": frappe.session.user, **where, **details})


def stored_hash():
	rows = (
		frappe.qb.from_(Auth)
		.select(Auth.password)
		.where(
			(Auth.doctype == SETTINGS)
			& (Auth.name == SETTINGS)
			& (Auth.fieldname == FIELD)
			& (Auth.encrypted == 0)
		)
		.limit(1)
	).run()
	return rows[0][0] if rows else None


def is_temporary():
	stored = stored_hash()
	return bool(stored) and secrets.compare_digest(stored, TEMPORARY_HASH)


def seed():
	"""Install and migrate: a site without a password gets the temporary one. A password that was set stays."""
	if stored_hash():
		return
	(
		frappe.qb.into(Auth)
		.columns(Auth.doctype, Auth.name, Auth.fieldname, Auth.password, Auth.encrypted)
		.insert(SETTINGS, SETTINGS, FIELD, TEMPORARY_HASH, 0)
	).run()


def check(password, purpose, expected=None):
	"""Refuse unless ``password`` is right. ``expected`` is the hash to compare with; otherwise the site's own.

	passlib compares in constant time.
	"""
	with counted_attempt(purpose):
		if not matches(password, expected or stored_hash()):
			raise WrongPassword(_("The uninstall password is not correct."))


@contextmanager
def counted_attempt(purpose, kind="uninstall password"):
	"""Around one try of a password. After five wrong ones nobody can try again, also with the right one, until five minutes
	after the first."""
	# Counted before the password is looked at, so that many requests at once get no extra tries. Clearing Frappe's cache, which
	# many users can cause, leaves keys that begin with "rl:".
	key = frappe.cache.make_key(f"rl:custom_app_uninstall:{kind}")
	with frappe.cache.pipeline() as redis:
		redis.set(key, 0, nx=True, ex=LOCKED_SECONDS)
		redis.incr(key)
		_is_new, attempt = redis.execute()
	if attempt > ATTEMPTS:
		audit(f"{kind} refused: too many attempts", purpose=purpose)
		frappe.throw(_("Too many wrong passwords. Try again in a few minutes."), WrongPassword)
	try:
		yield
	except WrongPassword as error:
		audit(f"wrong {kind}", purpose=purpose)
		frappe.throw(str(error), WrongPassword)
	frappe.cache.delete(key)


def matches(password, expected):
	if not expected or not isinstance(password, str) or not 0 < len(password) <= MAX_LENGTH:
		passlibctx.dummy_verify()
		return False
	return passlibctx.verify(password, expected)


def change(password):
	"""Set a new password; whoever calls this has checked the right to."""
	if not isinstance(password, str) or not MIN_LENGTH <= len(password) <= MAX_LENGTH:
		frappe.throw(_("The new password needs at least {0} characters.").format(MIN_LENGTH))
	if matches(password, stored_hash()) or matches(password, TEMPORARY_HASH):
		frappe.throw(_("Choose a password that was not used before."))
	update_password(SETTINGS, password, doctype=SETTINGS, fieldname=FIELD)
	audit("password changed")
