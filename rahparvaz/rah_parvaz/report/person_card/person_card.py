"""Person Card: identity, roles, balances per account, open invoices and cheques of one person (see party_identity/person_card.py)."""

import frappe

from rahparvaz.party_identity import person_card as card


def execute(filters=None):
	return card.report(frappe._dict(filters or {}))
