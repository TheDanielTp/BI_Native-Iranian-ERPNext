"""The report of a run, in English: the email and the Activity Log entry, which stays on the site after this app is gone."""

from html import escape

from rahparvaz.app_uninstall.policy import english

SUBJECT = "ERPNext Custom Apps Uninstallation Report"
EVENT = "custom_app_uninstall"


def subject_line(state):
	return f"Uninstall All Custom Apps: {state['status']} (started by {state['started_by']})"


def finish_command(site, app):
	"""An app that failed may be half gone, and when it is this one the site no longer has the tool to try again."""
	return f"bench --site {site} uninstall-app {app} --yes --no-backup"


def html(state):
	results = state["apps"]
	parts = [
		_facts(
			("Final status", state["status"]),
			("Site", state["site"]),
			("Started by", state["started_by"]),
			("Started", state["started_at"]),
			("Ended", state.get("finished_at") or "Still running"),
			("Run", state["run_id"]),
		)
	]
	cancelled = state.get("cancelled")
	if cancelled:
		parts.append(
			_section(
				"Cancelled",
				[
					f"By {cancelled['by']} at {cancelled['at']}, during: {english(cancelled.get('stage')) or 'unknown'}. "
					"What was already removed is not restored."
				],
			)
		)
	parts += [
		_section("Apps uninstalled", [row["app"] for row in results if row["status"] == "Uninstalled"]),
		_section(
			"Directories removed",
			[f"apps/{row['app']}" for row in results if row["directory"]["status"] == "Removed"],
		),
		_section("Backup copies removed", [path for row in results for path in row["copies"]["removed"]]),
		_section(
			"Apps skipped",
			[f"{row['app']}: {english(row['reason'])}" for row in state["skipped"]]
			+ [f"{row['app']}: {english(row['error'])}" for row in results if row["status"] == "Not started"],
		),
		_section("Directories kept", _kept(results)),
		_section("Failures and incomplete cleanup", failures(state)),
	]
	todo = [
		f"Finish uninstalling {row['app']}: {finish_command(state['site'], row['app'])}"
		for row in results
		if row["status"] == "Failed"
	]
	if any(row["directory"]["status"] == "Removed" for row in results):
		todo += ["Run bench build", "Restart the bench processes"]
	if todo:
		parts.append(_section("Still to do on the server", todo))
	return "\n".join(parts)


def _kept(results):
	return [
		f"apps/{row['app']}: {english(row['directory']['reason'])}"
		for row in results
		if row["directory"]["status"] == "Kept"
	]


def failures(state):
	found = [f"{row['app']}: {english(row['error'])}" for row in state["apps"] if row["status"] == "Failed"]
	for row in state["apps"]:
		if row["directory"]["status"] == "Failed":
			found.append(f"apps/{row['app']}: {english(row['directory']['reason'])}")
		found += [f"{copy['path']}: {english(copy['reason'])}" for copy in row["copies"]["kept"]]
	if state.get("error"):
		found.append(english(state["error"]))
	return found


def _facts(*rows):
	cells = "".join(
		f"<tr><td><b>{escape(name)}</b></td><td>{escape(str(value))}</td></tr>" for name, value in rows
	)
	return f"<table>{cells}</table>"


def _section(title, lines):
	items = "".join(f"<li>{escape(line)}</li>" for line in lines) or "<li>None</li>"
	return f"<h4>{escape(title)}</h4><ul>{items}</ul>"
