"""Pages of a Legal Books Run for its prints: the lines of each page and the totals carried from one page to the next.

The journal carries its debit and credit totals across every page of the run. The ledger carries each Kol account's totals and
balance across the account's own pages; an account's first page starts from its opening balance.
"""

from itertools import groupby

import frappe
from frappe.utils import flt


def _kol_label(account):
	number, name = frappe.get_cached_value("Account", account, ["account_number", "account_name"])
	return f"{number} - {name}" if number else name


def legal_book_pages(doc, book="journal"):
	"""[{page, account, label, brought: (debit, credit), carried: (debit, credit), lines}] for the print of ``book``."""
	if book == "ledger":
		return _ledger_pages(doc)
	pages = []
	debit = credit = 0.0
	for page, lines in groupby(doc.journal_lines, key=lambda row: row.page):
		lines = list(lines)
		brought = (debit, credit)
		for row in lines:
			debit += flt(row.debit)
			credit += flt(row.credit)
		pages.append(
			{
				"page": page,
				"brought": brought,
				"carried": (round(debit, 6), round(credit, 6)),
				"first": not pages,
				"lines": [dict(row.as_dict(), label=_kol_label(row.account)) for row in lines],
			}
		)
	return pages


def _ledger_pages(doc):
	pages = []
	for account, rows in groupby(doc.ledger_lines, key=lambda row: row.account):
		label = _kol_label(account)
		debit = credit = 0.0
		balance = None
		for page, lines in groupby(rows, key=lambda row: row.page):
			lines = list(lines)
			brought = (debit, credit, balance)
			for row in lines:
				debit += flt(row.debit)
				credit += flt(row.credit)
				balance = flt(row.balance)
			pages.append(
				{
					"page": page,
					"account": account,
					"label": label,
					"brought": brought,
					"carried": (round(debit, 6), round(credit, 6), balance),
					"first": brought[2] is None,
					"lines": [row.as_dict() for row in lines],
				}
			)
	return pages
