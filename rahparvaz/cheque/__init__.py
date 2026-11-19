"""Cheques (phase I-core): the instrument, its statuses, and the vouchers each step posts. See docs/cheque_design.md."""

RECEIVED, ISSUED = "Received", "Issued"

IN_HAND, IN_COLLECTION, COLLECTED, RETURNED = "In Hand", "In Collection", "Collected", "Returned"
ENDORSED, GIVEN_BACK, ISSUED_STATUS, CLEARED, CANCELLED = (
	"Endorsed",
	"Given Back",
	"Issued",
	"Cleared",
	"Cancelled",
)

NOTES_RECEIVABLE, NOTES_IN_COLLECTION, RETURNED_CHEQUES, NOTES_PAYABLE = (
	"Notes Receivable",
	"Notes In Collection",
	"Returned Cheques",
	"Notes Payable",
)
# The root type a role's account must have (notes receivable are assets, notes payable are liabilities).
ROLE_ACCOUNT_TYPES = {
	NOTES_RECEIVABLE: "Asset",
	NOTES_IN_COLLECTION: "Asset",
	RETURNED_CHEQUES: "Asset",
	NOTES_PAYABLE: "Liability",
}

# step -> (cheque type, statuses it can start from, status it leads to)
STEPS = {
	"deposit": (RECEIVED, (IN_HAND, RETURNED), IN_COLLECTION),
	"collect": (RECEIVED, (IN_COLLECTION,), COLLECTED),
	"bounce": (RECEIVED, (IN_COLLECTION,), RETURNED),
	"endorse": (RECEIVED, (IN_HAND, RETURNED), ENDORSED),
	"give_back": (RECEIVED, (IN_HAND, RETURNED), GIVEN_BACK),
	"clear": (ISSUED, (ISSUED_STATUS,), CLEARED),
	"return_issued": (ISSUED, (ISSUED_STATUS,), RETURNED),
}
FIRST_STATUS = {RECEIVED: IN_HAND, ISSUED: ISSUED_STATUS}
# The statuses in which a cheque past its due date is overdue: a received one still to be cashed (in hand, or returned by
# the bank), an issued one not yet cleared. A cheque in collection is with the bank; an issued one that came back is closed.
OVERDUE_STATUSES = {RECEIVED: (IN_HAND, RETURNED), ISSUED: (ISSUED_STATUS,)}
# The statuses a cheque can already be in when the books open.
OPENING_STATUSES = {RECEIVED: (IN_HAND, IN_COLLECTION, RETURNED), ISSUED: (ISSUED_STATUS,)}
