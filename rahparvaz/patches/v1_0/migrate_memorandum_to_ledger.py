"""Moved the old memorandum (انتظامی) model (Memorandum Account, Memorandum Voucher and its lines) into flagged Accounts, a
Journal Entry section and the memorandum ledger. It ran on every site that had the old model; the move itself
(rahparvaz/memorandum/migration.py) was removed on 2026-11-01 once the old tables were gone everywhere. The patch stays
listed so the Patch Log of existing sites keeps its record and a fresh site records it as applied."""


def execute():
	pass
