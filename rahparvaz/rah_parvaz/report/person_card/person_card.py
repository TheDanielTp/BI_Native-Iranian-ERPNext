"""Person Card: identity, roles, balances per account, open invoices and cheques of one person (see person_card/card.py)."""

import frappe

from rahparvaz.person_card import card


def execute(filters=None):
	return card.report(frappe._dict(filters or {}))
