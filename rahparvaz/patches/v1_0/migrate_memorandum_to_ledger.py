"""Move the old memorandum (انتظامی) accounts and vouchers into the Account tree and the memorandum ledger."""

from rahparvaz.memorandum import migration
from rahparvaz.setup import accounting_schema, custom_fields, property_setters


def execute():
	# Custom fields are normally created after the patches; the move needs them first.
	custom_fields.ensure()
	property_setters.ensure()
	# Rial amounts can exceed the default column range.
	accounting_schema.ensure()
	migration.migrate()
