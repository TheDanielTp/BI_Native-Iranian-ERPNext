"""The memorandum (انتظامی) section of the Journal Entry: validation and lifecycle hooks.

The section is a child table of lines on flagged accounts that must balance on its own,
as Iranian practice requires. A document may carry financial lines, memorandum lines or
both (a guarantee is often recorded next to the payment that caused it).
"""

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import flt

from rahparvaz.memorandum import posting
from rahparvaz.memorandum.accounts import is_memorandum_account
from rahparvaz.register.core import number_voucher
from rahparvaz.register.status import refuse_closed_year


class JournalEntryMemorandumExtension:
	"""Lets a Journal Entry consist of the memorandum section alone."""

	def validate_empty_accounts_table(self):
		if not self.get("accounts") and not self.get("memorandum_accounts"):
			frappe.throw(_("Accounts table cannot be blank."))

	def get_title(self):
		if self.get("accounts"):
			return super().get_title()
		return self.pay_to_recd_from or self.memorandum_accounts[0].account

	def validate_stock_accounts(self):
		# With no account rows ERPNext checks every stock account of the company, and refuses the document when one of
		# them holds its stock value (a new company's do). A memorandum-only document touches none of them.
		if self.get("accounts"):
			super().validate_stock_accounts()


def validate(doc, method=None):
	for row in doc.get("accounts") or []:
		if is_memorandum_account(row.account):
			frappe.throw(
				_(
					"Row {0}: {1} is a memorandum account. Enter it in the Memorandum Accounts section."
				).format(row.idx, row.account)
			)
	validate_section(doc)


def validate_section(doc):
	rows = doc.get("memorandum_accounts") or []
	if not rows:
		return
	info = {
		account.name: account
		for account in frappe.get_all(
			"Account",
			filters={"name": ["in", list({row.account for row in rows if row.account})]},
			fields=["name", "company", "is_group", "disabled", "is_memorandum"],
		)
	}
	debit = credit = Decimal(0)
	for row in rows:
		account = info.get(row.account)
		if not account or not account.is_memorandum:
			frappe.throw(_("Row {0}: {1} is not a memorandum account.").format(row.idx, row.account))
		if account.company != doc.company:
			frappe.throw(_("Row {0}: {1} belongs to another company.").format(row.idx, row.account))
		if account.is_group or account.disabled:
			frappe.throw(_("Row {0}: select an enabled ledger account, not a group.").format(row.idx))
		row.debit = flt(row.debit, row.precision("debit"))
		row.credit = flt(row.credit, row.precision("credit"))
		if row.debit < 0 or row.credit < 0 or (row.debit > 0) == (row.credit > 0):
			frappe.throw(_("Row {0}: enter a positive debit or credit, not both.").format(row.idx))
		debit += Decimal(str(row.debit))
		credit += Decimal(str(row.credit))
	if debit != credit:
		frappe.throw(
			_("The memorandum accounts must balance on their own: debit {0}, credit {1}.").format(
				debit, credit
			)
		)


def _check_period(doc):
	"""The frozen-date, closed-period and period-closing rules ERPNext applies to GL postings, and the register's closed years."""
	from erpnext.accounts.general_ledger import (
		check_freezing_date,
		validate_accounting_period,
		validate_against_pcv,
	)
	from erpnext.accounts.utils import get_fiscal_year

	get_fiscal_year(doc.posting_date, company=doc.company)
	validate_accounting_period(
		[frappe._dict(posting_date=doc.posting_date, company=doc.company, voucher_type=doc.doctype)]
	)
	check_freezing_date(doc.posting_date, doc.company)
	validate_against_pcv(doc.get("is_opening") == "Yes", doc.posting_date, doc.company)
	refuse_closed_year(doc.company, doc.posting_date)


def on_submit(doc, method=None):
	if not doc.get("memorandum_accounts"):
		return
	_check_period(doc)
	# The register's locked range (register/lock.py): memorandum rows never reach the GL hook, so they are checked here.
	from rahparvaz.register.lock import check as check_locked_range

	check_locked_range(doc.company, doc.posting_date, doc.doctype, doc.name)
	posting.post(doc)
	# The register numbers a voucher at its first GL row; a memorandum-only document has none.
	number_voucher(doc.company, doc.doctype, doc.name, doc.posting_date)


def on_cancel(doc, method=None):
	if frappe.db.exists(
		posting.LEDGER, {"voucher_type": doc.doctype, "voucher_no": doc.name, "is_cancelled": 0}
	):
		_check_period(doc)
		posting.cancel(doc.name)


def on_trash(doc, method=None):
	posting.delete(doc.name)
