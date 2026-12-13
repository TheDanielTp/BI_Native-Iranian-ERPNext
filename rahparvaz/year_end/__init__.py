"""The Iranian year-end close (phase H2): closing the temporary accounts, adjusting contrary balances, closing the permanent
accounts (اختتامیه) and opening the next year (افتتاحیه). See docs/year_end_design.md."""

STEP_TEMPORARY = "Temporary Accounts"
STEP_SUMMARY = "Summary to Retained Earnings"
STEP_PERMANENT = "Permanent Accounts"
STEP_OPENING = "Opening"
# Account nature (accounting/nature.py): contrary balances moved to each account's adjustment account before the closing,
# and moved back after the next year's opening.
STEP_NATURE = "Nature Adjustment"
STEP_NATURE_OPENING = "Opening Nature Adjustment"
STEPS = (STEP_TEMPORARY, STEP_SUMMARY, STEP_NATURE, STEP_PERMANENT, STEP_OPENING, STEP_NATURE_OPENING)
CHUNK = 90
