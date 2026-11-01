# انتظامی (memorandum) accounts design

Status: decisions agreed, details marked **to confirm** below. Not yet implemented. This
comes **before** the Tafsili redesign (`archive/tafsili_design.md`), which then serves whatever
this model leaves.

## What انتظامی accounts are

Accounts for guarantees and contingent items (promissory notes, guarantee cheques, bank
guarantees). They are not Balance Sheet or Profit and Loss accounts: they never appear in
the financial statements and their numbers must not affect any financial figure. Iranian
charts keep them in group 9 («به نفع / به عهده شرکت» and their «طرف حساب انتظامی» contras).
The opening document carries their balances into the new year (the closing document
clears them), in the document's own انتظامی section.

## Why isolation has to be structural

ERPNext's Account has five root types and no non-financial one; a child inherits its
parent's. Every stock financial report reads the GL by root type. A flagged account in
the GL would leak into ERPNext's own reports and into any report that forgot to exclude
it. So the numbers must not be in GL Entry at all.

## Decisions

1. **Own ledger table, never the GL.** A new `Memorandum Ledger Entry` doctype holds the
   numbers, shaped like GL Entry (company, posting date, account, debit, credit, voucher
   type and number, row, remarks, `is_opening`, `voucher_subtype`, `is_cancelled`, and the
   `tafsili_1..N` columns of the Tafsili design). Nothing in ERPNext reads it.
2. **Accounts live in the Account tree** with an `is_memorandum` flag.
   * A flagged account can never be posted to the GL: GL Entry validation rejects it.
   * The flag is consistent along the tree: children of a flagged group are flagged, and
     a flagged group holds only flagged accounts.
   * It reuses codes, group levels, permissions and the Tafsili layer tables. Their zero
     balance in ERPNext's trees and stock reports is harmless; the Iranian reports exclude
     flagged accounts explicitly.
3. **Entry: a second section inside the Journal Entry** («حساب‌های انتظامی»), a child
   table `Journal Entry Memorandum Account` (account restricted to flagged accounts, debit,
   credit, remark, Tafsili columns). One document can carry financial and انتظامی lines.
   On submit the section writes Memorandum Ledger Entry rows; on cancel it reverses them;
   amendments follow ERPNext's own pattern. ERPNext's reposting does not know the memo
   ledger, so the app provides its own rebuild from the Journal Entry.
4. **The separate Memorandum Voucher / Account / Line doctypes are removed** after their
   data is migrated (the Memorandum Ledger report stays, rebuilt on the new ledger table): the 181
   vouchers become memorandum
   sections on their source Journal Entries (and ledger entries); the 32 memorandum
   accounts become flagged accounts (the Veresk ones already exist in its chart; the fund's
   are created under a group 9 in its chart); the Statement's special memorandum guard
   becomes an exclusion of flagged accounts.
5. **Reports: none, except the انتظامی ledger.** انتظامی entries are not part of the
   default ledgers and appear in **no** other report: not the Journal / daybook, not the
   Kol, Moein or Tafsili books, not any trial balance, balance sheet, profit and loss or
   other financial report, and not ERPNext's own reports. The only place they appear is
   their own ledger (the existing Memorandum Ledger report, rebuilt on
   `Memorandum Ledger Entry`). Every other report ignores the table, and flagged accounts
   are excluded from the Iranian reports' account lists. The notes-oriented view
   (balances by account and Tafsili, feeding the contingent-liability disclosure) belongs
   to that same ledger and comes later.
   * **Documents, not reports:** the opening and closing documents carry انتظامی
     balances in their own memorandum section (Veresk's data does exactly this).
6. **Document kinds apply** to memorandum entries too: they carry `is_opening` and
   `voucher_subtype`, so the opening, closing and account-closing options work on them.

## Confirmed by the Veresk data

* **Each document's memorandum part balances on its own:** all 36 memorandum vouchers
  have debit = credit.
* **They travel through the year-end documents:** 12 opening and 14 closing documents
  carry انتظامی lines, so the closing document zeroes the accounts and the opening
  document reopens them, as for the financial accounts.
* **Memorandum and financial lines share documents:** 30 of the 36 memorandum vouchers
  belong to a source document that also has financial lines; 6 are memorandum-only.
* **Contras live in their own group:** group 91 (به نفع / به عهده شرکت: 911, 912) holds
  the memo accounts and group 92 (طرف حساب‌ها) their contras.
* **Tafsili on memorandum lines is occasional:** the rules exist on only 3 memorandum
  accounts, all in the fund company.

## Still to confirm

* Memorandum amounts in company currency only, with no party or cost center on the lines
  (assumed yes).

## Slice 1 as built

* `Account.is_memorandum` (custom field). Tree rules in `memorandum/accounts.py`: children
  of a flagged group are flagged automatically, flagging a group flags everything below it,
  and an account cannot be flagged while it has **live** (not cancelled) GL rows, nor
  unflagged while it has memorandum rows.
* GL Entry `validate` hook rejects any row on a flagged account; Journal Entry `validate`
  gives the friendly row message.
* `Memorandum Ledger Entry` (system-written, `flags.memorandum_posting` required) and the
  child table `Journal Entry Memorandum Account` (custom section `memorandum_accounts` on
  Journal Entry). Both already carry `tafsili_1..4` so the later Tafsili migration does not
  touch them again.
* Checks: `rahparvaz.memorandum.test_memorandum.run_all`.
* For slice 4: the Veresk company still has 116 cancelled GL rows on the accounts the old
  migration moved to Memorandum Account; they do not block flagging because they are
  cancelled.

## Slice 2 as built

* `memorandum/posting.py`: submit inserts the ledger rows with **one bulk insert**; cancel
  flags the live rows `is_cancelled` with **one UPDATE** (no counter-rows: every
  memorandum reader filters on `is_cancelled = 0`, and the GL only reverses because its
  reports sum rows); amending posts the new voucher; `rebuild_journal_entry` /
  `rebuild_all` recreate rows from the documents (cancelled documents keep cancelled
  rows); `classify` keeps `voucher_subtype` / `is_opening` in step with
  `reclassify_journal_entry`.
* `memorandum/journal_entry.py`: section validation (one query for all accounts: flagged,
  enabled ledger account of the document's company, exactly one positive side, section
  balanced on its own), posting hooks, deletion of rows with a deleted cancelled document,
  and the same fiscal-year, closed-period and frozen-date rules as GL postings.
* A Journal Entry may hold only the memorandum section (6 of Veresk's 36 memorandum
  vouchers are such): `accounts` is no longer mandatory (Property Setter) and the
  controller extension keeps the rule "at least one of the two tables has rows".
* `voucher_no` of the ledger is plain Data (not a Dynamic Link) so a Journal Entry is never
  "linked" to its ledger rows and cancelling stays free of link checks.
* Checks: `test_posting.py`, run by `test_memorandum.run_all` (lifecycle, validation, kinds,
  amend and rebuild, frozen books, deletion, single-bulk-insert efficiency).

## Slices 3 to 5 as built

* **Form (slice 3):** `public/js/memorandum_journal_entry.js` limits the section's account
  picker to enabled flagged ledger accounts of the company and wraps ERPNext's shared
  account query so no picker of the form (grid, quick entry) offers a memorandum account;
  entering one side clears the other; an orange note shows the section's imbalance while
  typing. `public/js/memorandum_account.js` locks the flag inside a memorandum group.
* **Migration (slice 4):** `memorandum/migration.py` (patch `migrate_memorandum_to_ledger`)
  moved the old data in one transaction, verified it (per account and Tafsili pair totals
  and counts, cancelled history, per-document balance, GL unchanged) and then
  `remove_old_memorandum_model` plus Frappe's orphan clean-up removed the old doctypes.
  Veresk: 18 accounts, 30 vouchers attached to their Journal Entries, 6 turned into
  memorandum-only Journal Entries; the fund: 14 accounts, 50 attached, 273 memorandum-only.
  Cancelled history keeps its original (pre-rescale) amounts. Both importers
  (`vouchers.py`, `fund_sql.py`) now write the section of one Journal Entry per source
  voucher and reconcile against the memorandum ledger; Rial-sized `DECIMAL(30,9)` columns
  cover the new tables.
* **Report (slice 5):** the Memorandum Ledger report is rebuilt on the new table: per
  account an opening balance, movements with a running balance and a debit/credit marker,
  period totals and closing balance; account (group) and Tafsili filters, source voucher
  number, and the opening/closing/account-closing exclusions. No other report reads the
  table (a test scans the code base), flagged accounts are left out of the Iranian
  account pickers, the Trial Balance structure and the Statement of Financial Position.

## Implementation slices

1. Schema: `is_memorandum` on Account with its tree rules and the GL block; the
   Memorandum Ledger Entry doctype; the Journal Entry section.
2. Posting, cancel, amend and rebuild logic, with validations.
3. Journal Entry UI for the section.
4. Migration of the old doctypes' data, importer changes, removal of the old doctypes,
   report and API; the Statement's exclusion switched to the flag.
5. The انتظامی ledger (the Memorandum Ledger report on the new table) and the guarantee
   that no other report reads انتظامی data; opening and closing documents' memorandum
   section.

Then the Tafsili slices, whose tables and columns also cover memorandum accounts and
lines, so nothing is migrated twice.
