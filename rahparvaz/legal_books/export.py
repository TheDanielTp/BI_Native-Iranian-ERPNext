"""The audit workbook of a Legal Books Run: the journal and the trial balance of its period, per Kol account.

Auditors (social security's among them) ask for the journal and a trial balance of the period they examine. The workbook is
built from the run's own lines, so it matches the printed books exactly.
"""

from collections import defaultdict
from io import BytesIO

import frappe
from frappe import _
from frappe.utils import flt


def _label(account):
	number, name = frappe.get_cached_value("Account", account, ["account_number", "account_name"])
	return number or "", name


def audit_workbook(doc):
	"""The .xlsx bytes: a Journal sheet and a Trial Balance sheet."""
	from openpyxl import Workbook

	book = Workbook()
	journal = book.active
	journal.title = _("Journal")[:31]
	journal.append(
		[
			_("Summary Entry Number"),
			_("Date"),
			_("From Document"),
			_("To Document"),
			_("Code"),
			_("Kol Account"),
			_("Debit"),
			_("Credit"),
		]
	)
	for row in doc.journal_lines:
		code, name = _label(row.account)
		journal.append(
			[
				row.entry_no,
				str(row.posting_date),
				row.register_from,
				row.register_to,
				code,
				name,
				flt(row.debit),
				flt(row.credit),
			]
		)
	balance = book.create_sheet(_("Trial Balance")[:31])
	balance.append(
		[
			_("Code"),
			_("Kol Account"),
			_("Opening Balance"),
			_("Period Debit"),
			_("Period Credit"),
			_("Closing Balance"),
		]
	)
	totals = defaultdict(lambda: [0.0, 0.0, 0.0, None])
	for row in doc.ledger_lines:
		item = totals[row.account]
		if row.row_type == "Opening":
			item[0] = flt(row.balance)
		item[1] += flt(row.debit)
		item[2] += flt(row.credit)
		item[3] = flt(row.balance)
	for account, (opening, debit, credit, closing) in totals.items():
		code, name = _label(account)
		balance.append([code, name, opening, debit, credit, closing])
	out = BytesIO()
	book.save(out)
	return out.getvalue()


@frappe.whitelist()
def download_audit_workbook(name):
	doc = frappe.get_doc("Legal Books Run", name)
	doc.check_permission("read")
	frappe.response["filename"] = f"{doc.name}.xlsx"
	frappe.response["filecontent"] = audit_workbook(doc)
	frappe.response["type"] = "binary"
