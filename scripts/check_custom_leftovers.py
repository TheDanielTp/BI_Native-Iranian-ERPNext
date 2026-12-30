"""List everything on a bench that a fresh Frappe, ERPNext and HRMS installation would not have.

It changes nothing: git runs without taking locks and the database session is read-only. It needs no custom app, so it
still works when they are gone. Copy this file to the server and run it as the bench user, from the bench's directory:

    env/bin/python /path/to/check_custom_leftovers.py
    env/bin/python /path/to/check_custom_leftovers.py --site erp.example.com

It prints names of apps, files, doctypes and fields, and counts. It never prints passwords, setting values, company names
or amounts. The exit code is 0 when nothing custom is left, 1 when something is, and 2 when a part could not be read.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

OFFICIAL = ("frappe", "erpnext", "hrms")
OFFICIAL_REMOTE = re.compile(r"github\.com[:/]frappe/(frappe|erpnext|hrms)(\.git)?/?$", re.IGNORECASE)
# Named, because the formatter writes a bare list of them in a way only Python 3.14 reads.
GIT_FAILED = (OSError, subprocess.TimeoutExpired)
UNREADABLE = (OSError, ValueError)
SHARED_ASSETS = {"js", "css", "locale"}
ROW_COLUMNS = {
	*("name", "creation", "modified", "modified_by", "owner", "docstatus", "idx"),
	*("parent", "parentfield", "parenttype", "_user_tags", "_comments", "_assign", "_liked_by", "_seen"),
}
SITE_KEYS = {
	*("db_name", "db_password", "db_type", "db_host", "db_port", "db_user", "db_socket", "encryption_key"),
	*("installed_apps", "host_name", "domains", "ssl_certificate", "ssl_certificate_key", "maintenance_mode"),
	*("pause_scheduler", "developer_mode", "user_type_doctype_limit", "nginx_port"),
}
# Records a person makes in the browser. A fresh site has none, except the names after the condition.
MADE_BY_HAND = (
	("DocType", "custom = 1", ()),
	("Client Script", "1 = 1", ()),
	("Server Script", "1 = 1", ()),
	("Custom Field", "is_system_generated = 0", ()),
	("Property Setter", "is_system_generated = 0", ()),
	("Report", "is_standard = 'No'", ()),
	("Print Format", "standard = 'No'", ("IRS 1099 Form",)),
	("Page", "standard = 'No'", ()),
	("Web Form", "is_standard = 0", ()),
	("Custom HTML Block", "1 = 1", ()),
	("Workflow", "1 = 1", ()),
	("Webhook", "1 = 1", ()),
)
COMPANY_DATA = (
	*(
		"Company",
		"Account",
		"GL Entry",
		"Journal Entry",
		"Sales Invoice",
		"Purchase Invoice",
		"Payment Entry",
	),
	*("Customer", "Supplier", "Item", "Employee", "File"),
)


class Findings:
	def __init__(self):
		self.custom, self.data, self.unknown = [], [], []

	def show(self):
		for title, lines, nothing in (
			("CUSTOM THINGS STILL HERE", self.custom, "Nothing found."),
			("COMPANY DATA AND OLD COPIES", self.data, "Nothing found."),
			("COULD NOT BE CHECKED", self.unknown, None),
		):
			if lines or nothing:
				print(f"\n{title}")
				print("\n".join(f"  - {line}" for line in lines) or f"  {nothing}")


def first(names, count=6):
	names = [str(name) for name in names]
	more = f" and {len(names) - count} more" if len(names) > count else ""
	return ", ".join(names[:count]) + more


def git(path, *args):
	"""The output of a git command, or None when it fails. ``--no-optional-locks`` keeps it from writing the index."""
	command = ["git", "--no-optional-locks", "-c", "core.fileMode=false", "-C", str(path), *args]
	try:
		done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=300)
	except GIT_FAILED:
		return None
	return done.stdout if done.returncode == 0 else None


def entries(path):
	return (
		sorted(item.name for item in path.iterdir() if not item.name.startswith(".")) if path.is_dir() else []
	)


# --- The bench's directory -------------------------------------------------------------------------


def check_bench(bench, found):
	apps = [name for name in entries(bench / "apps") if (bench / "apps" / name).is_dir()]
	custom = [app for app in apps if app not in OFFICIAL]
	if custom:
		found.custom.append(f"App folders: {first(custom)}")
	for app in OFFICIAL:
		if app in apps:
			check_official_app(bench / "apps" / app, app, found)

	for name in ("apps.txt", "excluded_apps.txt"):
		listed = read_lines(bench / "sites" / name)
		if name == "excluded_apps.txt":
			skipped = [app for app in listed if app in OFFICIAL]
			if skipped:
				found.custom.append(f"sites/{name} keeps {first(skipped)} from being updated")
		listed = [app for app in listed if app not in OFFICIAL]
		if listed:
			found.custom.append(f"sites/{name} names {first(listed)}")

	assets = [name for name in entries(bench / "sites" / "assets") if "." not in name]
	assets = [name for name in assets if name not in OFFICIAL and name not in SHARED_ASSETS]
	if assets:
		found.custom.append(f"sites/assets has {first(assets)}")

	packages = local_packages(bench)
	if packages:
		found.custom.append(f"Python packages installed from a local folder: {first(packages)}")
	archived = entries(bench / "archived" / "apps")
	if archived:
		found.custom.append(f"archived/apps has {len(archived)}: {first(archived)}")
	archived = entries(bench / "archived" / "sites")
	if archived:
		found.data.append(f"archived/sites has {len(archived)} old site(s), each with its files and backups")
	logs = [name for name in entries(bench / "logs") if "custom_app" in name or "uninstall" in name]
	if logs:
		found.custom.append(f"Logs of the uninstall tool: {first(logs)}")
	if entries(bench / "logs"):
		found.data.append(f"logs has {len(entries(bench / 'logs'))} file(s); old ones can name custom apps")


def check_official_app(path, app, found):
	remotes = {line.split()[1] for line in (git(path, "remote", "-v") or "").splitlines() if line.split()[1:]}
	if not remotes:
		found.unknown.append(f"{app}: no git source, so its files can't be compared with the official ones")
		return
	# An address can hold a user name and a token.
	foreign = [re.sub(r"//[^/@]*@", "//", url) for url in sorted(remotes) if not OFFICIAL_REMOTE.search(url)]
	if foreign:
		found.custom.append(f"{app} is linked to a source that isn't the official one: {first(foreign)}")

	status = git(path, "status", "--porcelain", "--untracked-files=normal")
	if status is None:
		found.unknown.append(f"{app}: git can't read the folder; run this as the user who owns the bench")
		return
	changed = [line[3:] for line in status.splitlines() if not line.startswith("??")]
	added = [line[3:] for line in status.splitlines() if line.startswith("??")]
	if changed:
		found.custom.append(f"{app}: {len(changed)} official file(s) were edited: {first(changed)}")
	if added:
		found.custom.append(f"{app}: {len(added)} file(s) or folder(s) were added: {first(added)}")
	if (git(path, "stash", "list") or "").strip():
		found.custom.append(f"{app}: set-aside edits in git stash")

	branch = (git(path, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
	known = (git(path, "branch", "-r", "--contains", "HEAD") or "").strip() or (
		git(path, "tag", "--points-at", "HEAD") or ""
	).strip()
	if not known:
		found.unknown.append(
			f"{app}: its current commit is in no downloaded official branch or version (branch {branch}); "
			"it may hold own commits"
		)


def read_lines(path):
	try:
		return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
	except OSError:
		return []


def local_packages(bench):
	names = []
	for record in (bench / "env").glob("lib/python*/site-packages/*.dist-info/direct_url.json"):
		try:
			url = json.loads(record.read_text(encoding="utf-8")).get("url", "")
		except UNREADABLE:
			continue
		# Frappe installs parts of itself this way, from folders inside its own.
		inside = re.match(rf"file://{re.escape(str(bench))}/apps/({'|'.join(OFFICIAL)})(/|$)", url)
		if url.startswith("file://") and not inside:
			names.append(record.parent.name.split("-")[0])
	return sorted(set(names))


# --- The sites -------------------------------------------------------------------------------------


def site_names(bench):
	return [
		name for name in entries(bench / "sites") if (bench / "sites" / name / "site_config.json").is_file()
	]


def framework_tables(bench):
	"""``{table: columns}`` of the tables Frappe creates by itself on every site, whether a field uses them or not."""
	text = (bench / "apps/frappe/frappe/database/mariadb/framework_mariadb.sql").read_text(encoding="utf-8")
	return {
		table: {name.lower() for name in re.findall(r"^\s+`([^`]+)`", body, re.MULTILINE)}
		for table, body in re.findall(r"CREATE TABLE `([^`]+)` \((.*?)\n\)", text, re.DOTALL)
	}


def is_known_setting(bench, key):
	"""Whether the official apps' own code mentions this key of ``site_config.json``."""
	if key in SITE_KEYS:
		return True
	return any(git(bench / "apps" / app, "grep", "-qwF", "-e", key) is not None for app in OFFICIAL)


def check_site(bench, site, found):
	folder = bench / "sites" / site
	settings = json.loads((folder / "site_config.json").read_text(encoding="utf-8"))
	keys = [key for key in settings if not is_known_setting(bench, key)]
	if keys:
		found.custom.append(
			f"{site}: settings in site_config.json a new site doesn't have: {first(sorted(keys))}"
		)
	for label, path in (
		("backup", "private/backups"),
		("private upload", "private/files"),
		("upload", "public/files"),
	):
		count = len(entries(folder / path))
		if count:
			found.data.append(f"{site}: {count} {label} file(s) in {path}")

	import frappe

	frappe.init(site, sites_path=str(bench / "sites"))
	try:
		frappe.connect()
		frappe.db.sql("set session transaction read only")
		frappe.db.commit()
		check_database(site, frappe.db.sql, framework_tables(bench), found)
	finally:
		if getattr(frappe.local, "db", None):
			frappe.db.rollback()
		frappe.destroy()


def check_database(site, sql, framework, found):
	def column(query):
		return [row[0] for row in sql(query)]

	def note(text, names):
		if names:
			found.custom.append(f"{site}: {text}: {len(names)} ({first(names)})")

	tables = set(column("select table_name from information_schema.tables where table_schema = database()"))
	installed = column(
		"select defvalue from `tabDefaultValue` where defkey = 'installed_apps' and parent = '__global'"
	)
	note(
		"custom apps installed",
		[app for app in json.loads(installed[0] if installed else "[]") if app not in OFFICIAL],
	)

	modules = dict(sql("select name, ifnull(app_name, '') from `tabModule Def`"))
	own = [module for module, app in modules.items() if app not in OFFICIAL]
	note("modules of custom apps or made by hand", own)
	for doctype in (
		"DocType",
		"Report",
		"Page",
		"Print Format",
		"Workspace",
		"Custom Field",
		"Property Setter",
	):
		rows = sql(f"select name, module from `tab{doctype}` where ifnull(module, '') != ''")
		note(
			f"{doctype} of a custom or missing module",
			[name for name, module in rows if modules.get(module) not in OFFICIAL],
		)
	for doctype, condition, shipped in MADE_BY_HAND:
		if f"tab{doctype}" in tables:
			names = column(f"select name from `tab{doctype}` where {condition}")
			note(f"{doctype} made by hand", [name for name in names if name not in shipped])
	jobs = column("select method from `tabScheduled Job Type`")
	note("scheduled jobs of custom apps", [job for job in jobs if job and job.split(".")[0] not in OFFICIAL])

	doctypes = set(column("select name from `tabDocType`"))
	orphans = [
		name for name in tables - set(framework) if name.startswith("tab") and name[3:] not in doctypes
	]
	note("tables without a doctype (custom, or left by an upgrade)", sorted(orphans))
	fields = {}
	for table, key in (("DocField", "parent"), ("Custom Field", "dt")):
		for doctype, field in sql(f"select {key}, fieldname from `tab{table}`"):
			fields.setdefault(doctype, set()).add((field or "").lower())
	left = [
		f"{table[3:]}.{name}"
		for table, name in sql(
			"select table_name, column_name from information_schema.columns where table_schema = database()"
			# Frappe makes computed columns from code; a custom field never is one.
			" and ifnull(generation_expression, '') = ''"
		)
		if table.startswith("tab")
		and table[3:] in doctypes
		and name.lower() not in ROW_COLUMNS
		and name.lower() not in fields.get(table[3:], ())
		and name.lower() not in framework.get(table, ())
	]
	note("columns no field uses (custom, or left by an upgrade)", sorted(left))

	counts = [
		# Every site has two built-in file folders.
		(
			name,
			sql(f"select count(*) from `tab{name}`" + (" where is_folder = 0" if name == "File" else ""))[0][
				0
			],
		)
		for name in COMPANY_DATA
		if f"tab{name}" in tables
	]
	people = sql("select count(*) from `tabUser` where name not in ('Administrator', 'Guest')")[0][0]
	counts = [f"{name} {count}" for name, count in (*counts, ("User", people)) if count]
	if counts:
		found.data.append(f"{site}: records: {', '.join(counts)}")


def main():
	parser = argparse.ArgumentParser(description="List what a fresh ERPNext and HRMS bench would not have.")
	parser.add_argument("--bench", default=".", help="the bench's directory (default: the current one)")
	parser.add_argument("--site", action="append", help="only this site; can be given more than once")
	args = parser.parse_args()
	bench = Path(args.bench).resolve()
	if not (bench / "apps").is_dir() or not (bench / "sites").is_dir():
		sys.exit(f"{bench} is not a bench: it has no apps and sites folders.")

	found = Findings()
	print(f"Bench: {bench}")
	if Path("/.dockerenv").exists():
		print("This bench runs in a Docker container.")
	check_bench(bench, found)
	sites = args.site or site_names(bench)
	print(f"Sites: {', '.join(sites) or 'none'}")
	os.chdir(bench / "sites")
	for site in sites:
		try:
			check_site(bench, site, found)
		except Exception as error:
			# The message of a database error can hold the user name and the address.
			found.unknown.append(f"{site}: {type(error).__name__} while reading it")
	found.show()
	sys.exit(2 if found.unknown else 1 if found.custom else 0)


if __name__ == "__main__":
	main()
