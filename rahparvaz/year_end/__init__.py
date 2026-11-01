"""The Iranian year-end close (phase H2): closing the temporary accounts, closing the permanent accounts (اختتامیه) and opening the
next year (افتتاحیه). See docs/design/year_end_design.md."""

STEP_TEMPORARY = "Temporary Accounts"
STEP_SUMMARY = "Summary to Retained Earnings"
STEP_PERMANENT = "Permanent Accounts"
STEP_OPENING = "Opening"
STEPS = (STEP_TEMPORARY, STEP_SUMMARY, STEP_PERMANENT, STEP_OPENING)
CHUNK = 90
