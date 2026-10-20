"""Party Identity Check: missing, invalid and duplicated identity numbers of the parties (see party_identity/report.py)."""

import frappe

from rahparvaz.party_identity import report


def execute(filters=None):
	return report.report(frappe._dict(filters or {}))
