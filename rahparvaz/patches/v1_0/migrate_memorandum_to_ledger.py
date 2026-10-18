"""Move the old memorandum (انتظامی) accounts and vouchers into the Account tree and the memorandum ledger."""

from rahparvaz.accounting_import.rial_capacity import ensure_accounting_capacity
from rahparvaz.memorandum import migration
from rahparvaz.memorandum.setup import after_migrate as ensure_schema


def execute():
	# Custom fields are normally created after the patches; the move needs them first.
	ensure_schema()
	# Rial amounts can exceed the default column range.
	ensure_accounting_capacity()
	migration.migrate()
