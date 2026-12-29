# Tafsili completion roadmap

Status: **decisions settled 2026-10-20, design consolidated and reviewed twice in `tafsili_design_v2.md`
(version 2.2), implementation not started.** Sections 1 to 3 describe what was found; section 4 states the
architecture's shape; sections 5 to 9 are the plan. Companion to `tafsili_design.md` (what is built; its
decisions 13 to 15 are superseded) and `memorandum_design.md`.

Rule for everything below: the roadmap serves any Iranian company. The live companies are only used to
check that the tools work; no step maps one company's chart or data.

## 1. Where we stand (verified 2026-10-20)

### 1.1 Checks run

| Check | Result |
|---|---|
| `tafsili.test_layers.run_all` (schema, rules, search, account validation, usage, posting, masters) | 7 of 7 ok |
| `tafsili.test_entries.verify` (16 persistent entries in the test company, 9 refusals) and the new `run_invoice_check` | ok |
| `tafsili.sample_data.verify*` (six scenario suites: entry types, party references and advances, multi-currency, inter-company, lifecycle, layers) | ok |
| `memorandum.test_memorandum.run_all` (14 checks: flag tree, GL block, ledger, posting, kinds, rebuild, report isolation) | ok |
| `accounting.test_document_kinds.run_all`, `ledger_reports.test_ledgers.run_complete_reconciliation_suite` | ok |
| Every live GL row against today's account rules | 109,298 rows, **0 violations** |
| Browser, real keyboard: type `10/11` in a Tafsili cell, press Tab | value kept |
| Browser: account layer editor, Journal, Sales and Purchase Invoice screens | open and behave as built |

### 1.2 Defects found in what was built, and fixed

1. **Saved column layouts hid the Tafsili columns** (commit 983757c). A user who ever used "Configure
   columns" on a voucher grid saw no layer column at all; this site's Administrator had such a layout. The
   layers the company uses are now merged into the saved layout in the browser.
2. **A used Tafsili account could be moved to another group** (983757c). That silently changes which layer
   rule accepted its postings and which group counts them. A leaf that postings, voucher rows or account
   setups use can no longer change group or company.
3. **An item row's Tafsili leaked onto system rows** (26bc25a). A Sales Invoice that moves stock builds
   inventory, cost-of-sales, discount and asset-disposal rows from the same item row; the leaf was copied
   onto all of them and the invoice was refused at the inventory account. Layers now follow a row only to
   the GL row that posts to the row's own account. Reproduced first, then covered by
   `test_entries.run_invoice_check` and a unit check.
4. **A group that had leaves could change company** (b8d456b): its leaves stayed behind and the account layers
   listing it pointed across companies. The company of a group is now fixed.
5. **An account merge passed with no Tafsili check** and left a posting outside the survivor's rules (verified by a
   rolled-back run); a `before_rename` guard now refuses it (7472649).

Found and designed, not yet fixed: code and reference uniqueness is validation only; the leaf
search costs 70 to 120 ms per keystroke at 100,000 leaves; the Tafsili of a posted voucher can only be fixed by
cancel and amend. See `tafsili_design_v2.md` section 12.

### 1.3 What the review showed is missing

* **No derivation.** Choosing the customer on an invoice does not fill the receivable's Tafsili person; it
  is typed a second time and may differ from the party. AR/AP follow the party, the Tafsili books follow the
  leaf, so the two "person balances" can silently diverge.
* **Only Journal Entry, and the Sales/Purchase Invoice headers, can carry a leaf.** Everything else is
  refused when it posts to an account with a mandatory layer. Run today: a Payment Entry to or from a
  receivable or payable account with a mandatory layer is **refused**; an internal transfer between accounts
  without layers posts. Programmatic documents (reconciliation, revaluation, depreciation, payroll, POS
  closing, subscriptions) have no screen at all, and several jobs swallow the error and fail silently.
* **System accounts have no Tafsili source.** Round-off, exchange gain/loss, write-off, stock adjustment,
  stock-received-not-billed, cost of sales, operating cost, expenses-added-to-stock: a mandatory layer on any
  of them blocks every voucher that touches it.
* **The two real companies cannot run any native flow.** Neither has a default receivable, payable, bank,
  cash, income, expense, stock or round-off account, none of their ~360 ledger accounts has an
  `account_type`, and they have no warehouses. ERPNext refuses invoices, payments, stock and payroll without
  these.
* **No leaf is created from a master.** Customers, suppliers, employees, cost centers, projects, items, bank
  accounts and assets are not linked to Tafsili groups (decisions 13 to 15 of the design are fields only).
* **Period Closing Voucher ignores Tafsili** (from the code): it groups by cost center, project and
  accounting dimensions, and its hand-built rows have no layers.
* **Reports:** the Tafsili level of the Iranian Trial Balance has no "no Tafsili in this group" row, so it
  does not tie to the Moein total when a layer is optional; the standard General Ledger is still the
  drill-through target from most screens and has no leaf columns; no سند print, no usable cheque print, no
  Iranian workspace (the app ships none; ERPNext's navigation exposes UAE, India and TDS items).

## 2. The Iranian processes and how Tafsili touches each

| Process | Accounts that carry Tafsili (domain knowledge) | Typical layers |
|---|---|---|
| Sales (فروش) | receivable, advances received, sales discounts, VAT | person; optional contract/project/cost center |
| Purchases (خرید) | payable, advances paid, purchase expense, VAT | person; cost center/project |
| Receipts and payments (دریافت و پرداخت) | cash, banks, received/paid cheques, petty cash (تنخواه) | bank account, person, cheque, custodian |
| Inventory (انبار) | inventory, goods in transit, adjustments | item and/or warehouse (optional) |
| Fixed assets (دارایی‌ها) | assets, accumulated depreciation, depreciation expense | asset, cost center |
| Payroll (حقوق) | salary payable, loans/advances to staff, severance and leave reserves | employee; insurance/tax payable usually the authority or period |
| Expenses and advances (علی‌الحساب، مساعده) | staff advances, expense claims | employee |
| Treasury instruments | received/paid cheques, promissory notes, guarantees (انتظامی) | person, bank, cheque |
| Projects and cost centers | expense and revenue accounts | project, cost center |
| Year end | temporary accounts, closing, opening documents | the same layers as the accounts closed |

## 3. Gap analysis: every posting path

Legend: ✓ built, ◐ partial, ✗ none. "Derive" = the layer can be filled from a master or a default.

### 3.1 Vouchers

| Posting path | Tafsili today | What goes wrong | Target (phase) |
|---|---|---|---|
| Journal Entry, typed rows | ✓ screen, rules, carry | party and person typed separately | two-way party↔leaf (A, D) |
| System Journal Entries: exchange gain/loss, Payment Reconciliation credit/debit-note JE, Exchange Rate Revaluation drafts, deferred via JE, depreciation/scrap/value adjustment, bank-reconciliation quick JEs, Employee Advance return, Full and Final | ✗ | refused by the JE and GL hooks when accounts are layered; scheduled ones fail silently | derive at GL + layer defaults (A) |
| Payment Entry: party row, bank/cash row, deductions, taxes, advances, internal transfer, auto rows (exchange, discount, dunning, write-off) | ✗ | no columns; every row passes `item=self`, so a row cannot be told apart by the mixin | party/bank derive, deduction and tax columns, transfer both sides (D) |
| Payment Request, Dunning fee, gateway PE, Bank Reconciliation quick create, Payment Reconciliation | ✗ | same as Payment Entry; reconciliation/auto jobs fail silently | derive (D) |
| Sales Invoice header (receivable) | ◐ typed | not derived from the customer | derive (A) |
| Sales Invoice item and tax rows | ✓ typed | discount, deferred, asset disposal, loyalty, write-off, round-off and POS payment rows have no source | defaults + derive + header fields (E) |
| Credit note / return | ✗ | header layers are `no_copy` | copy from the original (E) |
| Purchase Invoice header (payable) | ◐ typed | not derived | derive (A) |
| Purchase Invoice item, tax, TDS, advance rows | ✗ | no columns; expense and tax accounts with layers refused; TDS row merge flag overridden | columns + defaults (E) |
| POS Invoice and Closing, Subscription, Opening Invoice tool, Invoice Discounting, Dunning | ✗ | create invoices/JEs programmatically with no layer input; batches fail row by row | derive; tool fields (E) |
| Journal Entry Template | ✗ | rows cannot prefill layers | add columns (E) |
| Period Closing Voucher (classic and Process PCV) | ✗ | groups by dimensions, not Tafsili; Account Closing Balance has no layers; hook not exempt | Tafsili-aware closing (H) |
| Purchase Receipt, Delivery Note, Stock Entry (all purposes), Stock Reconciliation, Subcontracting Receipt | ✗ | no columns; both sides of a stock pair share one child row; a same-account warehouse transfer posts nothing; system accounts without source | derive item/warehouse/project from the SLE (G) |
| Landed Cost Voucher | ✗ | posts no rows of its own: it re-posts the receipt under today's rules | inherit + charge-account defaults (G) |
| Asset (CWIP), Asset Capitalization, Asset Repair, Asset Value Adjustment, depreciation and disposal | ✗ | asset JEs are auto-created; failures only logged | asset leaf derivation (G) |
| Payroll Entry (accrual, employer contribution, bank), Expense Claim, Leave Encashment, Gratuity, Employee Advance payment | ✗ | payroll rows are aggregated over employees (no party in the default mode); the accrual job rolls back the whole slip batch | cost-center/employee derivation, per-employee mode (F) |

### 3.2 Cross-cutting mechanics (from the code, each confirmed in ERPNext 16.32)

1. **Merge key.** `merge_similar_entries` keys on account, cost center, party, project, finance book,
   `voucher_detail_no`, `against_voucher` (and dimensions): not on Tafsili. A row that carries a layer is
   kept apart with `_skip_merge`, which also inflates GL rows and overrides ERPNext's own flag on the PI TDS
   row. Layers derived from **party, cost center or project** are safe at the final GL row because those are
   in the key; layers from **item, asset or warehouse** are not recoverable after the merge.
2. **`voucher_detail_no` is almost never on GL rows** and is used by deferred accounting and partial
   cancellation, so it cannot serve as the child-row key. Item/asset/warehouse must be derived while the
   row is built (`get_gl_dict(item=row)`, or the Stock Ledger Entry for stock vouchers).
3. **Stock pairs share one child row** (inventory and counter row, additional costs, LCV), a Stock Entry row
   has two warehouses, a Product Bundle row several items, and Stock Reconciliation rows are synthetic:
   warehouse/item layers must come from the SLE, never from the row.
4. **Hand-built and copied rows bypass `get_gl_dict`**: round-off and precision-loss rows, offsetting rows
   (`gle.copy()`), Period Closing rows, cost-center allocation (`deepcopy`, after the voucher built its
   rows), cancellation reversals (copied from the database, so history keeps its Tafsili).
5. **ERPNext's own hook point `update_gl_dict_with_app_based_fields` is unusable**: it runs before the
   arguments are merged and sees no account.
6. **Repost.** Stock reposts rebuild GL from the documents and set `through_repost_item_valuation`, which our
   hook does not skip; the repost compares accounts and amounts only, so Tafsili that lives only on the GL
   row is lost. Post-submit edits of Tafsili columns do not trigger a repost.
7. **Party vs person.** Receivable/payable rows must carry a party; party is forbidden on accounts that are
   not receivable, payable or equity (untyped passes). The Payment Ledger, outstanding amounts, AR/AP and
   Payment Reconciliation key on the party and have no Tafsili columns, so the person leaf must be derived
   **from** the party, never the other way round, and `party` must not change after the ledger map is built.
8. **Programmatic creators** (POS closing, Subscription, Opening Invoice tool, Payment Request, Process
   Payment Reconciliation, depreciation, deferred release) catch the error and log it: a Tafsili refusal
   there is a silent loss, so the engine must make them succeed rather than fail.
9. **Accounting Dimensions are not an option**: one dimension per document type, so four layers of one
   doctype cannot be registered (the reason the allocation was removed).
10. **Company defaults the chart must supply**: receivable, payable, round-off (+ cost center), cost of
    sales, income, expense, write-off, exchange gain/loss, bank, cash; and, for stock, assets, deferrals,
    advances and manufacturing, about 20 further ones (stock adjustment, RBNB, inventory,
    CWIP, depreciation, accumulated depreciation, disposal, deferred accounts, advance accounts,
    operating cost, provisional, expenses-added-to-stock and contra, purchase expense and contra, service
    expense, unrealized gain/loss accounts). Several accounts must have an `account_type` (Receivable,
    Payable, Bank, Cash, Stock, Fixed Asset, Depreciation, Round Off, Temporary, Tax, ...).

### 3.3 Reports, prints, navigation

| Area | State | Gap |
|---|---|---|
| Iranian books and statements | Accounting Ledger (journal, kol, moein, tafsili), Trial Balance (2/4/6/8 columns, Tafsili level), Statement of Financial Position, Profit and Loss, Comprehensive Income, Memorandum Ledger, Classification Review | Tafsili level lacks a reconciling row; no Iranian cash-flow statement; no per-person statement (صورت حساب شخص); no Moein × Tafsili matrix; no aging by Tafsili; no party-vs-leaf and postings-outside-rules reports |
| Standard reports | General Ledger, Trial Balance, financial statements, AR/AP and the rest remain in menus | still the drill-through target of account form, vouchers, dashboards; no leaf columns; Process Statement of Accounts is customers only and bypasses our report extension; the v16 DuckDB path bypasses our adapters |
| Party reports | AR, AP, summaries, ledger summaries, credit limits use the party | see 3.2 item 7 |
| Prints | none | سند حسابداری with Kol/Moein/Tafsili codes, cheque print (the standard template reads a field that does not exist and has no Persian words, Sayad number or Jalali date), invoice formats; default Journal print shows leaf titles without codes and Gregorian dates |
| Navigation | none | no workspace; ERPNext sidebars show UAE VAT, India payroll, TDS, POS; our reports are not in any menu |
| Dashboards | ERPNext charts | P&L chart uses the ERPNext P&L, bank balance is per account, document charts group by Gregorian month |

### 3.4 Masters and onboarding

* Masters: no creation/sync of leaves from Customer, Supplier, Employee, Cost Center, Project, Item,
  Warehouse, Bank Account, Asset; no code numbering policy (leaf codes are digits only and unique per
  group, so "HR-EMP-00001" cannot be one); no Excel import/export with `group/leaf` codes; no duplicate
  merge; layer setups cannot be copied between accounts or applied to many (deferred in the design).
* Onboarding: ERPNext ships no Iranian chart (it has none for Iran); there is no account-role mapping, no
  company-defaults wizard, no readiness check for native flows.
* Companies: an unchanged ERPNext company expects English account names for HR defaults.

## 4. Target architecture

The architecture is specified in `tafsili_design_v2.md` (version 2.1, reviewed twice); this section only
states the shape. The company decides all structure and the system forces nothing. A **type** (a template) and
a **group** (per company, with one row per connectable master) connect to **masters** by an explicit choice in
both directions (a dialog after a new master, a mirror dialog after a new leaf); one master has at most one
leaf per group and many masters can share a leaf. At posting, a **completion** step fills empty layers from the
row's party, cost center, project and bank account (a typed value is kept unless it contradicts the row; a
per-layer rule says what happens when the row's master has no Tafsili account), in three places: the voucher's
own validation (the value is stored on the voucher), the `get_gl_dict` copy, and the GL Entry (system rows and
reposts), with the GL Entry check as the authority. Integrity is enforced in the database. A **Tafsili
Correction** document replaces, merges and moves leaves on posted vouchers with an audit and a tie-out.

## 5. Roadmap

**Progress (2026-10-20).** Delivered and tested, with the slice-by-slice results, the test data and the comparison with
Iranian practice in `tafsili_implementation_log.md`: **Phase A complete** (A1 schema v2, A2 completion engine, A3 hooks and
refusal log, A4 guards and contract tests, A5 search, A6 health checks and the remainder row, A7 the native-flow matrix)
and **Phase B** (B1 connection engine, B2 screens and dialogs, B3 bulk tools, B4 Tafsili Correction, B5 Excel by code,
B6 account tools), then **D1** (Payment Entry: both sides, deductions, taxes), **C4** (opening balances from Excel with
tie-out) and **I-core** (cheques: I1 the instrument and its Tafsili account, I2 every lifecycle step through ordinary
vouchers, I3 statement, cash forecast, calendar, I4 the print with the amount in Persian words; design in
`cheque_design.md`). Not started: B7 (automatic creation, opt-in, later by decision), the Party Link and identity-field
proposals of B3 (they wait for T2), D2/D3, C1 to C3 (chart template, account roles, company wizard), phases E to K and
tracks T1 to T3.

**Update (2026-12-26).** Live since: **C1 to C3** (HK-A11 of `hamkaran_gap_analysis.md`, 2026-12-25; the wizard offers no Tafsili
groups), the voucher register of **T1** with its locked range (HK-A25), the year-end tool of **H2** with its completion (HK-A3,
HK-A13), and parts of phase **J**: contrary-nature balances (J1), the person card and the Iranian cash-flow statement (J2), the legal books
(J3). `hamkaran_gap_analysis.md` keeps the status of every HK item.

Sizes are relative: S about one working session, M two to three, L four to six, XL more. Every slice ends
with its own tests (SQL cross-checks, the native-flow matrix, the existing reconciliation suites, and for the
completion rules the 68-case model in `tafsili_completion_model.py`) and a commit; no slice leaves the suite
red.

### Phase A — Foundations (L), prerequisite for everything

| Slice | Content | Size |
|---|---|---|
| A1 | Schema v2 and migration: Tafsili Type (template) with the shipped types in the site's language, group fields and master rows, leaf `code_number`, random names for new leaves, reference denormalisation (mandatory, normalised), the automatic-marker columns, the unique constraints and indexes of design 2.3 created in `on_doctype_update` after a `pre_model_sync` duplicate scan, both stale columns dropped, numbering continuing from each group's highest code, default role permissions, every existing group becomes type General; rehearsed on a restored copy | M |
| A2 | The completion engine: resolvers (strong and weak), the automatic marker, the per-layer settings, default leaf, single-leaf rule; the account layer editor fields; the 68-case model as unit tests | M |
| A3 | Hooks: GL Entry `before_validate` (stage C: recompute on changed keys, never refuses at a repost), the voucher stage A in `validate` and `before_update_after_submit` (Journal Entry rows, invoice headers, memorandum rows), the generalised posting extension (carry only where the row's account has the layer), the allocation deferral, the three repost flags, immutable-ledger reversals recognised, imports not skipping the check, the Tafsili Refusal Log written after the rollback | M |
| A4 | Guards: the account merge guard (**built**, 7472649), default-leaf validation, a disabled group unusable, savepoint hygiene (validation errors only, clear the last message, purge caches), messages that carry an action, a pre-flight warning when a layer becomes mandatory on a system account; the ERPNext contract tests of design 9 | M |
| A5 | Search and code typing: indexed `code_number`, codes with or without the slash, shared Persian normalisation, the benchmark | S |
| A6 | Health checks and audit reports (advisory); the remainder row in the Tafsili trial balance | S |
| A7 | The native-flow matrix skeleton and the walkthroughs of design 10 that exist so far | S |

### Phase B — Masters and correction (XL), parallel with C

| Slice | Content | Size |
|---|---|---|
| B1 | The connection engine (server): registry, creation recipes, lifecycle (rename, title, delete, merge guard, company change), skip records | L |
| B2 | Screens: type, group and leaf forms; the master dialog (full form and quick entry) and the leaf mirror dialog (leaf form and quick create from a cell); the master's "Tafsili account" button and list filter | L |
| B3 | Bulk and adoption: connect many (background, log, retry), disconnect many, create masters from leaves, link by title or identity, Party Link | M |
| B4 | **Tafsili Correction** document: replace, merge, move; preview, approval role, audit, tie-out, reversible; honours period and frozen dates and, when it exists, the voucher register's status | L |
| B5 | Excel import and export by code; Data Import resolving `group/leaf` codes | M |
| B6 | Account tools: copy a layer setup, apply to a subtree, inherit on create (opt-in), "add every group of type X" | M |
| B7 | Later and opt-in: automatic creation (`when_created`, queue, sync log, match filter) | M |

### Phase C — Onboarding (L), parallel with B

| Slice | Content | Size |
|---|---|---|
| C1 | Iranian standard chart template (generic coding with levels, account types and roles, group 9 for انتظامی; Tafsili layer templates are optional offers, never applied by default) | L |
| C2 | Account-roles tool: map any chart to ERPNext's required types and company defaults, with a native-flow readiness checklist | M |
| C3 | Company wizard: chart, roles, Jalali fiscal year per company, cost centers, optional Tafsili groups the company chooses to connect, accounting settings | M |
| C4 | **Onboarding kit**: opening balances from Excel (account, the tuple of layers, debit/credit, codes as text, party rows for party-typed accounts), large entries split (ERPNext queues a Journal Entry of more than 100 rows), a mid-year vehicle (the opening balance-sheet entry plus year-to-date profit and loss as ordinary documents of kind opening, because ERPNext refuses profit and loss in an opening entry), open cheques, tie-out to the old trial balance by account and leaf; adapters for the export formats of other Iranian packages follow the existing Nosa and Behandish importers when a company needs one | L |
| C5 | Run the generic tools on the existing companies (no company-specific code) | S |

### Tracks around Tafsili (own designs; each is needed to go live)

The domain review is clear that these gate a real Iranian office; none is Tafsili design, all touch the same
ledger, and each must keep the native-flow matrix green.

| Track | Content | Size |
|---|---|---|
| T1 Voucher register | gapless number per company and fiscal year over all voucher types, daily number, reference (عطف) number, renumbering (مرتب‌سازی), status موقت / دائم / قطعی that gates edits and the correction document, سند print. ERPNext names are calendar-year series and the fund company runs July to June. Start its design now | XL |
| T2 Party identity | validated national code (check digit), legal id, economic code, registration and postal code on customer, supplier, employee, shareholder; completeness report before filing; duplicate hints; Persian text normalisation (shared with A5) | M |
| T3 Fast voucher entry | key map for the Journal Entry grid, auto-balance, account typed by code, copy row, benchmark in rows per minute against the old system. Live since 2026-12-29 as HK-A18 (`voucher_entry_design.md`): auto-balance (F8), duplicated rows that keep their amounts, the balance panel, standard descriptions, copying, Excel. Open: account by code, the key map, the benchmark | L |

### Phase D — Payment Entry and bank flows (L), the next item you named

| Slice | Content | Size |
|---|---|---|
| D1 | Payment Entry screen: header layers for each side (`paid_from`, `paid_to`) stored on the voucher, derived and shown, deduction and tax columns, internal transfer both sides, advances | L |
| D2 | Payment Request, Payment Reconciliation and its jobs, Bank Reconciliation quick create, bank-transaction matching | M |
| D3 | Mode of Payment defaults (bank/cash default leaf); the cheque fields kept for the cheque core | S |
| D4 | Extend the matrix: all Payment Entry types and auto rows | S |

### Phase I-core — Cheques (L), proposed right after D (see decision 11)

I1 cheque book, received cheque, issued cheque (Sayad number, bank, due date, status) as a Tafsili group
connected to the cheque documents; I2 lifecycle documents (receive, deposit, collect, return, endorse, pay,
bounce, cancel) posting through the existing vouchers with person, bank and cheque; a receipt or payment that
carries several instruments; I3 cheque reports and the due-date calendar (Jalali), cash forecast; I4 cheque
print (template fixed, Persian words, Jalali date).

### Phase E — Sales and purchase documents (L)

| Slice | Content | Size |
|---|---|---|
| E1 | Purchase Invoice item, tax, TDS and advance rows; header derived | M |
| E2 | Sales Invoice remaining rows (discount, deferred, asset disposal, loyalty, write-off, round-off, POS payments); returns and credit notes copy the original | M |
| E3 | POS closing, Subscription, Opening Invoice tool fields, Invoice Discounting, Dunning, Journal Entry Template with layers | M |
| E4 | Deferred release carries Tafsili correctly; failures surface instead of vanishing | S |

### Phase F — HR and payroll accounting (M), aligned with the separate payroll design

Employee leaf through B (the dialog, the re-hire confirmation, the transfer dialog); Payroll Entry
accrual/employer-contribution/bank JEs (cost-center layers on expense accounts, per-employee mode when the
payable carries an employee layer, insurance and tax payable per authority or period); Expense Claim, Leave
Encashment, Gratuity, Employee Advance and the HRMS payment entry; Full and Final; payroll batch failure
behaviour (a refused row must not roll back the whole slip run silently).

### Phase G — Stock, assets, manufacturing (XL)

| Slice | Content | Size |
|---|---|---|
| G1 | Stock derivation from the Stock Ledger Entry (warehouse, item), one set of rules for both sides of a pair; real rows for same-account warehouse transfers when a warehouse layer exists | L |
| G2 | Purchase Receipt, Delivery Note, Stock Entry, Stock Reconciliation, Subcontracting Receipt, Landed Cost: coverage and system-account defaults | L |
| G3 | Stock vs GL reconciliation by Tafsili (the standard comparison is voucher-level and warehouse-blind) | M |
| G4 | Assets: asset leaf from the Asset, capitalization, repair, value adjustment, depreciation job made robust, disposal and split | L |
| G5 | Manufacturing: operating cost and work in process through the stock entries | M |

### Phase H — Year end and opening (L)

| Slice | Content | Size |
|---|---|---|
| H1 | Period Closing Voucher (classic and Process PCV) grouped by the tuple of Tafsili leaves; Account Closing Balance gets the layer columns | M |
| H2 | Iranian year-end tool: foreign-currency revaluation, temporary accounts → summary, reserves and tax provision hooks, closing document (اختتامیه), opening document (افتتاحیه) with the full tuple of leaves per account and a per-layer "carry to next year" choice, انتظامی balances carried; re-runnable and reversible; ties out per account and tuple; tested with person × project × cheque status | L |
| H3 | Fiscal-year checks per company (Jalali years, freeze dates, company-specific years) | S |

### Phase I-rest — Treasury beyond the cheque core (M)

Promissory notes, guarantee links to the انتظامی ledger, petty cash (تنخواه) per custodian with ceiling and
settlement voucher, bank reconciliation by bank leaf (a cleared flag and date per row and leaf; Iranian
statement formats).

### Phase J — Reports, prints, navigation (L), starts early, finishes last

| Slice | Content | Size |
|---|---|---|
| J1 | Quick wins: drill-through to our ledger from every screen; party-vs-leaf and out-of-rule reports (from A6); auditor checks (contrary-nature balances, dormant leaves with balances) | M |
| J2 | New reports: Tafsili trial balance by level, person statement and **person card** (roles, identity, balances, cheques), net position across Moein, debtor and creditor lists with identity, balance-confirmation letters, seasonal-transactions list, aging by person including cheques, layer × layer pivots, bank balances per bank leaf, cost-center and project results, Iranian cash-flow statement | L |
| J3 | Print formats: سند حسابداری, legal books with page continuity, invoice formats, Jalali and Persian words | L |
| J4 | Navigation and dashboards: Iranian workspaces, hide foreign-region items, Iranian charts | M |
| J5 | Standard-report policy applied; Process Statement of Accounts for suppliers and Tafsili; classification tags on groups and leaves feeding notes and the related-party report | S |

### Phase K — Hardening (M, continuous)

Permissions beyond the defaults (user permissions on Tafsili groups and cost centers, sensitive groups such as
employees and shareholders); performance budget with a benchmark in the suite; Persian translation (the term
for a layer is «سطح»); documentation and a short training guide; stale-artefact clean-up (two old tables, saved
list settings, orphan custom fields); templates, recurring and summary vouchers (decide early, because they
change how rows carry Tafsili); holding-group tools (copy groups, leaves and layer templates between companies).

### Order and critical path

```
A ──► B ─┐                                                    T1 voucher register: design now,
 │       ├──► D ──► I-core ──► E ──► F                        gates B4's status rule, J3
 └──► C ─┘        └──► G ──► H ──► I-rest                     T2 identity, T3 fast entry: beside B to D
J starts at A6 and grows with every phase                      K continuous
```

Minimum to run a company natively (invoices, payments, cheques with correct Tafsili): **A + B + C + D +
I-core**, then E. Stock, assets, payroll, year end follow in any order after E; H is needed before the first
fiscal-year close of a native company; T1 and the correction document are needed before the first month-end of
a real office.

## 6. Definition of "native Iranian" (acceptance)

1. Every posting path in 3.1 either derives its Tafsili or has a screen; no voucher is refused for a value that
   can be derived. The native-flow matrix runs green with layered accounts.
2. A person leaf and its customer/supplier/employee cannot disagree where the company chose to check; the
   party-vs-leaf report is empty.
3. Every Iranian book and statement ties to the Moein totals, including the Tafsili level and its remainder.
4. A wrong Tafsili on a posted voucher, and duplicate persons, are fixed through an audited correction with a
   tie-out; no cancel-and-amend is needed for it.
5. A year-end close and the next year's opening preserve every Moein × tuple balance and the انتظامی balances,
   verified on a synthetic multi-year company.
6. A blank company reaches its first invoice, payment, cheque, stock receipt and payroll without manual
   account repair; an existing company loads its coding, persons, opening balances and open cheques from Excel
   and ties to its old trial balance.
7. Vouchers have a gapless numbered register with status, and print as a سند.
8. Cheque lifecycle from receipt to clearance posts with person + bank + cheque and prints.
9. The Iranian workspaces replace the foreign-region menus; the standard General Ledger is never the drill-through.
10. Performance and permission budgets are met; every ERPNext internal we rely on has a contract test.

## 7. Risks

* **ERPNext upgrades.** Documented hooks only where possible; the unavoidable internals (Process PCV function,
  stock `get_gl_entries`, the cost-center allocation order) are isolated and pinned by contract tests; the
  minor version is pinned per release.
* **Silent failures** in ERPNext's own scheduled and batch jobs (they catch, roll back and log): prevention
  first (derivation, default leaves, a pre-flight check), then the durable Tafsili Refusal Log the health check
  lists; every programmatic path gets a test.
* **Scale and concurrency.** The check runs once per GL row (0.005 ms warm); search at 100,000 leaves needs the
  indexed code (A5); bulk connection runs in background batches; numbering uses no locks and new leaves get
  random names, because the server's snapshot isolation fails locking reads of rows committed after the read.
* **Scope.** Treasury (I), stock (G) and the voucher register (T1) are each larger than everything before them;
  they are separate phases and tracks so they can be scheduled or cut without touching the core.
* **Data safety.** The correction document and the merge tools rewrite ledger rows; they run behind a
  preview, an approval, one transaction, an audit and a before/after tie-out.
* **Adoption.** The design adds concepts (type, group, layer, three behaviours, two dialogs). The defaults
  (Fill and check, Ask) and the dialogs are meant to hide them; the training guide and the Persian terms
  (سطح) are part of K.

## 8. Decisions

Settled by the owner on 2026-10-20 ("go with the recommendations"), with the standing principle that the
company decides and the system forces nothing, and the owner's description of the master model.

| # | Question | Decision |
|---|---|---|
| 1 | A typed person that contradicts the row's party | Refused when the connected group's behavior is Fill and check (the default); the company can choose Fill only or Off per group and master |
| 2 | One person who is both customer and supplier | One leaf with several references |
| 3 | Splitting a master over several groups (حقیقی/حقوقی, customer group) | The user chooses the group in the dialog, or per run of "connect many"; an automatic match filter belongs to the later opt-in automation (B7) |
| 4 | Accounts the system posts to by itself | A default leaf per layer that the company sets, and a per-layer choice for a master with no Tafsili account; advisory health check; nothing forbidden |
| 5 | Aging by a non-person layer | Deferred; the person ledger follows the party |
| 6 | Tafsili as item/warehouse on inventory | Supported, derived from the stock ledger; only on accounts the company gives such a layer |
| 7 | Payroll aggregated rows | No system rule; the health check advises where an employee layer cannot be filled |
| 8 | Cheques | Own documents in rahparvaz, each cheque a Tafsili account; the electronic registry (Sayad) is out of scope |
| 9 | Year end | Own Iranian year-end tool, Period Closing Voucher made Tafsili-aware underneath |
| 10 | Standard reports | Hide from menus and redirect drill-through; keep receivable/payable reports |
| 12 | Missing leaf at posting | Refuse with a one-click "create" where the user may; never create silently |
| 13 | The master model | Types are templates; groups have one row per connectable master; explicit connection in both directions through dialogs; one leaf per master per group, many masters per leaf; the system never creates groups |
| 14 | Opening a master's form | Created at once when a name is enough (with a checkbox to open the form); the master's own form opens when more is needed |

To confirm (the review changes them; the recommendation is the proposed one):

| # | Question | Proposal |
|---|---|---|
| 11 | Order of the phases | A → B ∥ C → D → **cheques (I-core)** → E; the voucher register (T1) designed now and delivered before the first real month-end. The domain review calls cheques and the voucher register go-live blockers |
| 15 | Automatic creation of leaves for imports and POS | Not in the first delivery (the dialogs, "connect many" and the refusal with its button cover it); a later opt-in (B7) |

## 9. Adjacent to Tafsili and tracked elsewhere

Iranian VAT and tax rules and the tax-office lists, the Moadian system, payroll calculation (daily-wage model,
insurance and tax tables), the financial-reporting templates and notes, quantity and currency tracking per
account (ERPNext keeps one currency per account, so a Moein with bank leaves is currency-homogeneous), summary
and template vouchers, the desk themes, and the data imports. They touch the same ledger, so each plan must
keep the native-flow matrix green.
