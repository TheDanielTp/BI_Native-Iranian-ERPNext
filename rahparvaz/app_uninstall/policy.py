"""Which apps a run takes, in which order, and what its result is called. Nothing here reads the disk or the database."""

from dataclasses import dataclass, field

CORE_APPS = frozenset({"frappe", "erpnext", "hrms"})
CONFIRMATION = "UNINSTALL ALL"

RUNNING = ("Starting", "Running")
SUCCESS, PARTIAL, FAILED, CANCELLED = "Success", "Partial", "Failed", "Cancelled"


def note(text, *args):
	"""A sentence the screen translates and the log and the email keep in English."""
	return {"text": text, "args": [str(arg) for arg in args]}


def english(message):
	return message["text"].format(*message["args"]) if message else ""


@dataclass
class Plan:
	order: list = field(default_factory=list)
	skipped: list = field(default_factory=list)


def build_plan(installed, requires, protected, own_app, elsewhere=None):
	"""
	:param installed: the apps of this site, in the order they were installed.
	:param requires: ``{app: apps it needs}``.
	:param protected: ``{app: why}`` for the apps that are never touched.
	:param own_app: the app this feature belongs to; it goes as late as its dependencies allow.
	:param elsewhere: ``{app: sites}`` for the bench's custom apps that this site doesn't have.
	"""
	plan = Plan()
	kept = {app: protected[app] for app in installed if app in protected}
	# What a kept app needs is kept too, however deep.
	waiting = list(kept)
	while waiting:
		keeper = waiting.pop()
		for needed in requires.get(keeper, ()):
			if needed in installed and needed not in kept:
				kept[needed] = note("{0} needs it, and {0} is not uninstalled", keeper)
				waiting.append(needed)

	remaining = [app for app in reversed(installed) if app not in kept]
	while remaining:
		free = [app for app in remaining if not any(app in requires.get(other, ()) for other in remaining)]
		if not free:
			for app in remaining:
				kept[app] = note("It is part of a circle of apps that need each other")
			break
		app = next((app for app in free if app != own_app), free[0])
		plan.order.append(app)
		remaining.remove(app)

	plan.skipped = [{"app": app, "reason": kept[app]} for app in installed if app in kept]
	for app, sites in sorted((elsewhere or {}).items()):
		reason = (
			note("Not installed on this site; installed on {0}", ", ".join(sites))
			if sites
			else note("Not installed on this site")
		)
		plan.skipped.append({"app": app, "reason": protected.get(app) or reason})
	return plan


def needed_by(app, requires):
	"""Every app that ``app`` needs, directly or through another one."""
	found, waiting = set(), [app]
	while waiting:
		for needed in requires.get(waiting.pop(), ()):
			if needed not in found:
				found.add(needed)
				waiting.append(needed)
	return found


def is_clean(result):
	"""Uninstalled, and nothing that should have been deleted is left."""
	return (
		result["status"] == "Uninstalled"
		and (result["directory"]["status"] == "Removed" or result["directory"].get("in_use"))
		and not result["copies"]["kept"]
	)


def final_status(state):
	if state.get("cancelled"):
		return CANCELLED
	results = state["apps"]
	if results and not state.get("error") and all(is_clean(result) for result in results):
		return SUCCESS
	return PARTIAL if any(result["status"] == "Uninstalled" for result in results) else FAILED
