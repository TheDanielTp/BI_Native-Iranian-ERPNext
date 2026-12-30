"""The report of a run, in plain English text: the file in the run's directory, and the email."""

from rahparvaz.app_uninstall.folder import finish_command
from rahparvaz.app_uninstall.policy import ACTIVE, CANCELLED, FAILED, RUNNING, SUCCESS, english

SUBJECT = "ERPNext Bench Reset Report"
MEANING = {
	SUCCESS: "Every site, backup and custom app is gone. The bench is like a new installation.",
	CANCELLED: "Stopped before the end. What is already deleted is not restored.",
	FAILED: "Nothing was deleted.",
	RUNNING: "The run is still going on. This text is replaced when it ends.",
}


def text(state):
	parts = [
		_facts(
			("Result", state["status"]),
			("Server", state["host"]),
			("Bench", state["bench"]),
			(
				"Started by",
				f"{state['started_by']} on {state['site']}, from {state.get('address') or 'unknown'}",
			),
			("Started", state["started_at"]),
			("Ended", state.get("finished_at") or "Still running"),
			("Run", state["run_id"]),
		),
		MEANING.get(state["status"]) or "Not everything was deleted. See the parts below.",
	]
	if cancelled := state.get("cancelled"):
		parts.append(f"Stopped by {cancelled['by']} at {cancelled['at']}.")
	parts += [
		_section("Deleted", map(english, state["deleted"])),
		_section("Failures", map(english, state["failures"])),
		_section("Still on the bench", map(english, state["remaining"])),
		_section("Not touched", map(english, state.get("untouched", []))),
		_section("What to do next, on the server", next_steps(state)),
	]
	return "\n\n".join(part for part in parts if part) + "\n"


def next_steps(state):
	"""Commands for the person at the server. The bench has no site any more, so nothing here can be done in the browser."""
	finish = f"If the page's site no longer answers: {finish_command(state)}"
	if state["status"] in ACTIVE:
		return [
			"If this text stays the same for more than ten minutes, the process has died. Start again from the page.",
			finish,
		]
	if not state["deleted"]:
		return []
	if not state.get("is_empty"):
		return ["Solve the failures above, then start again from the page.", finish]
	steps = [] if state["status"] == SUCCESS else [f"Solve the failures above, then: {finish_command(state)}"]
	if state.get("restart") != "Done":
		steps.append("Restart the web server's process and the workers: they still run the deleted code.")
	if state.get("has_nginx"):
		steps.append("sudo service nginx reload")
	return [
		*steps,
		"To update to the newest version: bench update --reset",
		"To create a new, empty site: bench new-site SITE --install-app erpnext --install-app hrms",
		"Delete this directory when nobody needs the report any more.",
	]


def _facts(*rows):
	width = max(len(name) for name, _value in rows) + 2
	return "\n".join(f"{name + ':':<{width}}{value}" for name, value in rows)


def _section(title, lines):
	lines = [f"  - {line}" for line in lines]
	return "\n".join([title, *lines]) if lines else ""
