"""Cheques (phase I-core, completed by HK-T2a): the instrument, its statuses, and the vouchers each step posts. See
docs/cheque_design.md."""

from typing import NamedTuple

RECEIVED, ISSUED = "Received", "Issued"

IN_HAND, IN_COLLECTION, COLLECTED, RETURNED = "In Hand", "In Collection", "Collected", "Returned"
ENDORSED, GIVEN_BACK, ISSUED_STATUS, CLEARED, CANCELLED = (
	"Endorsed",
	"Given Back",
	"Issued",
	"Cleared",
	"Cancelled",
)
IN_LEGAL_ACTION, WRITTEN_OFF = "In Legal Action", "Written Off"

# When the cheque is cashed: long-term is more than twelve months after the reporting date (see terms.py).
SHORT_TERM, LONG_TERM = "Short-Term", "Long-Term"
# A guarantee cheque is kept as security: it is not meant to be cashed.
NORMAL, GUARANTEE = "Normal", "Guarantee"

NOTES_RECEIVABLE, NOTES_IN_COLLECTION, RETURNED_CHEQUES, NOTES_PAYABLE = (
	"Notes Receivable",
	"Notes In Collection",
	"Returned Cheques",
	"Notes Payable",
)
CHEQUES_IN_LEGAL_ACTION, WRITTEN_OFF_CHEQUES = "Cheques in Legal Action", "Written-Off Cheques"
LONG_TERM_NOTES_RECEIVABLE, LONG_TERM_NOTES_IN_COLLECTION, LONG_TERM_NOTES_PAYABLE = (
	"Long-Term Notes Receivable",
	"Long-Term Notes In Collection",
	"Long-Term Notes Payable",
)
# The root types a role's account may have. A cheque is written off to an expense, or to the allowance for receivables (an
# asset account with a credit balance): the company decides.
ROLE_ACCOUNT_TYPES = {
	NOTES_RECEIVABLE: ("Asset",),
	NOTES_IN_COLLECTION: ("Asset",),
	RETURNED_CHEQUES: ("Asset",),
	NOTES_PAYABLE: ("Liability",),
	CHEQUES_IN_LEGAL_ACTION: ("Asset",),
	WRITTEN_OFF_CHEQUES: ("Expense", "Asset"),
	LONG_TERM_NOTES_RECEIVABLE: ("Asset",),
	LONG_TERM_NOTES_IN_COLLECTION: ("Asset",),
	LONG_TERM_NOTES_PAYABLE: ("Liability",),
}
# The roles a company needs only when it uses their step, or holds long-term cheques.
OPTIONAL_ROLES = (
	CHEQUES_IN_LEGAL_ACTION,
	WRITTEN_OFF_CHEQUES,
	LONG_TERM_NOTES_RECEIVABLE,
	LONG_TERM_NOTES_IN_COLLECTION,
	LONG_TERM_NOTES_PAYABLE,
)

# The roles that can hold a cheque in a status: the first one the company has set. A company that keeps no account of its own
# for returned cheques or for legal action leaves the cheque where it was.
HOLDING_ROLES = {
	IN_HAND: (NOTES_RECEIVABLE,),
	IN_COLLECTION: (NOTES_IN_COLLECTION,),
	RETURNED: (RETURNED_CHEQUES, NOTES_RECEIVABLE),
	IN_LEGAL_ACTION: (CHEQUES_IN_LEGAL_ACTION, RETURNED_CHEQUES, NOTES_RECEIVABLE),
	ISSUED_STATUS: (NOTES_PAYABLE,),
}
LONG_TERM_HOLDING_ROLES = {
	IN_HAND: (LONG_TERM_NOTES_RECEIVABLE,),
	IN_COLLECTION: (LONG_TERM_NOTES_IN_COLLECTION, NOTES_IN_COLLECTION),
	ISSUED_STATUS: (LONG_TERM_NOTES_PAYABLE,),
}


class Step(NamedTuple):
	"""One step of a cheque's life. ``cheque_type`` None: either type. ``goes_to`` None: the status stays."""

	label: str
	cheque_type: str | None
	starts: tuple
	goes_to: str | None
	posts: bool = True


STEPS = {
	"deposit": Step("Hand to Bank", RECEIVED, (IN_HAND, RETURNED), IN_COLLECTION),
	"withdraw": Step("Take Back from Bank", RECEIVED, (IN_COLLECTION,), IN_HAND),
	"collect": Step("Collected", RECEIVED, (IN_COLLECTION, IN_LEGAL_ACTION), COLLECTED),
	"bounce": Step("Bounced", RECEIVED, (IN_COLLECTION,), RETURNED),
	"endorse": Step("Endorse", RECEIVED, (IN_HAND, RETURNED), ENDORSED),
	"return_endorsed": Step("Bounced and Returned by Supplier", RECEIVED, (ENDORSED,), RETURNED),
	"give_back": Step("Give Back to Drawer", RECEIVED, (IN_HAND, RETURNED, IN_LEGAL_ACTION), GIVEN_BACK),
	"legal_action": Step("Take Legal Action", RECEIVED, (RETURNED,), IN_LEGAL_ACTION),
	"write_off": Step("Write Off as Lost", RECEIVED, (RETURNED, IN_LEGAL_ACTION), WRITTEN_OFF),
	"clear": Step("Cleared by Bank", ISSUED, (ISSUED_STATUS,), CLEARED),
	"return_issued": Step("Returned Unpaid", ISSUED, (ISSUED_STATUS,), RETURNED),
	"change_term": Step("Change Term", None, (IN_HAND, IN_COLLECTION, ISSUED_STATUS), None),
	"change_dates": Step(
		"Change Dates",
		None,
		(IN_HAND, IN_COLLECTION, RETURNED, IN_LEGAL_ACTION, ISSUED_STATUS),
		None,
		posts=False,
	),
	"change_nature": Step("Change Nature", None, (IN_HAND, ISSUED_STATUS), None, posts=False),
}
# Our own steps towards cashing a received cheque: a guarantee cheque is made normal first.
CASHING_STEPS = ("deposit", "endorse")

FIRST_STATUS = {RECEIVED: IN_HAND, ISSUED: ISSUED_STATUS}
# The statuses in which the cheque is still in one of the company's cheque accounts.
OPEN_STATUSES = {RECEIVED: (IN_HAND, IN_COLLECTION, RETURNED, IN_LEGAL_ACTION), ISSUED: (ISSUED_STATUS,)}
# (A returned cheque is open when received, closed when issued: check the type too, with ``is_open``.)
ALL_OPEN_STATUSES = tuple(dict.fromkeys(status for statuses in OPEN_STATUSES.values() for status in statuses))
# The statuses in which a cheque past its date is overdue: a received one still to be cashed (in hand, or returned by the
# bank), an issued one not yet cleared. A cheque in collection is with the bank, one in legal action is with the court; an
# issued one that came back is closed.
OVERDUE_STATUSES = {RECEIVED: (IN_HAND, RETURNED), ISSUED: (ISSUED_STATUS,)}
# The statuses a cheque can already be in when the books open.
OPENING_STATUSES = OPEN_STATUSES


def is_open(cheque_type, status):
	return status in OPEN_STATUSES.get(cheque_type, ())


def expected_date(cheque):
	"""The day the cheque's money is expected: the date the parties agreed on, otherwise its due date."""
	return cheque.get("agreement_date") or cheque.get("due_date")
