# Year-end close (phase H2) — design

Status: design, 2026-10-21. Builds on the opening machinery of C4 (`tafsili/opening.py`), the document kinds
(`accounting/document_kinds.py`: opening, closing, account-closing) and the voucher register (T1, status Final).

## 1. The Iranian year end

Three documents end a year and start the next, each a single (large) accounting document in practice:

| Document | Persian | What it does |
|---|---|---|
| Closing of the temporary accounts | سند بستن حساب‌های موقت | Closes every income and expense account to the **profit and loss summary** account (خلاصه سود و زیان), then closes that account to **retained earnings** (سود و زیان انباشته). |
| Closing of the permanent accounts | سند اختتامیه | Reverses every balance-sheet balance against the **closing/opening account** (حساب اختتامیه / افتتاحیه), so the year ends with all accounts at zero. |
| Opening of the new year | سند افتتاحیه | Opens every balance-sheet balance on the first day of the next fiscal year against the same account, with the same detail (تفصیلی). |

ERPNext has only the Period Closing Voucher (income and expense to one retained-earnings account, no summary step, no closing of
the balance sheet) and the Opening Entry journal type. The app already classifies the three kinds
(`voucher_subtype` = `Account Closing Entry`, `Closing Entry`, opening entries) so the reports can include or exclude each.

## 2. The tool

One control document, **Year End Closing** (company, fiscal year, next fiscal year, the three accounts, per-layer "carry to the
next year" choices, the dates), with the steps it made. Each run is **previewed**, **re-runnable** and **reversible**:

1. *Temporary accounts*: for every income and expense account, per party, cost center, project and Tafsili tuple with a balance
   for the fiscal year, a row that reverses it; the difference goes to the profit-and-loss summary account. A second document
   closes the summary to retained earnings. Dated the last day of the fiscal year, subtype `Account Closing Entry`.
2. *Permanent accounts* (اختتامیه): for every balance-sheet account, per party and the whole Tafsili tuple, a row that reverses
   the balance as of the last day (after step 1), against the closing/opening account. Subtype `Closing Entry`.
3. *Opening*: the mirror of step 2 on the first day of the next fiscal year: Journal Entries of type Opening Entry, the same
   accounts and parties and the Tafsili tuples **minus the layers the company chose not to carry** (rows that become equal are
   merged), against the closing/opening account.

Documents are split into Journal Entries of at most 90 rows (ERPNext queues a larger one); the closing/opening account nets to zero
across the chunks of each step. The chunks of a step are one transaction.

**Nature adjustment** (optional, between steps 1 and 2; HK-A3 in `hamkaran_gap_analysis.md`).
- **What it moves:** every balance-sheet balance on the wrong side of its account's nature, to the account's nature adjustment
  account (`accounting/nature.py`). It works per account, or per account and leaf of the account's nature group, and moves
  every ledger balance the bucket is made of. Example: a customer's credit balance under a debit receivable moves to an
  advances-received account.
- **What the moved row keeps:** the party, if the adjustment account is a receivable or payable account; the dimensions; and each
  Tafsili account in the adjustment account's layer that takes its group. Anything else is dropped.
- **The voucher:** an ordinary voucher dated the last day, so the year-end statements show the reclassification. It is kept out of
  the receivable and payable ledger like the closing.
- **Buckets that aren't moved:** a bucket with no adjustment account, or kept in another currency, is listed in the preview and not
  moved.
- **Refusing the closing:** with "Refuse the closing while contrary balances remain", step 2 is refused while any bucket is left.
- **Moving back:** after step 3 the moved balances go back on the first day of the next year, without the layers not carried,
  unless "Reverse the nature adjustment after the opening" is unticked.
- **Exemption:** the tool's own vouchers carry a document flag, so the nature control during the year doesn't stop them. A manual
  voucher of the same kind is still checked.

**Memorandum (انتظامی) accounts** are not in the general ledger; their balances are carried by their own opening in the
memorandum ledger (a later slice reuses the same preview).

**Foreign-currency revaluation** (H3) is its own step before step 1, using ERPNext's Exchange Rate Revaluation per account.

## 3. Checks

* Before: the books balance as of the last day; no draft or pending vouchers of the year; the fiscal year and the next one exist;
  the three accounts are ledger accounts of the right kind and, if they have Tafsili layers, nothing mandatory (the tool posts
  without a tuple on them). Every step checks these again.
* Before, what ERPNext keeps in ledgers of its own (audit H-7, decided by the owner on 2026-11-17 as Q4: real vouchers, made
  safe): the close is refused while the company has a Period Closing Voucher (ERPNext refuses opening entries after one), a
  balance on a stock account (only stock transactions may post there), or assets registered as ERPNext Asset documents. Fixed
  assets kept by plain journal entries close like any other account. An earlier year whose income and expense were never closed
  is named, and a foreign-currency balance that is zero in one currency and not in the other is revalued first.
* The closing and the opening reverse each other per party, so they are kept out of ERPNext's receivable and payable ledger
  (their Payment Ledger Entries are delinked): the receivable and payable reports, aging and payment reconciliation keep showing
  the invoices themselves. The general ledger keeps every row.
* A closing or opening row repeats the ledger's Tafsili tuple exactly, also a value the account's rules no longer accept (a rule
  tightened since); only the balancing row is completed and checked like any other. Custom accounting dimensions are kept apart
  like cost center and project, and each finance book is closed and opened in entries of its own.
* A closing's voucher is cancelled by reversing the closing, never on its own form.
* After: every income/expense account nets to zero at the last day (per account and tuple); every balance-sheet account nets to
  zero after the closing; the opening reproduces each closing balance per account, party and carried tuple; the closing/opening
  account nets to zero across both. A failed tie-out rolls everything back.
* The voucher register (T1): after the run the year can be made permanent and then final; closing documents are numbered like any
  other; reversing a run cancels its vouchers and is refused when the year is final.

## 4. Slices

| Slice | Content |
|---|---|
| H2a | Year End Closing doctype, preview, step 1 (temporary accounts, summary, retained earnings), its tie-out and reversal |
| H2b | Steps 2 and 3 (closing, opening with the carry choices), tie-outs, reversal; the company-level checks |
| H3 | Foreign-currency revaluation step; memorandum balances; register Final; the run on the real companies in a rehearsal |
