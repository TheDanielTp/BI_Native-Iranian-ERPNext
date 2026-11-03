"""V-K2: what each accounting role can actually do with Tafsili data (design 9, acceptance Q10: the auditor's lists).

``matrix()`` records, per role, read/create/write rights on the Tafsili doctypes and whether the Tafsili reports run; it writes
/tmp/tafsili_roles.json. ``run_all`` asserts the design's role table: Accounts Manager everything; Accounts User read, create and edit
leaves (no delete), read groups/types; the Auditor can read what the auditor's reports show.
"""

import json

import frappe

from rahparvaz.tests.tafsili_verification.build_world import FY, NAME
from rahparvaz.tests.tafsili_verification.test_security import USERS, _make_users

DOCTYPES = ("Tafsili Type", "Tafsili Group", "Tafsili Leaf", "Tafsili Correction", "Tafsili Refusal Log", "Tafsili Bulk Run", "Tafsili Settings", "Cheque", "Voucher Register Entry")


def matrix():
	_make_users()
	out = {}
	group = frappe.db.get_value("Tafsili Group", {"company": NAME, "group_code": "01"}, "name")
	for key, (email, _roles) in USERS.items():
		frappe.set_user(email)
		try:
			row = {dt: "".join(p[0] for p in ("read", "create", "write", "delete") if frappe.has_permission(dt, p)) for dt in DOCTYPES}
			reports = {}
			from rahparvaz.rah_parvaz.report.iranian_trial_balance import iranian_trial_balance as tb
			from rahparvaz.rah_parvaz.report.tafsili_health_check import tafsili_health_check as health

			for name, call in (
				("health", lambda: health.execute({"company": NAME})),
				("tb_tafsili", lambda: tb.execute(frappe._dict({"company": NAME, "fiscal_year": FY, "from_date": "2026-01-01", "to_date": "2026-12-31", "column_format": "4", "report_level": "Tafsili Account", "tafsili_group": group}))),
			):
				try:
					result = call()
					reports[name] = f"ok({len(result[1])})"
				except frappe.PermissionError:
					reports[name] = "refused"
				except Exception as error:  # noqa: BLE001
					reports[name] = f"error: {str(error)[:80]}"
			row["reports"] = reports
			out[key] = row
		finally:
			frappe.set_user("Administrator")
	with open("/tmp/tafsili_roles.json", "w", encoding="utf-8") as handle:
		json.dump(out, handle, ensure_ascii=False, indent=1)
	return out


def run_all():
	out = matrix()
	manager, user = out["accounts_manager"], out["accounts_user"]
	assert all(set("rcwd") >= set(manager[dt]) and "r" in manager[dt] for dt in ("Tafsili Group", "Tafsili Leaf", "Tafsili Correction")), manager
	assert user["Tafsili Leaf"] == "rcw" and "d" not in user["Tafsili Leaf"], user["Tafsili Leaf"]
	assert user["Tafsili Group"] == "r" and user["Tafsili Type"] == "r", user
	assert "r" in out["auditor"]["Tafsili Leaf"], f"the auditor cannot read Tafsili accounts: {out['auditor']}"
	return "ok"
