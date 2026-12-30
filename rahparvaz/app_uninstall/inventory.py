"""What is installed where, and what an app's removal deletes from a site. Everything here only reads."""

import json
import os
import subprocess
import sys
from pathlib import Path

import frappe

from rahparvaz.app_uninstall import disk
from rahparvaz.app_uninstall.policy import CORE_APPS, build_plan, note

OWN_APP = "rahparvaz"
PROTECTED_KEY = "custom_app_uninstall_protected_apps"


def bench_apps(bench):
	"""Every directory of ``apps`` that holds a Frappe app."""
	apps = Path(bench) / "apps"
	return sorted(path.name for path in apps.iterdir() if (path / path.name / "hooks.py").is_file())


def protected_apps(bench, apps):
	"""``{app: why}`` for the apps that no run may touch. An app whose origin can't be read counts as protected."""
	configured = frappe.conf.get(PROTECTED_KEY) or []
	configured = {configured} if isinstance(configured, str) else set(configured)
	found = {}
	for app in apps:
		if app in CORE_APPS:
			found[app] = note("Core app")
		elif app in configured:
			found[app] = note("Protected in the site configuration")
		else:
			try:
				if disk.is_official(Path(bench) / "apps" / app):
					found[app] = note("Official Frappe app")
			except disk.GitError as error:
				found[app] = note("Its origin could not be checked: {0}", error)
	return found


def requirements(apps):
	from frappe.installer import parse_required_app_name

	return {
		app: [parse_required_app_name(name) for name in frappe.get_hooks("required_apps", app_name=app)]
		for app in apps
	}


def site_plan(bench, sites):
	"""The plan for the current site. ``sites`` is what ``read_sites`` returned."""
	installed = frappe.get_installed_apps()
	on_bench = bench_apps(bench)
	protected = protected_apps(bench, sorted({*installed, *on_bench}))
	elsewhere = {
		app: sorted(site for site, apps in sites.items() if apps and app in apps)
		for app in on_bench
		if app not in installed and app not in protected
	}
	return build_plan(installed, requirements(installed), protected, OWN_APP, elsewhere)


# --- Every site of the bench --------------------------------------------------------------------


def read_sites(sites_path):
	"""``{site: its installed apps}``, from each site's own database; None for a site that can't be read.

	It connects to one site after the other, so it runs in a process of its own and never inside a request.
	"""
	found = {}
	for site in sorted(os.listdir(sites_path)):
		if not (Path(sites_path) / site / "site_config.json").is_file():
			continue
		try:
			frappe.init(site, sites_path=str(sites_path), force=True)
			frappe.connect()
			found[site] = json.loads(frappe.db.get_global("installed_apps") or "null")
		except Exception as error:
			print(f"{site}: {type(error).__name__}", file=sys.stderr)
			found[site] = None
		finally:
			frappe.destroy()
	return found


def read_sites_apart(sites_path):
	"""``read_sites`` for a web request."""
	result = subprocess.run(
		[sys.executable, "-P", "-m", "rahparvaz.app_uninstall.inventory", str(sites_path)],
		cwd=sites_path,
		capture_output=True,
		text=True,
		timeout=120,
	)
	if result.returncode:
		raise RuntimeError("The sites of this bench could not be read")
	return json.loads(result.stdout.strip().splitlines()[-1])


def users_of(app, sites, but):
	"""``(sites that have the app, sites that could not be read)``, leaving out the site ``but``."""
	others = {site: apps for site, apps in sites.items() if site != but}
	return (
		sorted(site for site, apps in others.items() if apps is not None and app in apps),
		sorted(site for site, apps in others.items() if apps is None),
	)


# --- What the current site loses ----------------------------------------------------------------


def app_modules(app):
	from frappe.installer import get_app_owned_modules

	return get_app_owned_modules(app)


def app_tables(app):
	"""The app's doctypes that have a table on this site."""
	modules = app_modules(app)
	if not modules:
		return []
	doctypes = frappe.get_all("DocType", filters={"module": ("in", modules), "issingle": 0}, pluck="name")
	tables = set(frappe.db.get_tables(cached=False))
	return sorted(doctype for doctype in doctypes if f"tab{doctype}" in tables)


def losses(app):
	"""What uninstalling the app deletes from this site: its records by doctype, and its fields, reports and the like."""
	counts = {doctype: frappe.db.count(doctype) for doctype in app_tables(app)}
	modules = app_modules(app)
	others = {}
	for doctype in ("Report", "Print Format", "Workspace", "Page", "Custom Field", "Property Setter"):
		count = frappe.db.count(doctype, {"module": ("in", modules)}) if modules else 0
		if count:
			others[doctype] = count
	return {
		"records": sorted(
			({"doctype": doctype, "count": count} for doctype, count in counts.items() if count),
			key=lambda row: -row["count"],
		),
		"total": sum(counts.values()),
		"others": [{"doctype": doctype, "count": count} for doctype, count in others.items()],
	}


if __name__ == "__main__":
	print(json.dumps(read_sites(sys.argv[1])))
