"""Move Tafsili Allocations and flat layer rules to layer columns and layer tables."""

from rahparvaz.tafsili import migration
from rahparvaz.tafsili.schema import after_migrate as ensure_schema


def execute():
	# Custom fields are normally created after the patches; the move needs them first.
	ensure_schema()
	migration.migrate()
