"""The vouchers of a cheque's life: a Payment Entry for the first step, one Journal Entry for every later one.

Every row names the cheque, so the ordinary Tafsili engine derives the cheque's account (and its person) where the account has
the layer; a company that leaves the cheque out of its layers is unaffected. Nothing here creates a Tafsili account.
"""

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from rahparvaz.cheque import (
	IN_COLLECTION,
	IN_HAND,
	ISSUED_STATUS,
	NOTES_IN_COLLECTION,
	NOTES_PAYABLE,
	NOTES_RECEIVABLE,
	RECEIVED,
	RETURNED,
	RETURNED_CHEQUES,
)


def role_account(company, role, required=True):
	account = frappe.db.get_value(
		"Cheque Settings Account", {"parent": "Cheque Settings", "company": company, "role": role}, "account"
	)
	if not account and required:
		frappe.throw(_("Set the {0} account of {1} in Cheque Settings.").format(_(role), company))
	return account


def holding_account(cheque):
	"""The account that holds the cheque in its present status."""
	company = cheque.company
	if cheque.status == IN_HAND:
		return role_account(company, NOTES_RECEIVABLE)
	if cheque.status == IN_COLLECTION:
		return role_account(company, NOTES_IN_COLLECTION)
	if cheque.status == RETURNED:
		return role_account(company, RETURNED_CHEQUES, required=False) or role_account(
			company, NOTES_RECEIVABLE
		)
	if cheque.status == ISSUED_STATUS:
		return role_account(company, NOTES_PAYABLE)
	frappe.throw(_("A cheque that is {0} is not held in any account.").format(_(cheque.status)))


def party_account(party_type, party, company):
	from erpnext.accounts.party import get_party_account

	account = get_party_account(party_type, party, company)
	if not account:
		frappe.throw(_("{0} {1} has no account in {2}.").format(_(party_type), party, company))
	return account


def bank_ledger_account(cheque):
	if not cheque.own_bank_account:
		frappe.throw(_("Choose the company bank account of this cheque."))
	account = frappe.db.get_value("Bank Account", cheque.own_bank_account, "account")
	if not account:
		frappe.throw(_("Bank Account {0} has no ledger account.").format(cheque.own_bank_account))
	return account


# --- The first step: a Payment Entry ---------------------------------------------------------------------------------


def open_voucher(cheque):
	"""Receive or issue the cheque as a Payment Entry (settling its invoices); returns the voucher."""
	received = cheque.cheque_type == RECEIVED
	notes = role_account(cheque.company, NOTES_RECEIVABLE if received else NOTES_PAYABLE)
	account = party_account(cheque.party_type, cheque.party, cheque.company)
	payment = frappe.new_doc("Payment Entry")
	payment.update(
		{
			"payment_type": "Receive" if received else "Pay",
			"company": cheque.company,
			"posting_date": cheque.transaction_date or nowdate(),
			"party_type": cheque.party_type,
			"party": cheque.party,
			"paid_from": account if received else notes,
			"paid_to": notes if received else account,
			"paid_amount": flt(cheque.amount),
			"received_amount": flt(cheque.amount),
			"source_exchange_rate": 1,
			"target_exchange_rate": 1,
			"reference_no": cheque.cheque_number,
			"reference_date": cheque.due_date,
			"cheque": cheque.name,
			"remarks": _("Cheque {0}").format(cheque.cheque_number),
		}
	)
	for row in cheque.invoices:
		payment.append(
			"references",
			{
				"reference_doctype": row.reference_doctype,
				"reference_name": row.reference_name,
				"allocated_amount": flt(row.allocated_amount),
			},
		)
	payment.insert()
	payment.submit()
	return payment


# --- Later steps: a Journal Entry -------------------------------------------------------------------------------------


def step_rows(cheque, step, party=None):
	"""[(account, debit, credit, party_type, party, bank_account)] of a step."""
	amount = flt(cheque.amount)
	held = (
		holding_account(cheque)
		if step not in ("clear", "return_issued")
		else role_account(cheque.company, NOTES_PAYABLE)
	)
	if step == "deposit":
		return [
			(
				role_account(cheque.company, NOTES_IN_COLLECTION),
				amount,
				0,
				None,
				None,
				cheque.own_bank_account,
			),
			(held, 0, amount, None, None, None),
		]
	if step == "collect":
		return [
			(bank_ledger_account(cheque), amount, 0, None, None, cheque.own_bank_account),
			(
				role_account(cheque.company, NOTES_IN_COLLECTION),
				0,
				amount,
				None,
				None,
				cheque.own_bank_account,
			),
		]
	if step == "bounce":
		return [
			(
				role_account(cheque.company, RETURNED_CHEQUES, required=False)
				or role_account(cheque.company, NOTES_RECEIVABLE),
				amount,
				0,
				None,
				None,
				None,
			),
			(
				role_account(cheque.company, NOTES_IN_COLLECTION),
				0,
				amount,
				None,
				None,
				cheque.own_bank_account,
			),
		]
	if step == "endorse":
		if not party:
			frappe.throw(_("Choose the supplier the cheque is endorsed to."))
		return [
			(party_account("Supplier", party, cheque.company), amount, 0, "Supplier", party, None),
			(held, 0, amount, None, None, None),
		]
	if step == "give_back":
		return [
			(
				party_account(cheque.party_type, cheque.party, cheque.company),
				amount,
				0,
				cheque.party_type,
				cheque.party,
				None,
			),
			(held, 0, amount, None, None, None),
		]
	if step == "clear":
		return [
			(held, amount, 0, None, None, None),
			(bank_ledger_account(cheque), 0, amount, None, None, cheque.own_bank_account),
		]
	if step == "return_issued":
		return [
			(held, amount, 0, None, None, None),
			(
				party_account(cheque.party_type, cheque.party, cheque.company),
				0,
				amount,
				cheque.party_type,
				cheque.party,
				None,
			),
		]
	frappe.throw(_("Unknown step {0}.").format(step))


def step_voucher(cheque, step, posting_date=None, party=None, note=None):
	journal = frappe.new_doc("Journal Entry")
	journal.update(
		{
			"voucher_type": "Journal Entry",
			"company": cheque.company,
			"posting_date": posting_date or nowdate(),
			"cheque_no": cheque.cheque_number,
			"cheque_date": cheque.due_date,
			"user_remark": note
			or _("Cheque {0}: {1}").format(cheque.cheque_number, _(step.replace("_", " ").title())),
		}
	)
	for account, debit, credit, party_type, row_party, bank_account in step_rows(cheque, step, party):
		journal.append(
			"accounts",
			{
				"account": account,
				"debit_in_account_currency": debit,
				"credit_in_account_currency": credit,
				"party_type": party_type,
				"party": row_party,
				"bank_account": bank_account,
				"cheque": cheque.name,
			},
		)
	journal.insert()
	journal.submit()
	return journal
