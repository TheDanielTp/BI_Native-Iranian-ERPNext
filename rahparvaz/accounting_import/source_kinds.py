"""What kind of document each importer's source vouchers are.

One place for the mappings, so the importers and the patch that classifies
already-imported vouchers cannot disagree. Source kinds not listed are ordinary
vouchers. Kept free of the importers' own dependencies.
"""

from rahparvaz.accounting.document_kinds import KIND_VOUCHER_TYPES

# Veresk: the voucher "Kind" codes.
VERESK_SOURCE_KINDS = {"1": "opening", "2": "closing", "3": "account_closing"}
# Fund workbook: its voucher 0 moves every balance to the closing document.
FUND_SOURCE_KINDS = {"Closing": "closing"}


def voucher_type_for(mapping, source_kind):
	"""Journal Entry type for a source voucher kind (ordinary vouchers stay Journal Entry)."""
	return KIND_VOUCHER_TYPES[mapping.get(source_kind, "regular")]
