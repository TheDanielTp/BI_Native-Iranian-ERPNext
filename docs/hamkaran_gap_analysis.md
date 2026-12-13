# Rahkaran comparison: gap analysis and phased plan

Status: **draft for the owner's approval, 2026-12-13.** Nothing in this plan is built. Each item is built only after the owner
approves it.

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
Everything below is written in our own words; no Hamkaran text, image or code is copied. This document holds features only, no
company figures. The raw notes stay outside git (`research_notes/hamkaran/`).

The standing rules apply to every item: design for the Iranian standard, not one company; each company decides its Tafsili
structure; no generation of notes to the statements; the owner's Persian glossary.

**Scale used below.** Priority: **P1** needed before a real Iranian office runs natively or required by law; **P2** strong value;
**P3** later or nice to have. Size, as in `tafsili_roadmap.md`: S about one working session, M two to three, L four to six, XL more.
Action: **add** (new), **improve** (extend what we have), **update** (change what we have), **remove**.

## 2. Summary

Where we already match or exceed Rahkaran:
- **Tafsili:** layered Tafsili with several groups per layer, connections to masters, derivation at posting, a correction
  document and health checks. Rahkaran has one Tafsili slot per type and a flat "which types this Moein takes" rule.
- **Statements:** Iranian Statement of Financial Position, P&L by function and by nature, comprehensive income, EPS and restatement.
  Rahkaran ships an empty statement-template list, so each company builds its own.
- **Gapless register:** official and daily numbers at posting, with Temporary → Permanent → Final statuses.
- **Memorandum:** accounts on their own ledger. Rahkaran keeps them in group 9 of the GL with counter accounts.
- **Payroll design:** month locks, retroactive recalculation, explainability, payment in parts, provisions.

Where Rahkaran is ahead, by weight:
1. **One report engine with user-ordered levels** (اولویت‌بندی حساب‌ها). Balance, books and comparative reports take any order of
   group, Kol, Moein, each Tafsili type and party role. They have 2 to 8 columns, quantity and currency columns, and an interactive
   drill-down screen (مرور حساب‌ها).
2. **Payment reasons tagged by cash-flow activity**. This tag drives a direct-method cash-flow statement and the treasury reports.
3. **A ready Iranian chart of accounts by activity type**, from the Audit Organization's sample statements, with default Tafsili
   rules: cost center on expenses, the party on receivables and payables, bank and cash on cash accounts.
4. **Account nature control.** Each Moein can block or warn on a contrary balance. It has a contrary-nature report and year-end
   nature-adjustment vouchers to a counter account.
5. **Period and voucher control**:
   - monthly periods that are not opened, opened or closed, with allowed users per voucher type;
   - a reviewer status before finalization;
   - finalization by date range;
   - Moeins that only named modules may post to.
6. **Treasury completeness**:
   - the full cheque lifecycle (legal action, forfeiture, due-date change, guarantee cheques);
   - promissory notes and cheque books;
   - petty cash with statements, cash desks, transfers through a clearing account;
   - unidentified deposits;
   - a daily balance control;
   - receipts and payments built from templates.
7. **Statutory outputs**: legal journal and ledger books from summary vouchers with page carry-forward, and the electronic
   commercial books export.
8. **VAT data model**:
   - goods and services tax groups seeded from the VAT law;
   - party tax groups;
   - an effective-dated rate table by goods group × party group × purchase/sale × domestic/foreign;
   - the Moadian goods/service ID on every item.
9. **Aging** with user-defined buckets and a provision percentage per bucket.

No removals are recommended. Two places where we differ from Rahkaran on purpose stay as they are: numbering at posting (owner's Q5
answer; Rahkaran numbers at finalization), and the memorandum ledger.

## 3. Findings

### 3.1 Accounting and reports

| # | Finding (Rahkaran) | We have | Action | Why | Pri | Size |
|---|---|---|---|---|---|---|
| A1 | **Level-ordered report engine.** One engine drives balance, books and comparative. The user adds levels in any order (group, Kol, Moein, each Tafsili type, party role) and can limit each level to chosen codes. Options: "turnover in all levels", 2/4/6/8 columns, quantity and currency columns, each account on its own page. | Iranian Trial Balance (2/4/6/8 columns at group, Kol, Moein or Tafsili level) and the Iranian ledger (journal, Kol, Moein, Tafsili books) with a fixed level order. | **improve** | The most used Iranian report shape. A Moein × Tafsili or Tafsili × Moein view, or a person across all Moeins, is a daily need, and the roadmap lists it as a gap (J2 "layer × layer pivots"). | P1 | L |
| A2 | **Account review drill screen** (مرور حساب‌ها): a single screen that walks group → Kol → Moein → Tafsili → currency → follow-up → lines, with filters kept across steps. | Drill-through links from the trial balance into the ledger. | **improve** | Faster review and audit without opening reports one by one. Builds on A1. | P2 | M |
| A3 | **Account nature control.** Each Moein has a nature (debit, credit, not important) and a control during the year (none, warn, block). There is a contrary-nature report with a link to the vouchers. At year end, a nature-adjustment voucher moves contrary balances to a counter account set on the Moein, and its reverse opens the next year. A setting checks contrary balances before the closing voucher. | ERPNext's `balance_must_be`, which only blocks; we don't use it. No report and no adjustment step. | **add** | Auditors check contrary balances. Our year-end tool should offer the adjustment step. | P1 | M |
| A4 | **Period control.** Monthly periods per year (and per branch) are not opened, opened or closed. Nobody may post in a period that isn't opened. An allowed-users list can be set per voucher type. | ERPNext's Accounting Period and frozen-till date; our register refuses postings in Final years. | **add** | Stops posting into future months and gives month-end closing per period, not per year. Fits the register's open decision on back-dated postings. | P2 | M |
| A5 | **Reviewer status and finalization by range.** Statuses are note → temporary → reviewed → final. A two-pane review screen moves vouchers to "reviewed". Finalizing works on a date range, numbers the vouchers, and forbids new vouchers inside the finalized range. It can't be undone. | Temporary → Permanent → Final per fiscal year; numbering at posting. | **improve** | A reviewer step is common practice, and finalizing month by month matches how offices close. Keep numbering at posting (Q5). | P2 | M |
| A6 | **Posting sources per Moein.** A Moein lists the modules that may post to it (e.g. cash and bank Moeins only from treasury). | None. Any Journal Entry may post anywhere. | **add** | Prevents manual vouchers on bank, receivable and stock accounts that sub-ledgers own. | P2 | S |
| A7 | **Legal books** (دفاتر قانونی): summary vouchers (one per Kol per day or period), issued only for finalized vouchers, are the source of the journal and ledger books, printed with page carry-forward. | Iranian ledger books (journal, Kol). No summary vouchers and no page carry-forward. Roadmap J3 lists this. | **add** | Statutory books for the tax office. | P2 | M |
| A8 | **Electronic commercial books export** (دفاتر تجاری الکترونیک). Aggregated or detailed, at Kol or Moein level, by date range and voucher type, with year-end vouchers shown separately. Output is CSV or Excel in rial. | None. | **add** | Required filing. The exact layout must come from the tax administration's specification, not from Rahkaran. | P1 | M |
| A9 | **Aging** by Moein, party role and Tafsili, with user-defined time buckets (from fiscal periods), each with a provision percentage. | None at Tafsili level (roadmap J2). ERPNext aging covers parties only. | **add** | Doubtful-debt provision and collection follow-up. | P2 | M |
| A10 | **Iranian cash-flow statement (direct method)** fed by the receipt/payment reason's activity type (operating, investing, financing). | ERPNext's Cash Flow (indirect, by account type) with Jalali periods. | **add** | The cash-flow statement of Iranian Accounting Standard 2. A direct-method layout needs the activity of each receipt and payment, which ERPNext doesn't record. Depends on T1 (reasons). | P1 | L |
| A11 | **Ready Iranian chart by activity type** (production, service, trading, contracting, investment), from the Audit Organization's sample statements. Groups follow the statement order with current and non-current split at group level. Group 9 holds memorandum, counter and control accounts. Default Tafsili rules apply, and the bank list is seeded. | Roadmap C1 (chart template) not built. | **add** | Onboarding a blank company. Tafsili rules stay optional offers (company decides). We write our own chart from the public standard, not Rahkaran's file. | P1 | L |
| A12 | **Closing templates** for temporary accounts: each template lists the Moeins to close and their counter account. Closing is allowed during the year and is deletable until the next year-end step. | Year-end tool closes all income and expense into P&L summary and retained earnings. | **improve** | Some companies close cost accounts into cost of sales first, or close monthly. | P3 | M |
| A13 | **Year-end order rules**: close temporary → nature adjustment → closing → opening → opening adjustment. Each step is deletable only in reverse order, and nothing may be posted after the closing voucher. | Three steps with tie-outs and reversal. Postings after the close still land in the old year (open decision). | **improve** | Close the open decision with one clear rule. Add the steps of A3. | P2 | S |
| A14 | **Comparative report**: several periods side by side (years, periods, months), simple or analytical, cumulative option. | ERPNext statements with periodic columns; not for the trial balance. | **add** (on A1) | Month-by-month and year-on-year balances. | P3 | S |
| A15 | **Debit and credit notices** (اعلامیه بدهکار/بستانکار) to a party, built from voucher lines. Statuses: issued, sent, cancelled. The lines can't change while a notice cites them. | None. | **add** | Common with contractors and related companies. | P3 | M |
| A16 | **Follow-up and quantity attributes per Moein.** Follow-up (پیگیری) adds a number and date per line, with balances by follow-up. Quantity (مقداری) adds a quantity per line. Each can be optional. | None. Follow-up can be modelled as a Tafsili group today. | **improve** (optional field per account) | Letters of credit, contracts and guarantees are often tracked by number. Company decides; nothing forced. | P3 | M |
| A17 | **Open-item analysis** (آنالیز حساب‌ها) of one Tafsili within a Moein, matching debits to credits automatically (four rules) or by proration. | ERPNext Payment Reconciliation for parties only. | **add** | Staff advances, other receivables and deposits that aren't party-typed. | P3 | L |
| A18 | **Voucher entry aids**: a "balance amount" button, an account-details panel (balance of the selected row's account), standard descriptions per Moein, copy and Excel import of vouchers, attachments. | ERPNext form plus Tafsili columns. Attachments are native. | **improve** (with T3 fast entry) | Entry speed. | P2 | M |
| A19 | **Sub-number and uniqueness level**: an optional user number per voucher with a uniqueness check (none, per year), a referral number, and a numbering and finalizing level (company or branch). | Register number, daily number, reference number. | **improve** | Offices keep their paper numbering in the sub-number. | P3 | S |
| A20 | **Deleted-voucher list** (who deleted which voucher, when). | ERPNext Deleted Document, not accounting-specific. | **add** (report) | Audit trail. | P3 | S |
| A21 | **Financial-analysis dashboard**: the user maps P&L buckets to accounts, with monthly margins. | ERPNext charts. | **improve** using our account categories | Management view. | P3 | M |
| A22 | **Holding tools**: shared chart, parties and voucher types for a group with per-company extension; group fiscal year; group trial balance; inter-company matching; elimination worksheet vouchers. | Per-company charts. The name harmonization workbook for the Fund and five children is waiting for decisions. | **add** (later, own design) | The Fund has five child companies. A shared chart would remove the harmonization work. | P3 | XL |
| A23 | **Multiple ledgers per company and two reporting currencies.** | ERPNext finance books; one company currency. | no action now | Little need in our companies. | P3 | XL |

### 3.2 Treasury (accounting area)

| # | Finding (Rahkaran) | We have | Action | Why | Pri | Size |
|---|---|---|---|---|---|---|
| T1 | **Receipt/payment reasons** (بابت), each tagged with cash-flow activity (operating, investing, financing) and operation (receipt, payment, petty-cash statement). A standard set is seeded. | None. | **add** | Feeds A10 and treasury reports, and gives a standard description. | P1 | M |
| T2 | **Cheque lifecycle**. Rahkaran adds to what we have: legal action (حقوقی), forfeiture (سوخت), due-date change, nature change (normal / guarantee), a restore step for each, refund to the drawer, collection of an endorsed cheque, and return of an endorsed cheque that bounced. | Received and issued cheques: in hand, in collection, collected, returned, endorsed, given back, issued, cleared, cancelled. | **improve** | These cases happen in every Iranian office. Guarantee cheques belong off balance sheet (memorandum ledger). | P1 | L |
| T3 | **Promissory notes** (سفته), received and issued, with the same lifecycle; note books with a ceiling per note. | None (roadmap I-rest). | **add** | Common guarantee instrument. | P2 | M |
| T4 | **Cheque books**: series, first and last leaf, blank leaves, per bank account. | None. | **add** | Control of issued leaves. | P2 | S |
| T5 | **Petty cash** (تنخواه) per custodian, with petty-cash statements (expense lines with reasons and Tafsili) and settlement. | None (roadmap I-rest). | **add** | Daily need in every office. | P2 | M |
| T6 | **Unidentified deposits** (واریز نامشخص): a deposit on a clearing account, later resolved to a party, which must be cleared before year end. | None. | **add** | Banks credit unknown payers often. | P2 | S |
| T7 | **Transfers** between bank, cash desk and petty cash through an in-transit clearing account (notice, then receipt). Open transfers must be received before year end. | ERPNext internal transfer (one step). | **improve** | Matches real bank timing. | P3 | M |
| T8 | **Daily balance control**: no negative balance within a day on bank, cash desk or petty cash. | None. | **add** | Catches entry errors. | P2 | S |
| T9 | **Template-driven receipts and payments**: one document can carry several instruments (cash, cheques, transfers). Each template sets which fields show or are required (IBAN, Sayad number, reason, VAT, Tafsili split) and its effect on bank, cash desk and petty cash. | Payment Entry plus Cheque. | **improve** | One receipt with several cheques is the normal case. | P2 | L |
| T10 | **Account mapping by role**: logical accounts (cheque receipt, protested cheque, legal action, forfeited, transfer clearing, fee, VAT...) map to Moeins, optionally by parameters (party role, bank, term, nature). | Cheque Settings accounts per company. | **improve** | Fewer settings to keep in step; covers the new steps of T2 to T6. | P2 | M |
| T11 | **Treasury review and liquidity dashboard**: as-of balances of banks, cash desks, petty cash and instruments; cash-buffer days; on-time collection rate. | Cheque statement, cash forecast, calendar. | **improve** | Management view. | P3 | M |
| T12 | **Bank reconciliation** with statement import (Excel mapping), automatic and manual matching, and vouchers from unmatched lines. | ERPNext Bank Reconciliation Tool and Bank Statement Import. | **improve** (Iranian statement formats) | Roadmap I-rest. | P3 | M |
| T13 | **Sayad number inquiry** (registry) through a provider. | Sayad number out of scope (roadmap decision 8). | no action | Owner decided; revisit only on request. | — | — |

### 3.3 Tax

| # | Finding (Rahkaran) | We have | Action | Why | Pri | Size |
|---|---|---|---|---|---|---|
| X1 | **VAT data model**: goods/service tax groups seeded from the VAT law (general, exempt, fuels, precious metal and its making charge, harmful drinks, tobacco classes); party tax groups; an effective-dated rate table keyed by goods group × party group × purchase/sale × domestic/foreign; a non-recoverable flag; a tax group on each party. | ERPNext Item Tax Template and Tax Category; the wizard's single «Iran Tax» template. | **add** | Correct VAT on invoices and the VAT return. Rates change by law, so they are dated data the company keeps; we ship the groups, not the rates. | P1 | L |
| X2 | **Moadian goods/service ID** (شناسه کالا/خدمت) on every item and service, edited in bulk. | None. | **add** (with X1) | Prerequisite for Moadian e-invoices. The submission itself was not in the licensed modules and needs its own design. | P1 | S |
| X3 | **Withholding and Moadian submission**: not seen in the licensed modules. | None. | **research** (own design) | Needs the official specifications. | P2 | L |

### 3.4 Tafsili

| # | Finding (Rahkaran) | We have | Action | Why | Pri | Size |
|---|---|---|---|---|---|---|
| D1 | **Every Tafsili is a master record**: party, cost center, project, branch, bank account, cash desk, petty cash, item, pricing area, customer group, item group, purchase order, sales office, plus ten user "other" types. The Tafsili is created with the master. Codes are global, with a fixed length and a number block per type. | Types, groups per company connected to masters by dialogs; automatic creation planned as opt-in (B7). | **improve** (B7) | Evidence that automatic creation is normal practice. Offer a per-group "create a leaf when the master is created" switch, off by default (company decides). | P2 | M |
| D2 | Tafsili types for **cash desk, petty cash and branch**. | Groups can connect to any master we have; cash desk and petty cash masters don't exist yet. | **add** with T5 | Follows from the treasury items. | P2 | S |
| D3 | "**At least one of these optional Tafsili**" rule per Moein. | A layer that accepts several groups already gives "one of these". | no action | Covered. | — | — |
| D4 | **Tafsili split on a treasury line** over cost centers, projects and other types. | ERPNext Cost Center Allocation; Tafsili on each row. | no action | Covered. | — | — |

### 3.5 Themes and UI

| # | Finding (Rahkaran) | We have | Action | Why | Pri | Size |
|---|---|---|---|---|---|---|
| U1 | **Voucher form layout**: a header card; a lines grid where each line's Tafsili values show as "type: code" with a mark for mandatory layers; a side panel with totals and the selected line's account balance; attachments. | ERPNext form with Tafsili columns. | **improve** (theme session) | Seeing the account's balance while entering a line saves a report trip. | P3 | M |
| U2 | **Home page**: Jalali calendar with personal notes, favourite and recent pages. | ERPNext workspaces (roadmap J4: Iranian workspaces). | **improve** (J4) | Iranian workspace. | P3 | S |
| U3 | **Report filter forms**: the level builder (A1) and step tabs for drill-down (A2). | Frappe report filters. | with A1/A2 | UI part of A1/A2. | — | — |
| U4 | **Settings as one searchable tree per module.** | Frappe settings doctypes. | no action | Nice, not needed. | — | — |

### 3.6 HR and payroll (for the payroll session; compared with `hr_payroll_design.md`)

| # | Finding (Rahkaran) | Our design | Action | Pri |
|---|---|---|---|---|
| H1 | **Employee tax groups by region** (normal, less-developed regions, free zones, exempt) and the **list of statutory exemption kinds** with combination rules. | Not in the design. | **add** to the design | P1 |
| H2 | **Insurance file extraction modes**: current, overdue to the current year, overdue to earlier years. Also a commission rate (پورسانتاژ), separate files per overdue month, and a contract row (ردیف پیمان). | Contract row yes; the overdue modes and commission are not in the design; file layout open (D7). | **improve** | P1 |
| H3 | **Comprehensive code** (کد فراگیر) for foreign nationals, for parties and employees. | Not in the design; party identity lacks it too. | **add** (also in our party identity) | P2 |
| H4 | **Cost spread by dated lists** of cost centers or projects per employee. | One cost center and project per site. | **improve** | P2 |
| H5 | **Per-employee calculation status** (calculated, checked, finalized), and a "checked" stage for manual tax or advance figures. | Whole month moves together. | consider | P3 |
| H6 | **Loans**: type with cap and interest, placement of the extra instalment, status chain. | Simpler deduction plans. | **improve** | P3 |
| H7 | **Orders from templates**: chosen factors, editable ones and exceptions, with a two-step approval (administrative, then payment). The order sets the employee's status (suspended, medical leave, retired) and the insurance end date. | Single-step orders. | consider | P3 |
| H8 | **Bank-file layouts defined by the user**. | Coded exporters. | consider | P3 |
| H9 | **Prior work history with insurance days**, and severance history with deducted days. | Partly (migration with opening balances). | **improve** | P2 |
| H10 | **A free-dimension pay review** (by employee, type, job, year, month, cost center, project). | Fixed reports. | consider | P3 |

The full comparison is in the raw notes (`research_notes/hamkaran/features_hcm.md`), which also lists what our design has and
Rahkaran lacks (month locks, retroactive recalculation, explainability, payment in parts, provisions).

### 3.7 Imports

| # | Finding | Action | Why | Pri | Size |
|---|---|---|---|---|---|
| I1 | Rahkaran's data model is now known: Moein codes are group + Kol + Moein (1/2/2 by default); Tafsili have 8-digit codes with a block per type and every Tafsili belongs to a master type; voucher statuses note, temporary, reviewed, final; voucher numbers official, daily, reference and sub-number; the voucher types listed in 3.1. | **improve** the Rahkaran importers (Falagh from Excel, Pars from PDF) into one documented generic tool. It would map Tafsili types to our groups by type, voucher types to document kinds, and statuses to register statuses; keep the reference and sub numbers; and recognise nature-adjustment and closing vouchers. | Several of the Fund's child companies run Rahkaran. One tool replaces per-company scripts. | P2 | M |
| I2 | Every Iranian package must produce the electronic commercial books (A8). | **research**: if the official layout carries account codes and voucher lines, an importer of that layout would onboard a company from any Iranian package. | One importer for all sources. Verify the layout first. | P3 | M |

## 4. Phased plan (for approval)

Each phase is a set of independent items. Each item ends with tests on synthetic companies and the usual deploy through the audit
session. Sizes add up to rough effort only.

**Phase 1: statutory and reporting core (P1)**
1. A1 level-ordered balance and books engine (L), with A14 comparative on top (S).
2. A3 account nature control, contrary-nature report and year-end nature adjustment (M).
3. T1 receipt/payment reasons with cash-flow activity (M), then A10 Iranian direct cash-flow statement (L).
4. X1 + X2 Iranian VAT data model and the Moadian item ID (L + S).
5. A11 Iranian chart template by activity type with optional Tafsili offers (L).
6. A8 electronic commercial books export, once the official layout is in hand (M).
7. T2 cheque lifecycle completion (L).

**Phase 2: controls and treasury (P2)**
1. A4 period control and A5 reviewer status and finalization by range (M + M), with A13 year-end order rules (S).
2. A6 posting sources per Moein (S).
3. A7 legal books with summary vouchers and page carry-forward (M).
4. A9 aging with buckets and provision (M).
5. T3 promissory notes, T4 cheque books, T5 petty cash, T6 unidentified deposits, T8 daily balance control (M, S, M, S, S).
6. T9 template-driven receipts/payments and T10 account mapping by role (L + M).
7. A2 account review drill screen and A18 entry aids (M + M).
8. D1 automatic Tafsili creation switch (B7) and D2 types for cash desk and petty cash (M + S).
9. I1 generic Rahkaran importer (M).

**Phase 3: later (P3)** A12, A15, A16, A17, A19, A20, A21, T7, T11, T12, U1, U2, I2, then A22 holding tools (own design) and A23
only on request.

**HR and payroll:** H1–H10 go to the payroll session, which owns the design. H1 and H2 matter before the first real filing.

## 5. Questions for the owner

1. **Approval:** which phase-1 items to start, and in which order?
2. **Sample chart file:** Rahkaran's initial-setup page offers a downloadable sample chart file. Downloading it needs your OK. We
   would use it only as a reference next to the public Audit Organization model; our chart would be our own.
3. **Electronic books and Moadian:** can you obtain the official file specifications (electronic commercial books, Moadian, SSO
   and salary-tax files)? A8, X3 and the payroll files depend on them.
4. **Holding:** should a shared chart for the Fund and its children (A22) come before or after the name harmonization decisions?
