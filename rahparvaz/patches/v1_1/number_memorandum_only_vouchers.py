"""Number the memorandum-only Journal Entries posted before the register numbered them (approved by the owner, 2026-11-01).

The register gave a voucher its number at its first GL row, so a Journal Entry with only memorandum lines got none; since
step 6 of the cleanup it is numbered on submit. This runs the register's backfill once, which now counts memorandum ledger
rows as postings: each unnumbered voucher gets the next numbers of its fiscal year, in date order, with the status of a year
that has a closing document (Permanent) or not (Temporary), and a cancelled one keeps its number marked cancelled (باطل).

Idempotent: a voucher that has a register entry is left alone. Nothing is numbered while the register is off.
"""

import frappe

from rahparvaz.register import backfill


def execute():
	if not frappe.db.get_single_value("Voucher Register Settings", "enabled"):
		return
	backfill.backfill()
