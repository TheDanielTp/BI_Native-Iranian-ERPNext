"""The voucher register (track T1): a gapless document number per company and fiscal year over every posting voucher, with its daily
number, reference number and status. See docs/design/voucher_register_design.md."""

LIVE, CANCELLED = "Live", "Cancelled"
TEMPORARY, PERMANENT, FINAL = "Temporary", "Permanent", "Final"
STATUSES = (TEMPORARY, PERMANENT, FINAL)
# The fields that say a voucher corrects or continues another, in the order they are tried.
REFERENCE_FIELDS = ("amended_from", "return_against", "reversal_of")
