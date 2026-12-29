# Voucher register (track T1) — design

Status: design, written 2026-10-20; not built. The domain review calls this a go-live blocker: an Iranian auditor asks for the
**document number (شماره سند)** — one gapless sequence per company and fiscal year over every kind of voucher — and for the
status of each document. ERPNext names are per-doctype series by calendar year (`ACC-JV-2026-00012`) and say nothing about
either. The fund company runs July to June, so "calendar year" is wrong for it as well.

## 1. What the register must give

| Need | Meaning |
|---|---|
| Document number | 1, 2, 3 … per company and **fiscal year**, across Journal Entry, Sales/Purchase Invoice, Payment Entry, Stock Entry, Payroll, Cheque steps…: every voucher that posts to the ledger, one number per voucher |
| Daily number | the voucher's position within its posting date (شماره روزانه) |
| Reference number (عطف) | the number of the document this one corrects, reverses or continues; filled by the amendment, the reversal, the correction document |
| Status | **Temporary** (موقت: free to edit and cancel), **Reviewed** (بررسی‌شده: a second person went through it; section 7), **Permanent** (دائم: only a correction document or a role may change it), **Final** (قطعی: closed, nothing changes) |
| Renumbering | re-assign numbers by posting date (and creation order within a date) for the not-yet-final documents of a period, keeping a trail |
| Print | سند حسابداری with number, daily number, Jalali date, Kol/Moein/Tafsili codes |
| Control | a report of gaps (there should be none), duplicates, documents without a number, status by month |

## 2. Model

One table, `Voucher Register Entry` (not a field on each doctype: it must cover every voucher doctype, including ones this app
does not own):

`company`, `fiscal_year`, `voucher_type`, `voucher_no` (unique together), `register_number` (unique per company and fiscal
year among live rows), `daily_number`, `posting_date`, `reference_number` (nullable), `reference_voucher_type/no`, `status`,
`state` (Live / Cancelled), `numbered_on`, `locked_by`, `locked_on`.

`Voucher Register Counter`: one row per company and fiscal year with the last number, read with `FOR UPDATE` inside the posting
transaction, so a rolled-back voucher releases its number and **no gap can appear from a failure**.

### Assigning the number

The register entry is created when the voucher's **first GL Entry is inserted** (a `GL Entry` hook): that is the one place every
posting voucher passes through, including ones created by other apps, reposts (the entry already exists: nothing changes) and
imports. The fiscal year is the one that contains the posting date (ERPNext's Fiscal Year, per company; the fund company's July
year works unchanged). Cancelling a voucher marks its entry Cancelled and keeps the number visible (a cancelled document is
shown as باطل, as in a paper book); an amendment gets a new number and a reference to the old one.

### Status

Status moves forward only. *Temporary → Permanent* is an action over a date range ("make permanent up to 1405/05/31") that
asks for confirmation, lists what it will lock and checks the period's trial balance is balanced; *Permanent → Final* is part of
the year-end close (phase H). A guard on `before_cancel`, `before_update_after_submit` and the Tafsili Correction refuses a
change to a non-Temporary voucher unless the user has the role set in the register settings (default: Accounts Manager) and
gives a reason, which is written to the entry's trail. ERPNext's own frozen-date setting stays; this is stricter by document.

### Renumbering

Allowed only over Temporary documents (the permanent ones keep their numbers). It orders by (posting date, creation time, name),
assigns 1..n **after the last permanent number of that year**, keeps the old number in the trail, and runs inside one
transaction with a preview. It never changes voucher names; the register number is what the books show.

### Existing data

A patch numbers every existing live voucher once per company and fiscal year in (posting date, creation, name) order, marked
Permanent for closed years and Temporary for the current one, and writes nothing to the vouchers themselves. Imported fund and
company data keep their source voucher number in `accounting_import_voucher_number`; the register can be told to use it as the
reference number (a setting), never as the register number.

## 3. Reads

* **Voucher Register** report: number, daily number, date (Jalali), type, voucher, status, reference, total, with the filters of
  a book (from/to number, date, type, status); drill-through to the voucher.
* **Register check**: gaps, duplicates, vouchers with GL Entries and no entry, entries whose voucher is missing; advisory like
  the Tafsili health check.
* The journal and ledger reports show the register number beside the voucher name (a column the report extension adds).
* **Print format** "سند حسابداری": header with number, daily number, reference, date, description, rows with Kol / Moein / Tafsili
  codes and titles, debit/credit totals, three signature lines. Uses the Persian words helper for the total.
  Memorandum rows have their own table under the ledger rows, titled «حساب‌های انتظامی», with their own totals; the amount in words
  is the ledger's total, or theirs when the voucher has no ledger rows. The description is the voucher's own (شرح سند), as on the
  review screen: ERPNext does not copy a journal entry's to its ledger rows. The header leaves the line out when there is none.

## 4. Edge cases decided

* A multi-company inter-company voucher has one entry per company's ledger rows (the voucher is posted in both companies).
* Vouchers dated before the first fiscal year of a company belong to no year: refused at the hook with the message that names
  the missing Fiscal Year (a real setup error).
* A voucher reposted after its status is Permanent keeps its number and status (a repost is not a change of the document).
* Back-dated vouchers into a Permanent period are refused unless the role is held; with the role they are numbered at the end of
  the year's sequence and shown out of date order (the register is a sequence, not a date index), which is how a paper book
  behaves; a later renumbering of Temporary documents never touches them.
  **Built in 2026-12 (`register/lock.py`, HK-A25):**
  - **The range:** making documents permanent stores a "permanent through" date per company and fiscal year. It moves back only
    by the changer with a reason.
  - **The closing:** the same rule covers postings dated inside a year once its closing voucher exists.
  - **With the role:** a voucher is posted there by "Submit with a Reason", or for an import by the reason field on the Data
    Import. It becomes Permanent at once, and the reason goes to its trail.
  - **Imports** are no longer exempt from this rule or from the closed-year rule.
  - **Exemptions:** the year-end tool's own vouchers are exempt by name.
* Counter contention: the counter row is locked for the duration of the posting transaction. Imports that post thousands of
  vouchers do it in one connection per company; the lock is per company and year, so other companies are unaffected.
* Gaps from a cancelled draft cannot exist (drafts have no number).

## 5. Slices

| Slice | Content |
|---|---|
| T1a | Doctypes, counter, GL Entry hook, status model and settings, the backfill patch, the register report and the check |
| T1b | Status actions (make permanent over a range), guards on cancel / update after submit / Tafsili Correction, the role and the trail |
| T1c | Renumbering with preview; amendment, reversal and correction set the reference number |
| T1d | Journal and ledger columns, the print format, the fund company's July year verified |

Tests: numbers are gapless under rollbacks and savepoints, per company and fiscal year, across voucher types; the fund
company's year boundary (June 30 / July 1); cancellation keeps the number and an amendment references it; a Permanent voucher
refuses cancel, edit and correction without the role; renumbering over a mixed set; the backfill on a copy of the real data; the
report and print against the ledger.

## 6. Decisions still open (defaults chosen)

| Question | Default |
|---|---|
| Does a cancelled voucher keep its number visible? | yes (باطل) |
| Is the daily number per company or per company and type? | per company |
| Can status go backward? | no, except by a System Manager with a trail entry |
| Do draft or pending vouchers consume numbers? | no, only vouchers that have posted |

## 7. The review (HK-A5)

Built and live 2026-12-29 (`register/review.py`, the page `voucher-review`). A second person goes through the posted documents before they
become permanent. *Reviewed* (بررسی‌شده) sits between Temporary and Permanent.

**What a review means.** It covers what the reviewer saw, so nothing that would change it goes through while it stands:

| What happens to a reviewed voucher | Result |
|---|---|
| Cancel, "Cancel with a Reason", ledger repost, Tafsili Correction and its reversal | refused: the review must be taken back first |
| An edit after submit that leaves the ledger as it is | allowed, written to the trail, as for a Permanent voucher |
| ERPNext writes new ledger rows for it (items revalued, a landed cost) | allowed; the review ends by itself and the trail says why |
| Renumbering | it takes part and stays reviewed |
| Make Permanent | it becomes Permanent, and keeps who reviewed it and when |

Renumbering takes reviewed documents along because it only touches the documents above the last locked number: if a review locked
the number too, reviewing one recent document would hold the numbers of every document before it.

**Who.** The settings name the reviewer role (empty = Accounts Manager; a System Manager always may). It is a role of its own: the
role that may change a permanent voucher does not review once another one is named. Any reviewer may take back any review, with a
reason. The entry keeps the reviewer and the time; every review, its comment and every taking back goes to the trail.

**Each company's choice**, in the table of the settings; a company without a row has neither rule:

* *Review Before Permanent*: documents become permanent only after a review. Cancelled ones need none. The year end follows it: a
  closing that makes the year final stops before the opening until every document of the year is reviewed, the closing's own
  vouchers among them. A voucher posted into a locked range with a reason still becomes Permanent at once, by the changer role.
* *Someone Else Reviews*: nobody reviews a voucher they made or posted themselves.

**Moving back.** Reopen can also move documents back to Reviewed: as they were before they became permanent, so the ones nobody
had reviewed go back to Temporary. Back to Temporary drops the reviews.

**The screen.** «بررسی اسناد», in the menu under the voucher register: the open documents of a company in the order of their
numbers on one side (filters: fiscal year, status, dates, voucher type, who issued it, number), the one in hand on the other with
its ledger and memorandum rows, Tafsili accounts, party, foreign amounts, attachments and trail. It opens on the fiscal year that
covers today; when nothing is found there, the year is left out and the documents of every year are shown. A year the user chose
stays. "Mark as Reviewed" opens the next one that waits; several can be ticked and moved together, and the ones that cannot be
moved are named with the reason. What was moved stays in the list, marked, until the list is refreshed. A user sees only the
voucher types and vouchers they may read. The voucher's own form has the same two actions, the register report has the reviewer as
a filter and a column, and the printed document has the reviewer's name above the signature.

Not built: a report of how many documents each person issued and reviewed (a step of HK-A2's drill screens, if wanted), and a
message to the person who issued a voucher when its review is taken back.

Tests: `register.test_review`, one in `year_end.test_year_end_completion`, and `tests/test_voucher_review.cjs`.
