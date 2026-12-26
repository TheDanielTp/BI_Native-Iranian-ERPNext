"""The vouchers of a cheque's life: a Payment Entry for the first step, one Journal Entry for every later one that moves it to
another account.

Every row names the cheque, so the ordinary Tafsili engine derives the cheque's account (and its person) where the account has
the layer; a company that leaves the cheque out of its layers is unaffected. Nothing here creates a Tafsili account.
"""

from typing import NamedTuple

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from rahparvaz.cheque import (
	ENDORSED,
	HOLDING_ROLES,
	IN_COLLECTION,
	LONG_TERM,
	LONG_TERM_HOLDING_ROLES,
	RECEIVED,
	STEPS,
	WRITTEN_OFF_CHEQUES,
)


def role_account(company, role, required=True):
	account = frappe.db.get_value(
		"Cheque Settings Account", {"parent": "Cheque Settings", "company": company, "role": role}, "account"
	)
	if not account and required:
		frappe.throw(_("Set the {0} account of {1} in Cheque Settings.").format(_(role), company))
	return account


def account_for(company, status, term=None):
	"""The account that holds a cheque of the company in this status and term, from Cheque Settings."""
	roles = (LONG_TERM_HOLDING_ROLES if term == LONG_TERM else {}).get(status) or HOLDING_ROLES.get(status)
	if not roles:
		frappe.throw(_("A cheque that is {0} is not held in any account.").format(_(status)))
	for role in roles:
		account = role_account(company, role, required=role == roles[-1])
		if account:
			return account


def holding_account(cheque):
	"""The account the cheque is in now: the one its last step put it in, whatever Cheque Settings says since."""
	return cheque.get("held_in") or account_for(cheque.company, cheque.status, cheque.get("term"))


def party_account(party_type, party, company):
	from erpnext.accounts.party import get_party_account

	account = get_party_account(party_type, party, company)
	if not account:
		frappe.throw(_("{0} {1} has no account in {2}.").format(_(party_type), party, company))
	return account


def bank_ledger_account(bank_account):
	if not bank_account:
		frappe.throw(_("Choose the company bank account of this cheque."))
	account = frappe.db.get_value("Bank Account", bank_account, "account")
	if not account:
		frappe.throw(_("Bank Account {0} has no ledger account.").format(bank_account))
	return account


def require_company_currency(company, accounts):
	"""Cheques are posted at a rate of 1: every account must be kept in the company's currency."""
	currency = frappe.get_cached_value("Company", company, "default_currency")
	for account in accounts:
		account_currency = frappe.get_cached_value("Account", account, "account_currency")
		if account_currency and account_currency != currency:
			frappe.throw(
				_("Cheques are kept in {0} only: account {1} is in {2}.").format(
					currency, account, account_currency
				)
			)


def settled_invoices(cheque):
	"""[(doctype, name, amount)] the cheque's Payment Entry still allocates to submitted invoices."""
	if cheque.opening_voucher_type != "Payment Entry" or not cheque.opening_voucher:
		return []
	rows = frappe.get_all(
		"Payment Entry Reference",
		filters={"parent": cheque.opening_voucher, "parenttype": "Payment Entry"},
		fields=["reference_doctype", "reference_name", "allocated_amount"],
		order_by="idx",
	)
	return _submitted((row.reference_doctype, row.reference_name, row.allocated_amount) for row in rows)


def invoices_paid_by_endorsing(cheque):
	"""[(doctype, name, amount)] of the supplier's invoices that the endorsement was reconciled with since."""
	voucher = frappe.get_all(
		"Cheque History",
		filters={"parent": cheque.name, "parenttype": "Cheque", "to_status": ENDORSED, "undone": 0},
		fields=["voucher_no"],
		order_by="idx desc",
		limit=1,
	)
	if not voucher:
		return []
	rows = frappe.get_all(
		"Journal Entry Account",
		filters={
			"parent": voucher[0].voucher_no,
			"parenttype": "Journal Entry",
			"party_type": "Supplier",
			"party": cheque.endorsed_to,
			"reference_type": "Purchase Invoice",
		},
		fields=["reference_type", "reference_name", "debit"],
		order_by="idx",
	)
	return _submitted((row.reference_type, row.reference_name, row.debit) for row in rows)


def _submitted(references):
	return [
		(doctype, name, flt(amount))
		for doctype, name, amount in references
		if doctype in ("Sales Invoice", "Purchase Invoice")
		and flt(amount) > 0
		and frappe.db.get_value(doctype, name, "docstatus") == 1
	]


class Row(NamedTuple):
	"""One side of a step's voucher, before it is known whether it is debited or credited."""

	account: str
	amount: float
	party_type: str | None = None
	party: str | None = None
	bank_account: str | None = None
	reference_type: str | None = None
	reference_name: str | None = None


def party_rows(cheque, party_type, party, invoices):
	"""The party's rows when a cheque they settled something with comes back: the part that settled invoices reopens them (the
	rows reference them), the rest is on account."""
	account = party_account(party_type, party, cheque.company)
	left = flt(cheque.amount)
	rows = []
	for doctype, name, settled in invoices:
		amount = min(settled, left)
		if amount <= 0:
			break
		rows.append(Row(account, amount, party_type, party, None, doctype, name))
		left = round(left - amount, 6)
	if left > 0:
		rows.append(Row(account, left, party_type, party))
	return rows


# --- The first step: a Payment Entry ---------------------------------------------------------------------------------


def open_voucher(cheque):
	"""Receive or issue the cheque as a Payment Entry (settling its invoices); returns the voucher."""
	received = cheque.cheque_type == RECEIVED
	notes = holding_account(cheque)
	account = party_account(cheque.party_type, cheque.party, cheque.company)
	require_company_currency(cheque.company, (notes, account))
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


def leaving_rows(cheque):
	"""Where the cheque is before the step."""
	if cheque.status == ENDORSED:
		return party_rows(cheque, "Supplier", cheque.endorsed_to, invoices_paid_by_endorsing(cheque))
	bank = cheque.own_bank_account if cheque.status == IN_COLLECTION else None
	return [Row(holding_account(cheque), flt(cheque.amount), bank_account=bank)]


def arriving_rows(cheque, step, after):
	"""Where the step takes it: another account that holds cheques, or out of them. ``after`` is the cheque's state once the
	step is done."""
	amount = flt(cheque.amount)
	if after.held_in:
		bank = after.own_bank_account if after.status == IN_COLLECTION else None
		return [Row(after.held_in, amount, bank_account=bank)]
	if step in ("collect", "clear"):
		return [Row(bank_ledger_account(after.own_bank_account), amount, bank_account=after.own_bank_account)]
	if step == "endorse":
		account = party_account("Supplier", after.endorsed_to, cheque.company)
		return [Row(account, amount, "Supplier", after.endorsed_to)]
	if step in ("give_back", "return_issued"):
		return party_rows(cheque, cheque.party_type, cheque.party, settled_invoices(cheque))
	if step == "write_off":
		return [Row(role_account(cheque.company, WRITTEN_OFF_CHEQUES), amount)]
	frappe.throw(_("Unknown step {0}.").format(step))


def step_voucher(cheque, step, after, posting_date=None, note=None):
	"""The Journal Entry of a step, or None when the cheque stays in the account it is in."""
	if after.held_in and cheque.status != ENDORSED and after.held_in == holding_account(cheque):
		return None
	leaving, arriving = leaving_rows(cheque), arriving_rows(cheque, step, after)
	# A received cheque is an asset, an issued one a liability: it leaves on the other side.
	debits, credits = (arriving, leaving) if cheque.cheque_type == RECEIVED else (leaving, arriving)
	require_company_currency(cheque.company, {row.account for row in (*debits, *credits)})
	journal = frappe.new_doc("Journal Entry")
	journal.update(
		{
			"voucher_type": "Journal Entry",
			"company": cheque.company,
			"posting_date": posting_date or nowdate(),
			"cheque_no": cheque.cheque_number,
			"cheque_date": cheque.due_date,
			"user_remark": note or _("Cheque {0}: {1}").format(cheque.cheque_number, _(STEPS[step].label)),
		}
	)
	for side, rows in (("debit", debits), ("credit", credits)):
		for row in rows:
			journal.append(
				"accounts",
				{
					"account": row.account,
					f"{side}_in_account_currency": row.amount,
					"party_type": row.party_type,
					"party": row.party,
					"bank_account": row.bank_account,
					"cheque": cheque.name,
					"reference_type": row.reference_type,
					"reference_name": row.reference_name,
				},
			)
	journal.insert()
	journal.submit()
	return journal
