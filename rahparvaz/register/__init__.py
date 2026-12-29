"""The voucher register (track T1): a gapless document number per company and fiscal year over every posting voucher, with its daily
number, reference number and status. See docs/voucher_register_design.md."""

LIVE, CANCELLED = "Live", "Cancelled"
TEMPORARY, REVIEWED, PERMANENT, FINAL = "Temporary", "Reviewed", "Permanent", "Final"
STATUSES = (TEMPORARY, REVIEWED, PERMANENT, FINAL)
# Open documents are still renumbered, and still have to be made permanent; the books of a locked one do not change.
OPEN, LOCKED = (TEMPORARY, REVIEWED), (PERMANENT, FINAL)
# The fields that say a voucher corrects or continues another, in the order they are tried.
REFERENCE_FIELDS = ("amended_from", "return_against", "reversal_of")
