# Rahkaran comparison: gap analysis and phased plan

Status: **v4, 2026-12-13; reviewed against the live site 2026-12-26.** Revised and agreed after an independent review (four rounds).
Phase 1 is built and live, except the electronic commercial books file, which waits for the official specification (Progress and
the review below). §4.6 holds what was agreed with the payroll session on 2026-12-15, approved by the owner the same day; the
payroll session is building its side. The owner started phase 2 on 2026-12-26 with HK-T2a, live since 2026-12-28; HK-A18 and HK-A5 are live since
2026-12-29, HK-A6 since 2026-12-30.
Phase 3 waits for the owner's approval.

## Progress

The owner approved phase 1a on 2026-12-13 and answered Q2: posting into a locked range is allowed with the changer role and a
reason. Phase 1a went live on rahparvaz.localhost on 2026-12-13 (71229e1; the audit session's rollback checks found that an account
rename failed on the nature cache hook, fixed in df27861). The browser check of 2026-12-14 found one fault: the collapsed «ماهیت
حساب» section on Account had taken in ERPNext's account type, tax rate, freeze, balance-must-be and include-in-gross fields. The fix
(the section now follows ERPNext's last field of the first section, which holds on new sites too, with a test of the form's
layout) and a fix for the memorandum guard check (the year end reads memorandum balances through `memorandum/posting.py`) went
live on 2026-12-15 with HK-P2 and HK-P3 (`5eaeb0d`; the audit session's second deploy of that day).

On 2026-12-15 the owner said to start phase 1b, and the same day answered Q10 (keep ERPNext's own charts on offer for Iran too, for
now, to be revised later) and Q13 (10% from 1 Farvardin 1405). HK-A24, HK-A10 and HK-A11 with the HK-X1 VAT seed went live on
2026-12-25 (`503489b`). The audit session's check found that both new statements opened on the current, empty year; fixed and live
the same day (`75836f6`).

On 2026-12-15 the owner approved the HR and payroll points agreed with the payroll session, on both sides: this plan's §4.6 and
§4.6.1, and the payroll design's §15.4. That answers Q7 (one request for every official format, and the sample-export plan with its
conditions; obtaining the files is the owner's step), Q11 (the fixed payroll engine) and Q12 (the shared interfaces). The payroll
session's order of work is in its design (§15.4 to §15.6).

| Item | State |
|---|---|
| HK-A3 nature control | Built on branch `claude/awesome-kowalevski-3c00ac`:<br>• fields with Kol → Moein inheritance;<br>• the check after each voucher, with its exemptions;<br>• the Contrary Nature Balances report;<br>• the Tafsili health check now uses the account's own nature;<br>• the optional year-end nature adjustment and its reversal after the opening.<br>Tests: `accounting.test_nature` (20), `year_end.test_nature_adjustment` (6). Live since 2026-12-13. |
| HK-A25 locked range | Built on the same branch:<br>• the stored permanent-through date, which moves back only by the changer with a reason;<br>• the closing-exists rule;<br>• "Submit with a Reason" (the voucher becomes Permanent and the reason goes to its trail);<br>• the Data Import reason field;<br>• the year-end tool exempt by voucher;<br>• memorandum entries checked;<br>• the closed-year rule no longer exempts imports.<br>Tests: `register.test_locked_range` (14). Live since 2026-12-13. |
| HK-A13 year-end completion | Built on the same branch:<br>• memorandum balances closed and reopened in memorandum-only vouchers;<br>• "make the year Final after the opening" (on by default; reversing the closing reopens the year);<br>• "Undo the Last Step", which undoes the steps one at a time in reverse order;<br>• clearing accounts that must be zero before any step;<br>• stock and ERPNext Asset refusals kept (HK-S1, HK-N4).<br>Tests: `year_end.test_year_end_completion`. Live since 2026-12-13. |
| HK-A7 legal-books run | Owner Q3 (2026-12-13): memorandum rows stay out. Built on the same branch:<br>• the submittable **Legal Books Run**: locked vouchers only, in register order, summed per Kol per day or per voucher, with entry and page numbers that continue the year's previous run;<br>• the prints **Legal Journal** and **Legal General Ledger**, with page carry-forward (each Kol on its own pages);<br>• the audit workbook (journal and trial balance), for an audit such as social security's.<br>The electronic commercial books file waits for the official specification (Q7). Tests: `legal_books.test_legal_books`. Live since 2026-12-13. |
| HK-P2 year-end checks hook | The owner said on 2026-12-15 to build it now. Built on the branch: other apps list `check(doc)` paths under `rahparvaz_year_end_checks` in their hooks; each gets the Year End Closing and returns problem texts, shown under the app's title, which stop every step but never an undo. A check that cannot run is itself a problem. Tests: three in `year_end.test_year_end_completion`. Live since 2026-12-15. |
| HK-P3 nature warnings in a dry run | Built with HK-P2: a voucher given an empty list in `flags.rahparvaz_nature_warnings` before submit or cancel collects its Warn rows there as (account, leaf, nature, balance, message) instead of a popup; a Block still refuses, and the list then holds the voucher's warned rows. Tests: three in `accounting.test_nature`. Live since 2026-12-15. |
| HK-A24 statement of changes in equity | Phase 1b. Live since 2026-12-25: seven Equity categories in the shipped list; the report «صورت تغییرات در حقوق مالکانه» (columns by component, rows placed by voucher, restatement of the comparative year, closing as the sum of rounded rows). Tests: eleven in `financial_reporting.test_equity`. A capital increase from retained earnings or reserves sits on the capital increase row, as on the model statement. |
| HK-A10 cash-flow statement | Phase 1b. Live since 2026-12-25, with both statements in the «صورت‌های مالی» menu: the cash-flow item and look-through tick on Account (Kol → Moein), the item on Journal Entry rows and Payment Entry, the report «صورت جریان‌های نقدی», and the Cash Flow view of the Account Classification Review. Tests: nine in `financial_reporting.test_cash_flow`. On hk-test all 217 site tests pass; the 41 check suites give the same 28 passes as before, the 13 others failing on that site's missing data. Still to check: on an imported chart, tagging the Kols leaves the unclassified line at zero (no company's accounts are tagged yet). |
| HK-A11 chart templates, account roles, wizard | Phase 1b. Live since 2026-12-25: four activity templates in ERPNext's wizard and Company form, the account roles, the Chart Readiness report, a company from an existing one, the wizard's Jalali year, and the payroll roles of HK-P4. Tests: `accounting.charts.test_charts` (36, with the VAT seed). The setup wizard itself has not been run in a browser. |
| HK-X1 VAT seed | The seed part, with HK-A11. Live since 2026-12-25, for new companies only. The invoice-level part stays in phase 2 with roadmap E. |
| HK-T2a cheque completion | Phase 2, started by the owner on 2026-12-26. Live since 2026-12-28 (`1f4da28`; the patch `fill_cheque_details` filled the two cheques there, and the books did not change). No step has been posted on the live site yet, and no company there has named the new accounts:<br>• legal action with its route, write-off, taking a cheque back from the bank, an endorsed cheque that bounced;<br>• the agreement date, used wherever the due date decided something;<br>• the term, with long-term accounts that are non-current, and the move to current at the reporting date (Cheque Statement, and a year-end check);<br>• the nature (normal or guarantee);<br>• two steps that post nothing;<br>• undo restores exactly what a step changed.<br>Design and choices: `cheque_design.md` section 5. Tests: `cheque.test_lifecycle` (35) and one in `accounting.charts.test_charts`, on the Statement of Financial Position itself. Checked in the browser in Persian. |
| HK-A18 voucher entry aids | Phase 2, started by the owner on 2026-12-28. Live since 2026-12-29 (`af7f223`; the books did not change):<br>• the balancing amount (button, F8);<br>• the balance panel of the row in hand, with its party and Tafsili accounts;<br>• standard descriptions on accounts, offered as a row's description is typed;<br>• copying a voucher with its descriptions, rows from another voucher, swapping debit and credit;<br>• rows from Excel, checked before they are added, and to Excel.<br>The aids only fill the form. Design and choices: `voucher_entry_design.md`. Tests: `voucher_entry.test_voucher_entry` and `tests/test_voucher_entry.cjs`. Checked in the browser in Persian. No company has written standard descriptions yet. |
| HK-A5 reviewer status | Phase 2, started by the owner on 2026-12-29. Live since the same day (`01564bc`; the books did not change, and no company has set its two rules yet):<br>• the status Reviewed (بررسی‌شده) between Temporary and Permanent, with a reviewer role; a reviewed voucher is not cancelled, reposted or corrected until the review is taken back, and the review ends when its ledger rows change;<br>• the two-pane screen «بررسی اسناد», one document after another or several at once;<br>• each company decides whether the review comes before Permanent, and whether someone else has to do it.<br>Design: `voucher_register_design.md`, section 7. Tests: `register.test_review`, one in `year_end.test_year_end_completion`, `tests/test_voucher_review.cjs`. Checked in the browser in Persian. |
| HK-A6 posting sources | Phase 2, started by the owner on 2026-12-29. Live since 2026-12-30 (`d1e5dde`; the books did not change, and no account is restricted yet):<br>• on an account, the parts of the system that may post to it, taken from the Kol like the nature; nothing is restricted until a company does it;<br>• the source of every Journal Entry is read from the marks stored on it (cheque, asset, payroll run, year-end, import);<br>• openings, closings, system entries and imports are never refused, nor is cancelling an older voucher;<br>• the changer role may post anyway with a reason, kept in the register's trail;<br>• a report shows where each account's postings came from, to read before restricting it.<br>Design: `posting_sources_design.md`. Tests: `accounting.test_posting_sources`, `tests/test_voucher_register.cjs`. Checked in the browser in Persian. |

Faults of the cheque module found while building HK-T2a, all fixed with it: a cancelled cheque could not be amended; the open-cheque
sheet refused «برگشت‌خورده», and a second cheque when it had no Tafsili column; a step trusted the form's copy of the cheque, with
its amount; a cheque collected through another bank left the first bank's collection balance open; the person card counted an issued
cheque that had come back as open.

Fault found while building HK-A5, fixed with it: reversing a Tafsili correction changed permanent and final vouchers without asking
the register, and without a line in their trail.

Fault found while building HK-A6, fixed with it: «ثبت با ذکر دلیل» on a voucher of more than 100 rows lost the reason, because ERPNext
submits such a voucher in a background job; the posting into the locked period was then refused.

Found then too, and fixed right after it: the «سند حسابداری» print left out a voucher's memorandum rows, so a voucher with nothing else
printed an empty table and zero in words.

Faults found while building HK-A18, fixed with it: an imported voucher could not be amended or duplicated (its unique import mark was
copied along), and a duplicated row of an unbalanced voucher got both a debit and a credit.

### Review of 2026-12-26, against the live site

| Part | Built and live | Open |
|---|---|---|
| Phase 1a | HK-A25, HK-A3, HK-A13, HK-A7's books run, prints and audit workbook; HK-P2, HK-P3 | HK-A7's electronic books file (official specification, Q7) |
| Phase 1b | HK-A24, HK-A10, HK-A11, HK-X1's seed | — |
| Phase 2 | HK-T2a, since 2026-12-28, HK-A18 and HK-A5, since 2026-12-29, and HK-A6, since 2026-12-30 (nothing on the day of the review) | the rest, none of it P1 |
| Phase 3 | nothing | all of it |
| HR and payroll (payroll session) | HK-H1, H2, H12, H4 and HK-P1 (slice 5b); H7's suspension and return (7a); H6 (7c); its checks for HK-P2 and HK-P3 | H9 (7d); H5, H7's two-step approval, H10, H13 (7e); H8 and HK-P6 (first real bank format); H3 (needs HK-X2); H14; HK-P4's offer, which could start now that HK-A11 is live; HK-P5 (HK-D1); HK-P7 (HK-N5) |

What the review found:

1. **Live, but not set up.** No company has set an account nature, a cash-flow item or a kept role; no legal-books run exists, and
   our year-end tool has closed no real year yet (the closings there are came with the imports). Until accounts get their items, the cash-flow statement puts every movement on its unclassified
   line; three imported companies have no account of type Cash or Bank, so theirs is empty, and says so. Setting these up is
   each company's configuration, on its accounts, the Account Classification Review and Chart Readiness.
2. **Fault: ERPNext's own equity categories on the statement of changes in equity.** An account in ERPNext's «Share Capital» was
   treated as a company's own category, not as «سرمایه»: the column title stayed English, its place was wrong, and a capital
   increase on it landed on "other changes". Totals were right. **Fixed and live the same day:** Share Capital is capital.
   «Reserves and Surplus» mixes share premium, the reserves and retained earnings, so it keeps one column with a Persian title,
   and the statement names its accounts, whose category the company sets on the account.
3. **Lock date of older permanent years.** Years made permanent before phase 1a had no stored permanent-through date, and the
   register's backfill still numbered a closed year as Permanent without one. All of them have their closing voucher, so the
   closing-exists rule locked them; cancelling a closing would have left that year open to new postings. **Fixed and live the
   same day:** `register.lock.fill_missing_locks` stores the date from the year's own vouchers (a closed year with nothing
   Temporary: its last day; otherwise its last Permanent voucher), called by the backfill and by a patch for the years that
   exist. A date moved back on purpose stays.
4. **The VAT seed reaches new companies only.** An existing company has no way to get it except by hand, and ERPNext's old 7%
   templates are still there, some on accounts or companies that no longer exist.
5. **Roadmap status.** `tafsili_roadmap.md` still listed C1 to C3 as not started; corrected with this review.
6. **What holds up phase 2:** HK-A1 (and HK-A2, HK-A14) wait for AUDIT step 14; HK-A4 for H-18 (Q8); HK-A9 for Q5; HK-T9 for Q4,
   and HK-D4 for HK-T9 and M-16(b); HK-D1 for Q6; HK-X3 for Q7. Nothing holds up A5, A6, T1, T10, T3, T4, T5, T6, T8, X2, D2 and I1.

## 1. Scope and method

We studied a live Rahkaran (Hamkaran System) web site, version 17.1, **read only**: no data created, no process run. The account
had every licensed menu: General Ledger with Tafsili management, Receipt & Payment (treasury), tax accounting, base data, human
capital (payroll), logistics (inventory), and system administration. Sales, purchasing, fixed assets, cost accounting and budgeting
were not licensed, so they are not covered.

Sources, in order of weight:
1. **The pages themselves:** lists, view-only forms, report filter forms, settings pages, and the records the system ships with
   (voucher types, Tafsili types, tax groups, payment reasons, treasury document templates, the default chart of accounts).
2. **The public interface text of each module** (field labels, options and validation messages), which shows fields and rules of
   forms we did not open.

The site held almost no transactions, so behaviour was inferred from configuration, forms and stated rules, not from use.
Everything below is in our own words; no Hamkaran text, image or code is copied. This document holds features only, no company
figures. The raw notes and the review rounds stay outside git (`research_notes/hamkaran/`).

The standing rules apply to every item:
- design for the Iranian standard, not one company;
- each company decides its Tafsili structure (templates are optional offers, never applied by default);
- no generation of notes to the statements;
- the owner's Persian glossary.

**Scale.**
- **Priority:** P1 = needed before a real Iranian office runs natively, or required by law; P2 = strong value; P3 = later.
- **Size**, as in `tafsili_roadmap.md`: S about one working session, M two to three, L four to six, XL more.
- **Action:** add (new), improve (extend what we have), update (change what we have), remove, research (needs a specification or a design first).

**IDs.** Every item is `HK-<area><n>`, so it can't be confused with roadmap slices (A–K, T1–T3, I1–I4) or with the HR design's
decisions (D1–D18).

## 2. Summary

**Where we match or exceed Rahkaran:**
- **Tafsili:** layered Tafsili with several groups per layer, connections to masters, derivation at posting, a correction document
  and health checks. Rahkaran has one slot per Tafsili type and a flat "which types this Moein takes" rule.
- **Statements:** the Statement of Financial Position, P&L by function and by nature, comprehensive income, EPS and restatement are
  built. Rahkaran ships an empty statement-template list. Two of Standard 1's basic statements were still missing when this was
  written: **changes in equity and the Iranian cash-flow statement** (live since 2026-12-25).
- **Gapless register:** official and daily numbers at posting; Temporary → Permanent (by date range) → Final.
- **Memorandum:** accounts on their own ledger.
- **Books:** the Iranian ledger already shows one Tafsili across all Moeins and the account × Tafsili intersection. The trial
  balance has a Tafsili level with a remainder row.
- **Payroll design:** month locks, retroactive recalculation, explainability, payment in parts, provisions.

**Where Rahkaran is ahead, or where it showed us a gap of our own** (as found on 2026-12-13; points 1, 3 and 4, and the books of point 2,
are built since):
1. **Controls before go-live**:
   - **posting into a locked range** (our Permanent range, or after the closing) is still open to any user;
   - account **nature control** (warn or block, per Moein or per Moein × Tafsili) and its year-end adjustment;
   - year-end completion: memorandum carry-forward, making the year Final, and clearing checks.
2. **Statutory outputs**: legal journal and ledger books with page carry-forward; the electronic commercial books file; the
   social-security audit export.
3. **The two missing statements** (cash flow, changes in equity). Classifying cash by counter account makes the cash-flow statement
   work on imported books too, once their Kols are tagged.
4. **Onboarding**: a ready Iranian chart by activity type with account roles and a company wizard (roadmap C1–C3), and correct VAT
   seed data (ERPNext's wizard seeds a wrong 7% «Iran Tax»).
5. **Treasury completeness**:
   - cheque legal action, forfeiture, withdrawal from collection, agreement date, short/long duration;
   - guarantee instruments (promissory notes, guarantee cheques, bank guarantees);
   - cheque books, petty cash, unidentified deposits, a daily balance control;
   - multi-instrument receipts.
6. **A level-ordered balance report** (levels in any order: group, Kol, Moein, Tafsili groups, party, dimensions) and an account
   review drill screen.

**No removals are recommended.** §7 records where we differ from Rahkaran on purpose.

## 3. One plan

This document doesn't start a second roadmap. Approved items are folded into `tafsili_roadmap.md` §5 (the "Roadmap" column names
the slice), and into the AUDIT plan where they touch it.

Against the roadmap's minimum to run a company natively (A + B + C + D + I-core, then E):
- **Phase 1** (below) completes **C1–C3** (HK-A11; C4 is already built and C5 follows), the two missing statements, and the go-live controls that the register and year-end left open.
- **Roadmap D2/D3 and E** (Payment Entry jobs, invoice rows) stay as planned. HK-X1's invoice-level part and HK-T9 join E.
- **AUDIT step 12** (real tests) is the standard every item follows: synthetic companies built in the test, no live-company
  assumptions.
- **AUDIT step 14** (performance) gates HK-A1.

## 4. Findings

Columns: **We have** is checked against our code and ERPNext 16.55. **Roadmap** is the slice the item belongs to. **Depends** lists
items, fixes or owner decisions needed first.

### 4.1 Accounting and reports

| ID | Finding (Rahkaran) | We have | Action | Roadmap | Pri | Size | Depends |
|---|---|---|---|---|---|---|---|
| HK-A1 | **Level-ordered balance report.** One engine drives balance, books and comparative. The user adds levels in any order (group, Kol, Moein, each Tafsili type, party role) and can limit each level to chosen codes. Options: "turnover in all levels", 2/4/6/8 columns, quantity and currency columns. | The ledger shows a Tafsili across Moeins and the intersection as books. The trial balance has fixed levels and a Tafsili level with a remainder row. The person card shows one person across roles. | **add**: a new report on a shared query core, beside the two existing reports. Levels are account-tree levels, a Tafsili group (leaf in any layer column), party, cost center, project and dimensions. Rows are de-duplicated by the M-24 rule. No memorandum. Permission conditions (H-10). Currency columns from account-currency amounts; quantity waits for HK-A16. | J2 | P2 | L | AUDIT step 14 |
| HK-A2 | **Account review drill screen**: one screen walks group → Kol → Moein → Tafsili → currency → follow-up → lines. | Drill-through links from trial balance to ledger. | **add** | J1/J2 | P2 | M | HK-A1 |
| HK-A3 | **Account nature control.** Nature debit / credit / not important. Control none / warn / block, at Moein level or Moein × chosen DL. Contrary-nature report. At year end, an adjustment voucher moves contrary balances to a counter account set on the Moein; the next year opens with the reverse. A setting checks contrary balances before the closing. | ERPNext's `balance_must_be` sums the account's whole history on every GL row and can only refuse; we don't use it. No report and no adjustment step. | **add** (see §5) | J1 + H2 | P1 | M | — |
| HK-A4 | **Monthly period status**: not opened / open / closed per company × year × month; nobody posts in a period that isn't opened; allowed users per voucher type. | ERPNext Accounting Period; the register refuses Final years. AUDIT step 6 rejected mirroring register state into Accounting Period. | **add** to the register, checked in the same GL hook as the closed-year rule | T1 (register) | P2 | M | H-18 fix (AUDIT Q15) |
| HK-A5 | **Reviewer status** between temporary and final, with a two-pane review screen. | Temporary → Permanent **by date range** (`make_permanent(company, fiscal_year, up_to_date)`); Final per year. Rahkaran's irreversible "final by range" corresponds to our **Permanent**. | **improve**: a Reviewed status between Temporary and Permanent, reversible by the reviewer role. Making vouchers permanent can require it. | T1 | P2 | M | — |
| HK-A6 | **Posting sources per Moein**: only named modules may post (e.g. cash Moeins only from treasury). | None. Our cheque steps, year-end closing and openings are Journal Entries too, so the doctype alone can't tell sources apart. | **add**: a source marker (cheque link, voucher subtype, import batch, year-end link), with exemptions (exchange revaluation, payment reconciliation, Tafsili Correction, imports). ERPNext already blocks manual JEs on stock accounts. | — | P2 | M | — |
| HK-A7 | **Legal books and electronic books**: journal and ledger books from summary entries of locked vouchers, printed with page carry-forward; an electronic commercial books file (aggregated or detailed, Kol or Moein level); a social-security audit export. | Iranian ledger books, no page carry-forward. No e-books file. | **add**: one **legal-books run** per period (see §5). No new posting documents. | J3 | P1 | M + M | HK-A25; owner Q3; official spec (Q7) for the e-books file |
| HK-A9 | **Aging** by Moein, party role and Tafsili, with user-defined buckets and a provision % per bucket. | ERPNext aging covers parties only. | **add**: party accounts from Payment Ledger open items; Tafsili-only accounts FIFO until HK-A17; person layers only (decision 5); cheques included | J2 | P2 | M | owner Q5 |
| HK-A10 | **Iranian cash-flow statement** (Standard 2): operating, investing, financing, with gross investing and financing lines. | ERPNext's Cash Flow (by account type) with Jalali periods. | **add** (see §5) | J2 | P1 | L + S + S | — (HK-T1 refines it later) |
| HK-A11 | **Ready Iranian chart by activity type**, with account roles and a company wizard. Groups follow the statements, with current and non-current split at group level and group 9 for memorandum, counter and control accounts. Default Tafsili offers. | Roadmap C1–C3 not built. ERPNext reads chart templates only from its own folders. Its importer can't replace a chart after the wizard on a site with HRMS. The wizard seeds «Iran Tax» at 7%. | **add** (see §5) | C1 + C2 + C3 | P1 | L + M + M | — |
| HK-A12 | **Closing templates**: which temporary Moeins close into which counter account; allowed during the year. | Year-end closes all income and expense into P&L summary and retained earnings. | **improve** | H2 | P3 | M | HK-A13 |
| HK-A13 | **Year-end completion**: a fixed step order, each step deletable only in reverse; nothing posted after the closing; memorandum carried. | Three steps with tie-outs and reversal. Refuses stock and ERPNext Assets. Memorandum is not carried. The run doesn't make the year Final. | **improve** (see §5) | H2 | P1 | M | HK-A3, HK-A25 |
| HK-A14 | **Comparative report**: periods side by side, simple or analytical, cumulative. | ERPNext statements with periodic columns. | **add** on HK-A1's core | J2 | P3 | S | HK-A1 |
| HK-A15 | **Debit and credit notices** (balance-confirmation letters) built from voucher lines; issued, sent, cancelled; lines locked while cited. | None. | **add** | J2 | P3 | M | — |
| HK-A16 | **Follow-up and quantity per line** (number and date; quantity), optional per Moein. | None. Follow-up can be a Tafsili group today. | **improve**: fields on JE Account, GL Entry and the memorandum ledger, switched on per account | — | P3 | M | — |
| HK-A17 | **Open-item analysis** of one Tafsili within a Moein (automatic and prorated matching). | Payment Reconciliation for parties only. | **add** | J2 | P3 | L | — |
| HK-A18 | **Entry aids**: balance-amount button, account-balance panel, standard descriptions per Moein, copy, Excel import. | ERPNext form plus Tafsili columns. | **improve** | track T3 (fast entry) | P2 | M | — |
| HK-A19 | **Sub-number** with a uniqueness level; numbering level company or branch. | Register, daily and reference numbers. | **improve** | T1 | P3 | S | — |
| HK-A20 | **Deleted-voucher list.** | Cancelled vouchers keep their number; the register check lists missing vouchers; ERPNext's Deleted Document holds the content. | **improve**: show "deleted by, when" in the register check | T1 | P3 | S (small) | — |
| HK-A21 | **Financial-analysis dashboard**: P&L buckets mapped to accounts, monthly margins. | ERPNext charts. | **improve** using our account categories | J4 | P3 | M | — |
| HK-A22 | **Holding tools**: shared chart and parties with company extension, group year, group trial balance, inter-company matching, elimination worksheets. | ERPNext's consolidated statements, consolidated trial balance and inter-company JEs; our Standard 39 consolidation hook; the name-harmonization workbook. | **add** later, own design starting from these | K | P3 | XL | owner Q9 |
| HK-A24 | **Statement of changes in equity** (one of Standard 1's basic statements). Not in Rahkaran's licensed modules; found missing in our review. | P&L design leaves it to a separate design. Comparative Restatement and Share Capital Movement exist. | **add** (see §5) | J2 | P1 | M | — |
| HK-A25 | **Locked range.** Rahkaran forbids new vouchers inside a finalized range and after the closing. | The register design decided back-dated postings into a Permanent period need the changer role; never built. Today any user can post there, and postings after the closing still land in the old year. | **add** (see §5) | T1 | P1 | M | owner Q2 |

### 4.2 Treasury

| ID | Finding (Rahkaran) | We have | Action | Roadmap | Pri | Size | Depends |
|---|---|---|---|---|---|---|---|
| HK-T1 | **Receipt/payment reasons** (بابت) tagged with cash-flow activity and operation; a standard set seeded. | None. | **add**: seeded in our own words from the cash-flow captions; on Payment Entry, JE bank/cash rows and Cheque; overrides HK-A10's account classification per row: a reason carries a cash-flow line and fills the per-row field, which stays editable | I-rest | P2 | M | HK-A10 |
| HK-T2a | **Cheque lifecycle completion.** | In hand, in collection, collected, returned, endorsed, given back, issued, cleared, cancelled; every step posts one voucher; four role accounts. | **improve** (see §5); first item of phase 2; **live 2026-12-28** | I-core | P1 | M | — |
| HK-T3 | **Guarantee instruments**: promissory notes (received and issued, note books with a ceiling), guarantee cheques and notes, bank guarantees with fees and margin. | None. ERPNext has a Bank Guarantee doctype that posts nothing. | **add**: guarantees post to the memorandum ledger, never the GL, until claimed. Bank Guarantee is reused (memorandum on submit, margin and fees to the GL). A second first-step route beside the Payment Entry. | I-rest | P2 | M | HK-T10 |
| HK-T4 | **Cheque books**: series, first and last leaf, blank leaves. | None. | **add** | I-rest | P2 | S | — |
| HK-T5 | **Petty cash** per custodian with statements and settlement. | None. HRMS has Employee Advance and Expense Claim. | **evaluate HRMS first**; build only the gaps (custodian who isn't an employee, ceiling) | I-rest / F | P2 | M | — |
| HK-T6 | **Unidentified deposits**, cleared before year end. | None. | **add** on ERPNext Bank Transaction (unallocated) and a clearing account; year-end check | I-rest | P2 | S | HK-A13 |
| HK-T7 | **Transfers** through an in-transit clearing account. | ERPNext internal transfer (one step). | **improve**; year-end check | I-rest | P3 | M | HK-A13 |
| HK-T8 | **Daily balance control** on bank, cash desk, petty cash. | None. | **add**, per (account, bank leaf); a back-dated posting checks every later day | I-rest | P2 | S | — |
| HK-T9 | **Multi-instrument receipt/payment** from templates (which fields show or are required; effect on bank, cash desk, petty cash). | Payment Entry plus Cheque. | **improve** after the summary-posting decision | I-core/E | P2 | L | owner Q4 |
| HK-T10 | **Account mapping by role**, optionally by parameters (party role, bank, term, nature). | Cheque Settings: four role accounts per company. | **improve**; covers the new steps of HK-T2a, T3, T5, T6 | I-core | P2 | M | — |
| HK-T11 | **Treasury review and liquidity dashboard.** | Cheque statement, cash forecast, calendar. | **improve** | J2 | P3 | M | — |
| HK-T12 | **Bank reconciliation** with statement import and matching. | ERPNext Bank Statement Import (Excel mapping), Bank Transaction rules, Reconciliation Tool. | **improve**: Jalali dates and Persian digits in imported statements; Tafsili on created vouchers | D2 | P3 | M | — |
| HK-T13 | **Sayad registry inquiry.** | Out of scope (roadmap decision 8). | no action (§7) | — | — | — | — |

### 4.3 Tax

| ID | Finding (Rahkaran) | We have | Action | Roadmap | Pri | Size | Depends |
|---|---|---|---|---|---|---|---|
| HK-X1 | **VAT data**: goods/service tax groups from the VAT law; party tax groups; dated rates by goods group × party group × sale/purchase × domestic/foreign; non-recoverable input. | ERPNext already has the model: Item Tax rows (template, tax category, valid from) on Item and Item Group; Tax Category on parties; Tax Rule; non-recoverable VAT as an expense tax row. Only a wrong 7% seed. | **configure and seed**. The seed (goods groups, party categories, templates per sale/purchase × domestic/foreign, completeness check) ships with HK-A11's wizard. Invoice-level behaviour goes with roadmap E. | C3 + E | P1 (seed) / P2 | S–M | HK-A11 |
| HK-X2 | **Moadian identity**: goods/service ID on every item; seller identity on the company; buyer identity incl. foreign nationals. | Party identity on Customer, Supplier, Employee, Shareholder only. | **add**: ID on Item and Item Group (default for the group); economic code, national ID and memory ID on Company; the foreign national's comprehensive code (کد فراگیر) on parties | T2 + E | P2 | S | — |
| HK-X3 | **Withholding and Moadian submission** (not seen in the licensed modules). | None. ERPNext Tax Withholding Category (rates, accounts, thresholds). | **research**: needs the official specifications; withholding starts from Tax Withholding Category and depends on roadmap E1 | E1 | P2 | L | official specs (Q7) |

### 4.4 Tafsili

| ID | Finding (Rahkaran) | We have | Action | Roadmap | Pri | Size | Depends |
|---|---|---|---|---|---|---|---|
| HK-D1 | **Every Tafsili is a master record, created with the master.** | Connections by dialogs; automatic creation planned as opt-in (B7, decision 15 "to confirm"). | **improve**: a per-group "create a leaf when the master is created" switch, off by default | B7 | P2 | M | owner Q6 |
| HK-D2 | Tafsili types for **branch, cash desk, petty cash**. | ERPNext's Branch exists but isn't in the registry; cash desk and petty-cash masters don't exist. | **add** Branch to the registry now; cash desk and petty cash with HK-T5 | B1 | P2 | S | — |
| HK-D3 | "At least one of these optional Tafsili" per Moein. | A layer that accepts several groups gives "one of these". | no action | — | — | — | — |
| HK-D4 | **Splitting one line's amount over several Tafsili** (cost centers, projects, persons). | Cost Center Allocation is a standing percentage by cost center only, and an allocated voucher's cancel leaves wrong Tafsili balances (AUDIT M-16(b), open). A cheque's first step has one party. | **improve** with HK-T9 (a multi-row voucher carries the split); M-16(b) first | — | P2 | M | HK-T9, M-16(b) |

### 4.5 Themes and UI (theme session)

| ID | Finding (Rahkaran) | Action | Pri | Size |
|---|---|---|---|---|
| HK-U1 | Voucher form: lines show their Tafsili as "type: code" with a mark for mandatory layers; a side panel with totals and the selected line's account balance. | **improve** | P3 | M |
| HK-U2 | Home page with a Jalali calendar, personal notes, favourite and recent pages. | **improve** (roadmap J4 Iranian workspaces) | P3 | S |
| HK-U3 | Report filter forms: level builder and drill tabs. | with HK-A1 / HK-A2 | — | — |
| HK-U4 | Settings as one searchable tree per module. | no action | — | — |

### 4.6 HR and payroll (agreed with the payroll session and approved by the owner, 2026-12-15)

The payroll session owns the HR and payroll design (`docs/hr_payroll_design.md`, app `iranian_erpnext_hr`). On the owner's request
the two sessions compared plans on 2026-12-15 and agreed what follows. Rahkaran is one reference: where the payroll design is
stronger (segments within a month, recalculation both ways, month locks, an explanation for every rial, payment in parts,
provisions, leave and attendance), it stays as it is. The owner **approved everything below on 2026-12-15**, on both sides; when
each item is built is still open, and nothing is built before the owner says when. The payroll session's side is §15.4 of its
design (with a new D20 and additions to D4 and D6).

| ID | Finding (Rahkaran) | Agreed | Pri |
|---|---|---|---|
| HK-H1 | Employee tax groups by region and statutory exemption kinds, with combination rules. | A dated tax group and a list of exemption kinds on the employee's tax status. Rates and combination rules are parameter-set values, all marked S. The kinds seen in Rahkaran's labels are a checklist for the tax specialist, not evidence (new D20). | P1 |
| HK-H2 | Insurance file kinds (current, overdue to this year, overdue to earlier years), commission rate (پورسانتاژ), one file per overdue month. | Explicit list kinds that extend the supplementary lists; one file per overdue month as an option; the commission on the contract row. Layouts wait for D7; whether overdue months are insured like the main list is D6. | P1 |
| HK-H3 | Comprehensive code for foreign nationals. | Defined once in `party_identity` (on Employee too) with HK-X2, by this plan; the payroll lists read it. | P2 |
| HK-H4 | Cost spread by dated lists of cost centres or projects. | An optional dated split per employee over cost centres or projects; the site stays the default. | P2 |
| HK-H5 | Per-employee calculation status. | The month keeps moving as a whole, on purpose. A "held / checked" mark per slip in the variance review, with no change of state. | P3 |
| HK-H6 | Loans: cap, interest, placement of the extra instalment, status chain. | A cap per loan type, a status chain and the placement of the remainder. Interest only as an optional policy item; a cheap employer loan as a benefit in kind goes to D20. | P3 |
| HK-H7 | Orders from templates with a two-step approval; status after issue. | Two-step approval through Frappe Workflow (configuration, per company). New order kinds Suspension and Return, with no pay while suspended; their insurance effect joins D6. | P3 |
| HK-H8 | Bank-file layouts defined by the user. | A declarative layout document (columns, separator, widths, encoding, date style) instead of coded exporters. | P3 |
| HK-H9 | Prior work history with insurance days; severance history. | Service in the **group's own companies**, with whether severance was settled at each move; whether a group carries service joins D4. Outside history is an HR record only. | P2 |
| HK-H10 | Free-dimension pay review. | A pivot report over the calculation lines (person, site, cost centre, project, item, month, belongs-to month). | P3 |
| HK-H11 | User-defined factor catalogue and formula builder. | **Joint recommendation: keep the fixed engine** (legal values in dated parameter sets, an explanation for every rial, golden cases). Company items stay "amount given"; two optional rule kinds if the owner wants more: a percentage of a named base, and an amount per covered person, each with a minimum and maximum. Owner Q11. | — |
| HK-H12 | SSO job code on each list row. | A code on the designation or job class, from the SSO's job list (P1, with D7). A versioned organisation tree is P3. | P1 |
| HK-H13 | Eid run options (increase, decrease or replace the days); severance rate. | An override of the days per person with a reason on the settlement's Eid line; a severance rate above 1 only if D4 allows it. | P3 |
| HK-H14 | Payroll voucher lines carry the SSO workshop. | If a company gives its SSO payable account an "insurance workshop" Tafsili layer, the posting fills it, as for the person layer; no layer is required. | P3 |

Not taken over: organisation types beyond the SSO workshop and the tax office (health, pension and supplementary insurance are
deduction types with a payee), and the AI anomaly check (the rule-based variance review stays).

#### 4.6.1 Shared interfaces (agreed)

| ID | Interface | Side | Pri |
|---|---|---|---|
| HK-P1 | **Locked range.** Every payroll document that posts (posting, payment, remittance, provision, settlement, and their cancels) takes a reason, used only when `register.lock.why_locked` says the date is locked. With `status.may_change()` and a reason, payroll sets `frappe.flags.register_reason` around submit or cancel, as "Submit with a Reason" does. The date is never moved. The Payroll Month shows the lock and warns when inputs are approved. No exemption for payroll. | payroll | P1 |
| HK-P2 | **Year-end hook** `rahparvaz_year_end_checks`: dotted paths in any app's hooks, each called as `check(doc)` with the Year End Closing and returning problem strings, shown with the app's title and refusing the step. Payroll's check (`iranian_erpnext_hr.year_end.year_end_problems`) reports months of the fiscal year not Posted, provisions due at the year end not posted, and settlements of the year in draft. It runs before every step, so it holds before the **temporary closing**: a provision after that would miss the P&L closing, so a late provision means "Undo the Last Step", not a reasoned posting. | this plan (hook), payroll (checks) | P1 |
| HK-P3 | **Nature warnings in a dry run.** If a voucher carries `flags.rahparvaz_nature_warnings = []` before submit, Warn rows go into that list instead of a popup; Block still refuses. Payroll's dry run lists them with its other problems. `accounting.nature.contrary_rows` already exists. | this plan | P2 |
| HK-P4 | **Chart roles for payroll** (with HK-A11): wages expense, employer insurance expense, wages payable, net rounding, SSO payable, salary-tax payable, employee advances, employee loans, savings fund payable, and expense and liability for each of the Eid, severance and leave-pay provisions. Payroll Company Settings offers "make the default Payroll Account Set from the chart's roles". | this plan (roles), payroll (the offer) | P2 |
| HK-P5 | **Personnel Tafsili**: one mechanism in `rahparvaz.tafsili` (HK-D1), called from payroll's hire step; until decision B7 the hire step makes a manual offer. | this plan | P2 |
| HK-P6 | **Exporters and official files**: one convention for both apps (a registry of formats by name and version, the format chosen on the document being filed, golden files, the snapshot separate from the writer). Payroll goes first with the bank layout (HK-H8); the e-books file of HK-A7 follows it. One request to the owner for every format (Q7). | both | P1 |
| HK-P7 | **Contracting**: payroll's Insurance Contract Row links to the future contract document of HK-N5 and keeps no copy. | both, later | P2 |

Settled without work: wages payable never goes on the year-end clearing list; payroll vouchers enter the legal books like any other
once Permanent; guarantees recorded as memorandum entries are carried by the year end. The routine order for both teams: payroll
months are Posted before accounting makes the month Permanent, and the yearly provision and settlements are posted before the
year-end temporary closing.

### 4.7 Imports

| ID | Finding | Action | Roadmap | Pri | Size |
|---|---|---|---|---|---|
| HK-I1 | Rahkaran's data model:<br>• Moein codes are group + Kol + Moein;<br>• Tafsili codes are global, with a number block per type (length is a site setting), and every Tafsili belongs to a master type;<br>• voucher statuses note, temporary, reviewed, final;<br>• official, daily, reference and sub numbers;<br>• system voucher types (opening, closing, closing temporary accounts, start- and end-of-year nature adjustment, FX revaluation, reporting-currency translation and rounding, inventory, treasury, sales, HR, procurement). | **improve** the Rahkaran importers into one generic adapter of roadmap C4 (and AUDIT Q9):<br>• source = Rahkaran's books export (Kol → Moein → Tafsili, every line);<br>• Tafsili types map to our groups;<br>• voucher types map to document kinds;<br>• statuses map note → draft, temporary → Temporary, reviewed → Reviewed (if HK-A5) else Temporary, final → **Permanent**;<br>• reference and sub numbers are kept;<br>• nature-adjustment and closing vouchers are recognised.<br>The PDF decoder stays a one-off. | C4 | P2 | M |
| HK-I2 | The electronic commercial books file carries only Kol or Moein, no Tafsili. | research only; low onboarding value | C4 | P3 | S |

### 4.8 Statutory outputs neither Rahkaran (as licensed) nor the plan covered

| ID | Item | Action | Pri | Size |
|---|---|---|---|---|
| HK-N1 | Seasonal transactions list: check what the obligation is now that Moadian exists. | research | P3 | S |
| HK-N2 | VAT return support: VAT accounts in the ledger against Moadian data. | research | P3 | M |
| HK-N3 | Corporate tax return: account categories mapped to the return's statement rows. | research, then add | P3 | M |
| HK-N4 | Fixed assets with the tax depreciation table (Article 149), and year-end support for ERPNext Assets. | design (roadmap G4/H) | P2 | L |
| HK-N5 | Contracting (Standard 9 long-term contracts): Article 104 withholding, the client's 5% insurance deposit, performance retention, advance recovery, progress statements. No session owns it today (the HR design leaves it out). | design | P2 | L |

### 4.9 Stock

ERPNext covers moving average and FIFO costing, Stock Reconciliation, the stock freeze date and days (comparable to Rahkaran's
back-dating limit), and item tax. Rahkaran's extras are configurable warehouse document templates, three state tracks (document,
pricing, accounting), costing as a separate run, and multi-round stocktaking. They matter only once a company runs stock.

| ID | Item | Action | Roadmap | Pri | Size |
|---|---|---|---|---|---|
| HK-S1 | Stock in our year-end tool (close by quantity and value; today refused). | add before a stock company closes | G/H | P3 | M |
| HK-S2 | Tafsili on stock postings (item, warehouse from the stock ledger). | as planned | G1–G2 | P3 | L |

## 5. Phase-1 item designs and acceptance (and HK-T2a, first in phase 2)

Every acceptance test is an integration test on a synthetic company built in the test (AUDIT step 12). Every new GL report also has
a User Permission case (H-10). The existing reconciliation suites stay green.

**HK-A25 Locked range (M).**
- **Design:**
  - **A stored lock date.** A "permanent through" date per company × fiscal year. Making vouchers permanent writes it and only moves
    it forward. It moves back only by the changer role with a reason, written to the trail. (Today `make_permanent` only logs the
    date, and deriving it from the last permanent voucher fails when the range ends on empty days.)
  - **Scope.** New postings and amendments dated on or before the lock date, and postings dated inside a year once its closing voucher
    exists. Cancels and reposts of Permanent vouchers are already guarded by the changer role and a reason, and that stays as it is.
    After Final, the closed-year rule already refuses everything, so this rule covers the window between the closing and Final (a
    year-end run stopped halfway).
  - **Who.** Refused, or allowed with the changer role and a reason (owner's choice, Q2). The check sits in the same GL hook as the
    closed-year rule, so Journal Entry, Payment Entry and cheque steps are all covered.
  - **Imports.** Data Import is **no longer exempt from the two date rules** (this one and the closed-year rule). Data Import runs
    as a background job, so the reason is a field of ours on Data Import, filled before the import starts by a user with the role.
    The register's shared exemption list (`SYSTEM_FLAGS`) stays as it is for its other guards. Patch, migrate, install and the setup
    wizard stay exempt. Our history loaders load before locking.
  - **Year-end exemption.** Only what a Year End Closing run itself creates or deletes is exempt, through a marker the tool sets
    around its own steps. The year-end documents are ordinary Journal Entry types: 'Closing Entry' and 'Account Closing Entry' are
    limited to managers (AUDIT M-9), but 'Opening Entry' isn't. Exempting by kind would let a manual entry through.
  - **Memorandum.** A memorandum entry dated inside a locked range follows the same rule, enforced in the memorandum posting path,
    because memorandum rows never reach the GL hook (owner Q2).
- **Done when:**
  - a posting or amendment dated inside the range is refused without the role and accepted with role and reason (trail written),
    through Journal Entry, Payment Entry, a cheque step and Data Import;
  - a posting into a year whose closing exists is refused, while the year-end tool's own steps pass;
  - a manual 'Closing Entry' or 'Opening Entry' dated in a locked range is refused, even for a manager without the changer role;
  - a Data Import into a locked range runs only with the reason field filled by a user with the role;
  - the lock date never moves back without a reason;
  - the existing cancel and repost tests stay green and aren't duplicated.

**HK-A3 Account nature control (M).**
- **Design:**
  - Three fields of our own on Account: nature (debit / credit / not important), control (none / warn / block) and level (Moein, or
    Moein × a chosen Tafsili group). Inherited Kol → Moein with an own-override, like the classification.
  - **The balance checked:** the account's (or account × leaf's) balance after the posting, as of the latest posted date in the
    year: one aggregate on indexed columns, not ERPNext's full-history sum. Contrary balances on earlier days show in the report.
  - **Exemptions:**
    - system context and imports, because real history holds contrary balances such as an overpaid customer;
    - the year-end steps, whose purpose is to move contrary balances;
    - cancels, which only warn: the register already guards Permanent cancels, and refusing a cancel traps the user.
  - **Warn** shows a message in the desk. In background jobs and imports, the contrary-nature report is the record.
  - **A row without the chosen group's leaf** is checked at Moein level.
  - A contrary-nature report at both levels, by end of period or by day (roadmap J1).
  - A year-end adjustment step per account × party × Tafsili tuple. It delinks Payment Ledger Entries as the closing does, needs a
    counter account that accepts the party, skips memorandum, and is reversed by the next year's opening.
- **Done when:**
  - a customer with a credit balance under a debit Moein shows at Moein × leaf level and not at Moein level;
  - warn posts with a message, and block refuses;
  - the year-end step moves only contrary balances per tuple, and the opening reverses it;
  - receivable and payable reports and aging are unchanged;
  - deleting steps out of order is refused.

**HK-A13 Year-end completion (M).**
- **Design:**
  - Step order: close temporary → end-of-year nature adjustment → closing → opening → start-of-year adjustment. Each step is
    deletable only in reverse order.
  - Nothing is posted after the closing (HK-A25).
  - Memorandum balances are carried in the memorandum ledger.
  - The register makes the year Final at the end of the run.
  - Configurable clearing checks (unidentified deposits, open transfers) run before any step.
  - The stock and ERPNext Asset refusals stay, with the plan in HK-S1 and HK-N4.
- **Done when:**
  - memorandum balances carry over and tie out;
  - the year is Final after the run;
  - an open clearing balance stops the close and names the account;
  - reversal restores every state.

**HK-A7 Legal-books run (M, plus M for the file).**
- **Design:**
  - A stored run per period: which vouchers (locked only, in register order), their summary lines per Kol and day or period, and the
    page numbers, fixed once printed.
  - The journal and general-ledger prints carry page carry-forward.
  - The social-security audit export: journal and trial balance for a period.
  - The electronic commercial books file follows the official specification when we have it (Q7).
  - Memorandum rows in or out: owner, Q3.
- **Done when:**
  - only locked vouchers are included, in register order;
  - each page's carried-forward totals equal the next page's opening;
  - a reprint gives the same page numbers;
  - total debit = total credit = the trial balance's turnover;
  - the e-books file matches the official sample once we have the specification.

**HK-A10 Iranian cash-flow statement (L, plus S for tagging existing charts, plus S for the per-row override).**
- **Design:**
  - **Classification:** every cash and bank movement is classified by its counter rows' accounts. A cash-flow activity and caption
    sit on Account, inherited Kol → Moein with an own-override, and are shipped by HK-A11.
  - **Split rule.** Per voucher, the net cash movement is split over the non-cash rows on the side **opposite** to it, in proportion
    to their amounts. Non-cash rows on the same side as the cash row (a bank fee, for example) take no share. Cash rows on both sides
    net out, which is also how transfers between cash accounts drop out.
  - **Look-through accounts.** An account can be marked "clearing: look through": the cheque role accounts, and later the
    unidentified-deposit and in-transit accounts. A cheque's cash moves against a cheque account when it is collected or cleared, so
    it is classified by the cheque's first step: that step's per-row override if set, otherwise its counter (the Payment Entry's
    party account), or the reason once HK-T1 exists. A cheque received for an asset sale then lands in investing, not operating.
  - **Exchange-rate effect.** The effect of exchange-rate changes on cash has its own reconciling line, outside the three activities,
    fed by the Exchange Rate Revaluation document kind.
  - **Per-row override (S).** A small "cash-flow line" field on Journal Entry Account and Payment Entry covers cases the account
    can't tell. Example: paying a supplier for an asset bought on credit goes through the payable, which would otherwise land in
    operating. It isn't the reason catalogue; HK-T1 takes over later.
  - **Tagging existing charts (S).** The Account Classification Review lists Kols and Moeins without a cash-flow activity. Tagging the
    Kols is enough, because the Moeins inherit.
  - An "unclassified" line keeps the statement tied to the change in cash.
  - Gross investing and financing lines: assets bought and sold, loans received and repaid, dividends, interest, income tax paid.
  - Built on ERPNext's Financial Report Template engine like our P&L layouts, with closing documents left out and memorandum never
    included.
- **Refined when building (2026-12-15):**
  - **Its own report, as for HK-A24.** The split rule works per voucher, which the template engine's account filters cannot
    express. So the statement is a report of its own with the model statement's captions, using the same ledger rules: opening,
    closing and account-closing documents are not cash flows, a closing document counts in the cash balances from the next
    opening on, memorandum never included. Captions can be renamed through the profile's labels, as on the other statements.
  - **Cash** is the ledger accounts of account type Cash or Bank.
  - **A cash-flow item on Account** (one field, inherited Kol → Moein with its own "own" tick, separate from the category's, so a
    Moein with its own category still follows its Kol's item). Each item belongs to one activity and gives a receipts caption and
    a payments caption, chosen by the direction of the cash; operations and income tax show one net line each. Items: operations,
    income tax; property, plant and equipment, assets held for sale, intangible assets, investment property, long-term
    investments, short-term investments, loans granted, dividends received, interest and other investment income received;
    share capital, share premium, treasury shares, borrowings, interest paid, lease liabilities, dividends paid.
  - **"Look through" is a tick on Account**, inherited the same way. A cash row against a look-through account that names a
    cheque is classified by the cheque's first step: that Payment Entry's override, otherwise its party account. A look-through
    row with no cheque uses the account's own item, otherwise it is unclassified.
  - **The per-row override** is the same item field on Journal Entry Account and on Payment Entry.
  - **Exchange-rate effect:** the cash rows of Exchange Rate Revaluation and Exchange Gain Or Loss journal entries.
  - **Unclassified** is what is left of the change in cash, so the statement always ties; the statement names the accounts that
    caused it. The line shows only when it is not zero, and the exchange-rate line likewise.
  - **Tagging existing charts** is the Cash Flow view of the Account Classification Review, at the Kol or Moein level, with a bulk
    "assign" of the item.
- **Done when:**
  - operating, investing and financing postings, through JE and Payment Entry, land on their lines;
  - net change plus the exchange-rate line = the change in cash on the Statement of Financial Position;
  - bank-to-bank transfers are excluded;
  - a cheque received for an asset sale lands in investing after it is collected, and a first-step override is honoured at collection;
  - a revaluation of a foreign bank account changes cash without touching any activity;
  - a per-row override moves that row to the chosen line;
  - closing documents are excluded;
  - the unclassified line is shown, and is zero when every account is tagged;
  - on an imported chart, after its Kols are tagged, the unclassified line is zero.

**HK-A24 Statement of changes in equity (M).**
- **Design:** columns are the equity components (capital, premium, reserves, retained earnings, revaluation, treasury shares). Rows:
  opening, restatement (Comparative Restatement), profit, other comprehensive income, capital movements (Share Capital Movement),
  dividends, transfers, closing.
- **Refined when building (2026-12-15):**
  - **Its own report, with the template engine's ledger rules.** The template engine gives one value per line and period; this
    statement is a grid of movements by component. So it is a report of its own that uses the same rules as the other
    statements: the document kinds, closing documents deferred to the next opening as on the Statement of Financial Position,
    memorandum never included.
  - **Components are account categories.** Seven Equity categories join the shipped list: capital, capital increase in progress,
    share premium, treasury shares, legal reserve, other reserves, retained earnings. The existing other-comprehensive-income
    categories (revaluation surplus and the rest) are components of their own. Kol → Moein inheritance applies as for every
    category. An equity account without a category goes to an "unclassified" column, and the statement says so.
  - **Retained earnings include the books' profit.** The retained-earnings column adds every year's income and expense to the
    retained-earnings accounts, leaving out the documents that close income and expense. A closed and an unclosed year therefore
    show the same figures.
  - **Rows from the movements.** Each equity movement of a year is placed by its voucher, in this order: the correction entry of
    a Comparative Restatement goes to the restatement row; a voucher named by a Share Capital Movement goes to capital increase
    (an issue or a bonus issue) or to treasury shares; capital credited from other equity (capital increase in progress
    registered, reserves or retained earnings capitalised) is a capital increase, as on the model statement; any other voucher
    with only equity rows is a transfer between components; a row on an other-comprehensive-income account is other
    comprehensive income; equity credited against other accounts on capital, capital increase in progress or share premium is a
    capital increase, and the treasury-shares component against other accounts is treasury shares; a debit to equity against
    liabilities only is dividends; anything else goes to "other changes", and the statement names those vouchers. "Other
    changes" also takes what is left, so the statement always ties.
  - **Restatement.** A Comparative Restatement of the comparative year adds its lines to that year's profit row. The rest of its
    correction entry's equity effect restates the comparative year's opening. The correction entry then drops out of the current
    year, so the current year's closing is still the books'.
  - Columns with nothing in them are left out; amounts in the profile's unit, with the closing row the sum of the rounded rows.
- **Done when:** it ties to the equity accounts' opening and closing balances, and restatement rows show. Also:
  - every column's opening plus its movements equals its closing, and the retained-earnings closing equals the Statement of
    Financial Position's equity including the period's profit;
  - a year closed with the year-end tool shows the same figures as one left open;
  - profit, OCI, a capital issue, treasury shares, dividends and a transfer to the legal reserve each land on their row;
  - a restatement moves the comparative profit and the comparative opening, and leaves the current closing unchanged.

**HK-A11 Chart template, account roles, company wizard (L + M + M), with the HK-X1 seed.**
- **Design:**
  - **Delivery route.** Our templates appear in ERPNext's own setup wizard and Company form, no importer runs after the wizard, and
    nothing of ERPNext's is wrapped at runtime:
    - **List and preview:** two `override_whitelisted_methods` entries. `get_charts_for_country` returns our templates for Iran;
      `get_coa` shows our tree for our names and ERPNext's otherwise.
    - **Creation, step 1:** our Company `after_insert` hook sets ERPNext's own `ignore_chart_of_accounts` flag when the chosen chart
      is ours, keeping its previous value. ERPNext then creates no chart, no warehouses, no «Iran Tax» rows, no «VAT» account and no
      default accounts. HRMS creates no «Expense Claims» ledger and no HR defaults. The cost center and departments are still
      created.
    - **Creation, step 2:** our Company `on_update` hook runs after ERPNext's controller and HRMS's hooks. It acts only on the insert
      it flagged (a flag on that document), restores ERPNext's flag in a `finally`, then:
      - builds the chart with `create_charts(company, custom_chart=tree)` (the public parameter ERPNext's own importer uses);
      - **sets our own fields in a second pass by account number.** `create_charts` sets only a fixed list of fields (it carries
        `account_category`, but not nature, cash-flow activity, the memorandum flag or the classification). So every template has
        unique account numbers, and leaves account currency empty so the company currency applies;
      - creates the default warehouses;
      - sets the company defaults and HR defaults from the account roles (C2);
      - **calls ERPNext's `set_default_accounts` and `set_mode_of_payment_account`**, which the flag skipped. Without the second, the
        Cash mode of payment has no account for the company;
      - points the Expense Claim rows at the template's Moein;
      - adds the HK-X1 seed.
    - **Creating from an existing company** (the natural route for a group's child companies) goes through the same two hooks
      when the source company was built from one of our templates or the new company's country is Iran; other countries keep
      ERPNext's own flow.
      Without them, ERPNext's copy carries only nine account fields, dropping the category and all of ours. It also brings back the
      7% rows and L-19. The hooks copy the chart with every field by account number.
    - **The same hooks serve the wizard and the Company form**, because the wizard runs in the request.
    - **A contract test** fails with a clear message after an upgrade if any of these change:
      - Company `on_update` still gates the chart, warehouses, taxes and default accounts on the flag, and both HRMS hooks honour it;
      - `create_charts` still takes `custom_chart`, with the field list we rely on;
      - the existing-company copy reads the fields we expect;
      - the two whitelisted methods keep their signatures.
    - **ERPNext's own charts:** for country Iran, the list offers our templates first and ERPNext's after them (owner's Q10
      answer, 2026-12-15: "Keep ERPNext's too for now. We'll later revise this."). Choosing an ERPNext chart runs ERPNext's own
      flow unchanged, 7% rows and L-19 included; offering only ours, or cleaning up after an ERPNext chart, stays open for that
      revision. Other countries are unchanged.
    - **Further fallbacks:** a template company with ERPNext's "existing company" option.
  - Templates per activity type are written from the public Audit Organization model. Rahkaran's sample file is not used.
  - **Each account ships with:** root type, account type, category, nature (HK-A3), cash-flow activity (HK-A10), and the memorandum
    flag on group 9. Tafsili layer **offers** are never applied by default.
  - **Account roles (C2)** map any chart to ERPNext's company defaults and account types, with a readiness check.
  - **The wizard (C3)** sets the Jalali fiscal year and cost centers. Through the creation hook above, it also sets the Expense Claim
    rows, so L-19 can't happen, and the HK-X1 VAT setup replaces the 7% «Iran Tax» seed. The readiness check requires a Bank-type
    group, since the wizard's bank account is skipped silently without one.
- **Done when:**
  - a blank company on a fresh site with HRMS reaches its first invoice, payment and cheque with no account repair, with the Tafsili
    completion engine active and no layer applied;
  - the first cheque passes the cheque Tafsili without setup beyond the wizard; if it needs a group the wizard didn't create, the test
    fails naming the group, not with an engine error;
  - the Account Classification Review is empty;
  - group 9 is memorandum;
  - there is no «Expense Claims», «VAT» or «Duties and Taxes» account outside the template, and no «Iran Tax» Sales, Purchase or Item
    Tax Template;
  - payroll payable and employee advance defaults are set from the roles;
  - the wizard's bank account lands in the template's Bank group;
  - a second Company created in the same request with an ERPNext chart (another country) still gets its chart, because the flag was
    restored;
  - every account carries the template's nature, cash-flow activity, memorandum flag and classification;
  - the Cash mode of payment has the company's cash account;
  - a company created from an existing one has the same chart with all our fields, no 7% rows and no «Expense Claims» ledger.
- **Refined when building (2026-12-15), first part:**
  - **Where:** `rahparvaz/accounting/charts/`: the templates as JSON in `templates/`, the loader and its checks in `__init__.py`,
    the list, preview and creation hooks in `setup.py`.
  - **Templates:** `base.json` holds what all of them share and is never offered. Four activity templates extend it by account
    number (`change`, `add`, `remove`): بازرگانی (trading), خدماتی (services), تولیدی (manufacturing), پیمانکاری (contracting).
    The groups follow the revised Standard 1 statements, non-current before current: 1 non-current assets, 2 current assets,
    3 equity, 4 non-current liabilities, 5 current liabilities, 6 income, 7 cost of operating revenue, 8 expenses, 9 memorandum
    (901/902 the accounts, 951/952 their contras). Kols have three digits, Moeins five.
  - **Values are inherited down the template** as on a real chart. The second pass stores every account's values and its "own"
    ticks exactly as the account hooks would have stored them, so editing a Kol later behaves as on any other chart.
  - **Bank:** one Bank-type group (حساب‌های جاری بانکی), because ERPNext's wizard puts its bank account under whichever Bank-type
    group it finds first.
  - **Roles** are of four kinds: a Company default field (ERPNext's, and HRMS's payroll payable and employee advance), a row of
    Cheque Settings, the account of every Expense Claim Type, and a role kept on the account itself (new field «نقش حساب») for
    what ERPNext has no field for: the year-end accounts, VAT, and the payroll roles of HK-P4. A kept role belongs to one ledger
    per company. Every template carries every role; a test checks it.
  - **HRMS's Company hooks run before ours on some sites and after on others** (the order of the installed apps decides it; on
    rahparvaz.localhost rahparvaz comes before hrms). The design therefore doesn't depend on the order: before ours, HRMS sees
    ERPNext's flag and skips; after ours, it finds its two accounts set and every Expense Claim Type with its row, and does
    nothing. ERPNext's and HRMS's country fixtures (salary components) are installed by our step, since the flag stops them;
    ERPNext's tax seed is not.
  - **ERPNext's charts for Iran** stay on offer after ours (Q10).
- **Refined when building (2026-12-15), second part** (the owner said to continue on this chart structure):
  - **Readiness (C2):** `accounting/charts/readiness.py` and the report «آمادگی سرفصل حساب‌ها» (Chart Readiness, under data checks
    beside the Account Classification Review). It works on any chart, from a template or not, and lists with a status: the Company
    default accounts (the stock ones not needed without perpetual inventory, the operating-cost one not needed without a BOM), the
    cost center, the Bank-type group, the Cash mode of payment, a fiscal year for today, the income and expense classification, the
    cash-flow items, the four Cheque Settings accounts, every Expense Claim Type's account and every kept role. Each account is
    checked for company, ledger, not memorandum, not disabled, and the root type and account type its place needs (the same types
    ERPNext's Company validation requires). «تعیین حساب» assigns an account to one item through the validation of the document
    that keeps it (Company, Cheque Settings, Expense Claim Type or the account); a kept role moves from its previous account.
  - **Roles used:** the Year End Closing takes its three accounts from the kept roles when they are empty (on the form and on
    save). `readiness.role_accounts(company)` is what payroll reads (HK-P4).
  - **A company made from an existing one** takes our route when the source company was made from one of our templates or the new
    company is in Iran. Every account is copied with every field (Tafsili tables and the nature's Tafsili group excepted: each
    company decides its own), the nature's counter account is remapped, and the source company's default accounts, Cheque
    Settings rows and Expense Claim Type rows are mapped to the new accounts. Currency follows the new company where the source
    used its own.
  - **The wizard's fiscal year (C3):** for Iran, the wizard proposes the current Jalali year (1 Farvardin to the end of Esfand)
    instead of ERPNext's fixed 23 June, and a changed start ends a Jalali year later instead of 12 Gregorian months later
    (`public/js/setup_wizard.js`). The year is named by its Jalali years, as ERPNext names by its Gregorian ones: «1405», or
    «1405-1406» for a year that doesn't start on 1 Farvardin. Cost centers stay ERPNext's (the company's main cost center).
  - **The first documents:** a test takes a company from the trading template through a sales invoice, a cash payment and a
    received cheque deposited and collected, with no account repair and no Tafsili layer; the readiness report is clean first.
  - **The HK-X1 seed** (`accounting/charts/vat.py`; Q13 answered 2026-12-15: 10% from 1 Farvardin 1405, as in 1403 and 1404).
    On the template's VAT roles, a new company gets: the default sales and purchase templates at the general rate in force; a
    purchase template for VAT that can't be deducted, on its expense account, chosen on the invoice; through ERPNext's Tax Rules,
    no VAT for the tax category «خارجی» (exports, imports) and for a supplier in the category «فاقد ثبت‌نام در نظام مالیات بر
    ارزش افزوده»; and an Item Tax Template for exempt goods and services at 0%, which the company gives to its items or item
    groups. A company copied from an existing one gets the same. The rates are a dated table in code; when the rate changes, a new
    pair of templates becomes the default, and the readiness check flags a default template whose rate differs from the rate in
    force. As everywhere in ERPNext, the form applies the default template when it opens and the party's Tax Rule when the party is
    chosen; an invoice made on the server or by Data Import names its template. Special-rate goods stay company configuration (the
    owner did not ask for them). Invoice-level behaviour stays with roadmap E.

**HK-T2a Cheque completion (M).**
- **Design:**
  - New steps: legal action, forfeiture, withdraw from collection back to hand, and return of an endorsed cheque that bounced.
  - Agreement date beside the due date.
  - Duration short / long, so cheques due after twelve months show as non-current.
  - A step kind that posts nothing (due-date change, nature change).
  - New role accounts for the new posting steps.
- **Done when:**
  - each new step posts, undoes and ties out;
  - withdraw returns the cheque to hand;
  - a long cheque shows as non-current on the Statement of Financial Position;
  - non-posting steps write history only.
- **Built 2026-12-26.** `cheque_design.md` section 5 holds the design as built.

## 6. Phased plan (for approval)

Phase 1 is split in two so each part can be approved on its own.

**Phase 1a: controls and year-end (about 8–12 sessions, plus 2–3 for the e-books file once the specification arrives)**
1. HK-A25 locked range (M), once Q2 is answered.
2. HK-A3 nature control, report and year-end step (M).
3. HK-A13 year-end completion (M).
4. HK-A7 legal-books run, print and social-security export (M); the e-books file when the specification arrives (M).

**Phase 1b: statements and onboarding (about 17–24 sessions)**
1. HK-A11 chart, account roles and wizard, with the HK-X1 seed (L + M + M + S).
2. HK-A10 cash-flow statement (L + S + S).
3. HK-A24 statement of changes in equity (M).

The dependency order holds:
- HK-A3's nature fields exist (1a) before HK-A11 ships natures (1b).
- HK-A13 and HK-A7 need HK-A25, all three in 1a.
- HK-A10's tags for existing charts are part of HK-A10.

**Phase 2: value, controls and treasury**, in this order:
1. HK-T2a cheque completion (M): priority P1, first in phase 2. It needs nothing from 1b. Built 2026-12-26, live 2026-12-28.
2. HK-A1 level-ordered report (+ HK-A14), after AUDIT step 14.
3. HK-A2 drill screen and HK-A18 entry aids (HK-A18 live 2026-12-29, before HK-A1, which waits).
4. HK-A5 reviewer status (live 2026-12-29); HK-A4 monthly periods after the H-18 fix.
5. HK-A6 posting sources (live 2026-12-30); HK-A9 aging.
6. HK-T1 reasons; HK-T10 role mapping; HK-T3 guarantee instruments; HK-T4 cheque books; HK-T5 petty cash; HK-T6 unidentified deposits;
   HK-T8 daily balance control.
7. Owner Q4 (summary posting), then HK-T9 with HK-D4.
8. HK-X1 invoice level and HK-X2 with roadmap E; HK-X3 research.
9. HK-D1, HK-D2.
10. HK-I1.
11. HK-N4 and HK-N5 designs.

**Phase 3:** HK-A12, A15, A16, A17, A19, A20, A21, T7, T11, T12, U1, U2, I2, N1–N3, S1, S2, then HK-A22 (own design).

**HR and payroll:** HK-H1–H14 are agreed with the payroll session (§4.6) and go into its design; H1, H2 and H12 matter before the
first real filing. On this plan's side, HK-P2 (year-end hook) and HK-P3 (nature warnings in a dry run) are small and fit with phase
1b; HK-P4 ships with HK-A11, HK-P5 with HK-D1, HK-H3 with HK-X2, and the e-books exporter follows HK-P6.

## 7. Where we differ from Rahkaran on purpose (no action)

- **Numbering at posting** (owner's Q5 answer); Rahkaran numbers at finalization.
- **The memorandum ledger** outside the GL; Rahkaran keeps memorandum accounts in group 9 with balancing counter accounts.
- **Sayad registry inquiry** is out of scope (roadmap decision 8).
- **Several ledgers per company and two reporting currencies**: little need in our companies; on request only.
- **Payroll's fixed engine** instead of a user-defined factor catalog and formula builder: the joint recommendation of both sessions
  (HK-H11), for the owner to confirm (Q11).
- **Rahkaran's sample chart file** is not downloaded. Our templates come from the public Audit Organization model, which removes any
  risk of deriving ours from theirs.

## 8. Questions for the owner

Answered so far: Q1 (phase 1a, 2026-12-13), Q2 (allowed with the changer role and a reason), Q3 (memorandum rows stay out of the
legal books and the e-books file), on 2026-12-15 Q7, Q11 and Q12 (see Progress), and Q10 the same day (ERPNext's charts stay on
offer for now; see HK-A11), and Q13 the same day (10% from 1 Farvardin 1405). For Q11 the two optional rule kinds were not
asked for; they stay an option if more is wanted later.

1. **Approval:** start phase 1a, phase 1b, or both?
2. **Locked range (HK-A25):** refuse postings and amendments into a Permanent range, and into a year once its closing exists, for
   everyone, or allow them with the changer role and a reason? The same rule would apply to memorandum entries and to Data Import
   (one reason per batch).
3. **Memorandum rows (HK-A7):** do انتظامی rows belong in the legal books and the e-books file?
4. **Treasury vouchers (HK-T9):** one سند per treasury document, or combined by day?
5. **Aging (HK-A9):** stay with person layers (roadmap decision 5), or reopen it for other layers?
6. **Automatic Tafsili (HK-D1):** confirm roadmap decision 15 / B7 first.
7. **Official specifications:** can you obtain the file specifications for the electronic commercial books, Moadian, the social
   security list (DSKKAR and DSKWOR), the salary-tax list and your banks' payroll transfers? HK-A7's file, HK-X3 and the payroll
   files (payroll D7) depend on them. This is one request for both sessions (HK-P6). **Proposed with it** (agreed with the payroll
   session): you export one past month's insurance files and tax file from Rahkaran yourself and hand them over, so the file
   structure can be read. Conditions: only the structure is read (field names, types, widths, encoding); the files stay outside
   every repository and test site; no values are copied into code, tests or documents; the files are deleted afterwards; the
   official specification stays the authority.
8. **Fiscal years (AUDIT Q15):** fix the four misaligned years (H-18) before monthly periods (HK-A4)?
9. **Holding (HK-A22):** should a shared chart for the Fund and its children come before or after the name-harmonization decisions?
10. **ERPNext's own charts for Iran (HK-A11):** the setup wizard and Company form would offer only our templates for country Iran,
    because an ERPNext chart brings back the 7% tax rows and the «Expense Claims» ledger. Is that acceptable?
11. **Payroll engine (HK-H11):** both sessions recommend the fixed calculation engine instead of a user-defined formula builder.
    Confirm, and say whether you want the two optional rule kinds (a percentage of a named base; an amount per covered person).
12. **Shared interfaces (§4.6.1):** approve HK-P2 (a year-end hook that lets the payroll app stop the closing while payroll of the
    year is unposted) and HK-P3 (nature warnings collected in payroll's dry run instead of popups) for this plan's side, and HK-P1
    and the payroll checks of HK-P2 for the payroll session's side?
13. **VAT seed (HK-X1, the last part of HK-A11):** a new company would get VAT tax categories and Sales, Purchase and Item Tax
    Templates on its VAT Output and Input accounts, with the rate dated from the start of each year it applies to. Public reports
    disagree on 1405: the budget bill proposed 12%, later reports say the final law kept 10% (as in 1403 and 1404). Which rate
    applies from 1 Farvardin 1405, and should the seed cover only the general rate and exempt goods (Article 12), or also the
    special-rate goods?
