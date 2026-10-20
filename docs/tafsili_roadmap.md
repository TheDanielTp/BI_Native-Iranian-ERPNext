# Tafsili completion roadmap

Status: **decisions settled 2026-10-20, implementation not started.** Sections 1 to 3 describe what was found;
sections 4 to 9 are the plan; section 8 records the decisions (the company-decides principle and the
master-connection model of 4.3 came from the review with the owner). Companion to `tafsili_design.md`
(what is built) and `memorandum_design.md`.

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

### 4.1 Principles

0. **The company decides, the system forces nothing.** How many layers an account has, which groups and leaves
   it takes, whether a layer is mandatory, whether a group is connected to a master, what a default leaf is:
   all configuration the company owns. There are no system-wide rules that prevent or require a Tafsili for a
   type of account, no layer or group is created automatically, and chart/layer templates are offers the
   company may apply, never defaults. Health checks only **advise**; the only refusals are the ones the
   company's own configuration implies (a mandatory layer left empty, a leaf the account does not accept).
1. **The account decides.** Layers, scopes, mandatory flags (built) plus a **default leaf per layer** (new).
2. **One completion function.** `complete_values(company, account, explicit, context)` returns the layer
   values and the first unmet rule. The Journal/invoice validation (friendly, early) and the GL Entry hook
   (authoritative, late) both call it, so a programmatic document that would succeed at the GL cannot be
   refused earlier.
3. **Order of precedence:** (1) explicit value typed on the voucher; (2) derived from a master; (3) the
   layer's default leaf, or its only possible leaf; (4) otherwise refuse, with a message that names what was
   expected ("no Tafsili person for customer X: create it from the master or choose one").
4. **A typed value that contradicts the master is refused only when the connected group says so** (a switch
   on the group's source, on by default): customer X on the row but the leaf of Y. Party stays
   authoritative; the leaf follows.
5. **Two tiers, because of the merge key:**
   * **Tier 1, at the final GL row** (GL Entry `before_validate`): fills empty layers from keys that are in
     the merge key (party, cost center, project), from the account (bank account reverse lookup, default
     leaf) and covers every row ERPNext builds itself (round-off, offsetting, closing, exchange, reversals
     are skipped because they copy). No monkeypatching.
   * **Tier 2, while the voucher builds the row** (`get_gl_dict` extension, generalised to every posting
     doctype through `extend_doctype_class`): row-context layers (item, asset, warehouse) and typed
     columns, with the row-account match built in 1.2 item 3. Stock vouchers take warehouse and item from
     the Stock Ledger Entry.
6. **Masters can feed a group the company connects to them** (4.3); the sync creates, re-titles and, if the
   company asks, disables the leaves; the posting never creates a leaf and the system never creates a group.
7. **System accounts can be covered by a default leaf the company sets**, and an advisory health check lists
   accounts whose mandatory layers no source can satisfy. Nothing is forbidden.
8. **Reports read GL Entry only** (as built); Payment Ledger gets Tafsili columns only if a decision in 8
   asks for aging by a non-person layer.

### 4.2 New or changed pieces

| Piece | Description |
|---|---|
| `Account Tafsili Layer.default_leaf` | per-layer default (round-off, exchange, adjustment accounts); also fills a mandatory layer that has exactly one possible leaf, on the server |
| `tafsili/derive.py` | pure derivation: party→leaf (through `Tafsili Leaf Reference`), cost center, project, bank account (reverse lookup `Bank Account.account`), default; cached per request |
| GL Entry `before_validate` | fill-if-empty, conflict check, then the existing validation |
| Generalised posting extension | the Tier 2 extension on all posting doctypes, row-account map per child doctype |
| Group sources (child table of the group) | which masters feed the group, with a filter; see 4.3 |
| Master sync | hooks on insert, rename, status, company change, trash; bulk sync with preview; auto numbering per group |
| Setup health check | mandatory layers no source can fill; connected groups with unsynced masters; party/leaf mismatches; postings outside the rules |
| Tafsili-aware closing | Period Closing Voucher extension and an Iranian year-end tool |

### 4.3 Connecting masters to Tafsili groups (revised after review)

The first design gave a group one master type. That is too rigid: real groups mix masters (one «اشخاص»
group holding customers, suppliers and staff) and one master type is often split over several groups
(individuals and legal entities). The connection is therefore defined **on the group, as sources**, and is
entirely optional.

**Model**

* A group is **manual** (no sources) or **connected** (one or more sources). The company creates every
  group; the system never does. A connected group can still hold manually added leaves (shown as "not
  linked").
* A **source** (row of the group) = master doctype + filter + options: how the leaf code is made (next free
  number of the group with a start and width, or a numeric field of the master), whether the title follows
  the master, whether the leaf is disabled when the master is, and whether a row's Tafsili must match the
  master (the "keep in step" switch of principle 4). Employees are not disabled with the master by default;
  customers and suppliers are, because ERPNext itself refuses postings to a disabled party.
* The leaf keeps its `references` (master doctype and name). Customers, suppliers and items are global in
  ERPNext while Tafsili is per company, so a global master gets one leaf per company that has a matching
  group; per-company masters (employee, cost center, warehouse, bank account, asset, department, project
  with a company) only in their company. Tree masters get leaves for non-group nodes only.

**Routing: which group does a master go to?**

1. If the master has an explicit choice for the company (a Tafsili panel on its form: a group, an existing
   leaf, or "no Tafsili account"), that wins.
2. Otherwise the **first connected group of the company, by its connection priority, whose source matches**.
3. Otherwise no leaf. That is valid: not every master needs one.

So one master has one leaf per company by default; a second leaf (in another group) exists only by an
explicit choice. Assignment is **sticky**: once a master has a leaf it stays where it is even if the master's
fields later stop matching the filter; an unused leaf can be moved on request, a used one cannot (built rule).

**What happens with two groups for the same master**

| Situation | Result |
|---|---|
| Two groups both take all customers | The first by priority gets them; saving the second warns that it is shadowed and shows how many masters each would receive. Nothing is duplicated silently |
| Two groups with filters (individuals / legal entities) | Each customer goes to exactly one |
| A customer matches no group | No leaf; the sync preview lists it; a mandatory layer refuses with a one-click "create the Tafsili account" |
| The company wants Ali in both groups | Explicit extra assignment on Ali's form; derivation then picks the group the account's layer accepts (the layer's group order if both are accepted) |
| A manual group «مشتریان» next to a connected one | Left alone: it has no sources and its leaves are unlinked |

**Same entity in several masters** (Sepehr as customer and supplier, a person who is also an employee): never
matched by name. A second master joins an existing leaf only by an explicit choice, or through ERPNext's own
**Party Link** (customer ↔ supplier). The sync preview lists likely duplicates (same tax ID, same title) for
the user to link or ignore. One leaf then carries several references and every one of those parties derives
the same person.

**Lifecycle:** insert creates (or links); rename re-titles when the source says so; a change that stops a
master matching a filter changes nothing; disabling follows the source option; deleting a master removes its
leaf if unused, otherwise disables it; changing a source's master type is refused once linked leaves exist.
Creating a leaf **never makes the master's save fail**: a problem is logged, shown on the master and listed
by the sync; a posting that needs the leaf refuses with a clear message.

**Adoption (companies that already have leaves and no masters):** a tool that links existing leaves to
existing masters (matches by title and tax ID, shown for confirmation) and one that creates masters from
leaves (customers, suppliers, employees from a chosen group), so a company can move to connected groups
without re-entering its Tafsili list. Connecting a group never touches its existing leaves.

**Derivation** (phase A) reads the same model: for a row on account A, each layer's groups are tried in the
layer's group order; a connected group derives from its source (party for customer/supplier/employee,
`cost_center`, `project`, the account's Bank Account, later item/asset/warehouse) by finding the master's
leaf in that group. Explicit values win. ERPNext allows a party only on receivable, payable and equity (or
untyped) accounts, so a person layer on any other account is typed by the user, or filled from a default.
Accounts typed Receivable or Payable need a party in ERPNext; a company that wants Tafsili persons without
customer masters leaves those accounts untyped.

## 5. Roadmap

Sizes are relative: S about one working session, M two to three, L four to six, XL more.
Every slice ends with its own tests (SQL cross-checks, the native-flow matrix, the existing reconciliation
suites) and a commit; no slice leaves the suite red.

### Phase A — Derivation core (L), prerequisite for everything

| Slice | Content | Size |
|---|---|---|
| A1 | Layer default leaf (set by the company) and single-leaf fill: field, editor, validation, server fill | S |
| A2 | `derive.py` and the GL Entry `before_validate` hook (party, cost center, project, bank account, default); conflict rule; JE/invoice validation call the same completion | M |
| A3 | Hook hygiene: skip flags for stock repost and `from_repost`, Period Closing exemption, immutable ledger, post-submit Tafsili edits trigger a repost, reversals | M |
| A4 | Advisory health check and audit reports: postings outside the rules (the audit run for this review), mandatory layers no source can fill, party-vs-leaf mismatches. Nothing here blocks | S |
| A5 | The native-flow matrix test: one table-driven suite, one case per posting path of 3.1, run with layered accounts; starts with the paths that already exist and grows with each phase | M |

### Phase B — Masters (L), parallel with C

| Slice | Content | Size |
|---|---|---|
| B1 | Group sources and routing (4.3): the source child table, connection priority, filter, code policy, per-master choice, shadow warning | M |
| B2 | Sync engine: hooks (insert, rename, status, company change, trash), one leaf per company for global masters, background bulk sync with preview, log and retry; a failure never blocks the master's save | L |
| B3 | Master side: Tafsili panel on the master forms (leaf, choose group/leaf, exclude), leaf ↔ master links, balance in the master's dashboard | S |
| B4 | Adoption: link existing leaves to masters, create masters from leaves, likely-duplicate list, Party Link use | M |
| B5 | Maintenance: Excel import/export by `group/leaf` code, duplicate merge (guarded ledger rewrite), move an unused leaf | M |
| B6 | Account tools: copy a layer setup between accounts, apply to a subtree, optional layer templates the company may apply | M |

### Phase C — Onboarding (L), parallel with B

| Slice | Content | Size |
|---|---|---|
| C1 | Iranian standard chart template (generic coding with levels, account types and roles, group 9 for انتظامی; Tafsili layer templates are optional offers, never applied by default) | L |
| C2 | Account-roles tool: map any chart to ERPNext's required types and company defaults, with a native-flow readiness checklist | M |
| C3 | Company wizard: chart, roles, Jalali fiscal year per company, cost centers, optional Tafsili groups the company chooses to connect, accounting settings | M |
| C4 | Run the generic tools on the existing companies (no company-specific code) | S |

### Phase D — Payment Entry and bank flows (L), the next item you named

| Slice | Content | Size |
|---|---|---|
| D1 | Payment Entry screen: party and bank/cash rows derived and shown, header layers for the cases that need typing, deduction and tax columns, internal transfer both sides, advances | L |
| D2 | Payment Request, Payment Reconciliation and its jobs, Bank Reconciliation quick create, bank-transaction matching | M |
| D3 | Mode of Payment defaults (bank/cash default leaf), cheque reference fields kept for phase I | S |
| D4 | Extend the matrix: all Payment Entry types and auto rows | S |

### Phase E — Sales and purchase documents (L)

| Slice | Content | Size |
|---|---|---|
| E1 | Purchase Invoice item, tax, TDS and advance rows; header derived | M |
| E2 | Sales Invoice remaining rows (discount, deferred, asset disposal, loyalty, write-off, round-off, POS payments); returns and credit notes copy the original | M |
| E3 | POS closing, Subscription, Opening Invoice tool fields, Invoice Discounting, Dunning, Journal Entry Template with layers | M |
| E4 | Deferred release carries Tafsili correctly; failures surface instead of vanishing | S |

### Phase F — HR and payroll accounting (M), aligned with the separate payroll design

Employee leaf through B2 (never auto-disabled; Employee Transfer moves the leaf's company); Payroll Entry
accrual/employer-contribution/bank JEs (cost-center layers on expense accounts, per-employee mode when the
payable carries an employee layer, insurance and tax payable per authority or period); Expense Claim,
Leave Encashment, Gratuity, Employee Advance and the HRMS payment entry; Full and Final; payroll batch
failure behaviour (a refused row must not roll back the whole slip run silently).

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
| H1 | Period Closing Voucher (classic and Process PCV) grouped by Tafsili; Account Closing Balance gets the layer columns | M |
| H2 | Iranian year-end tool: temporary accounts → summary; closing document (اختتامیه); opening document (افتتاحیه) with Tafsili and انتظامی; document kinds set; rerunnable and reversible; ties out per account and layer | L |
| H3 | Fiscal-year checks per company (Jalali years, freeze dates, company-specific years) | S |

### Phase I — Treasury, the Iranian-specific instruments (XL)

| Slice | Content | Size |
|---|---|---|
| I1 | Cheque book, received cheque, issued cheque (Sayad number, bank, due date, status) as a Tafsili group connected to the cheque documents | M |
| I2 | Lifecycle documents (receive, deposit/collect, return, endorse, pay, bounce, cancel) posting through the existing vouchers with person + bank + cheque | L |
| I3 | Cheque reports and the due-date calendar (Jalali) | M |
| I4 | Cheque print (template fixed, Persian words, Jalali date) | M |
| I5 | Promissory notes, guarantee links to the انتظامی ledger, petty cash (تنخواه) per custodian | M |
| I6 | Bank reconciliation by bank leaf | M |

### Phase J — Reports, prints, navigation (L), starts early, finishes last

| Slice | Content | Size |
|---|---|---|
| J1 | Quick wins: reconciling row in the Tafsili trial balance; drill-through to our ledger from every screen; party-vs-leaf and out-of-rule reports (from A4) | M |
| J2 | New reports: Tafsili trial balance by level, person statement, Moein × Tafsili matrix, aging by person, bank balances per bank leaf, cost-center/project results, Iranian cash-flow statement | L |
| J3 | Print formats: سند حسابداری, legal books, invoice formats, Jalali and Persian words | L |
| J4 | Navigation and dashboards: Iranian workspaces, hide foreign-region items, Iranian charts | M |
| J5 | Standard-report policy applied; Process Statement of Accounts for suppliers and Tafsili | S |

### Phase K — Hardening (M, continuous)

Permissions (user permissions on Tafsili groups and accounts, who may create leaves, change layer setups);
audit trail for layer-setup changes; performance budget (100k leaves, a million GL rows, posting overhead per
GL row, search latency) with a benchmark in the suite; Data Import resolving `group/leaf` codes; Persian
translation completeness; documentation and a short training guide; stale-artefact clean-up (two old tables,
saved list settings, orphan custom fields).

### Order and critical path

```
A ──► B ─┐
 │       ├──► D ──► E ──► F
 └──► C ─┘        └──► G ──► H ──► I
J (starts at A4, grows with every phase)      K (continuous)
```

Minimum to run a company natively (invoices and payments with correct Tafsili): **A + B + C + D**, then E.
Stock, assets, payroll, year end and treasury follow in any order after E; H is needed before the first
fiscal-year close of a native company.

## 6. Definition of "native Iranian" (acceptance)

1. Every posting path in 3.1 either derives its Tafsili or has a screen; no voucher is refused for a value
   that can be derived. The native-flow matrix runs green with layered accounts.
2. A person leaf and its customer/supplier/employee cannot disagree; the party-vs-leaf report is empty.
3. Every Iranian book and statement ties to the Moein totals, including the Tafsili level and the "no
   Tafsili" remainder.
4. A year-end close and the next year's opening preserve every Moein × layer balance and the انتظامی
   balances, verified on a synthetic multi-year company.
5. A blank company reaches its first invoice, payment, stock receipt and payroll without manual account
   repair: the wizard produces the chart, roles, defaults and layers.
6. Cheque lifecycle from receipt to clearance posts with person + bank + cheque and prints.
7. The Iranian workspaces replace the foreign-region menus; the standard General Ledger is never the
   drill-through.
8. Performance and permission budgets of phase K are met.

## 7. Risks

* **ERPNext upgrades.** The plan uses documented hooks (`doc_events`, `extend_doctype_class`) and avoids
  monkeypatching where possible; the two unavoidable spots (Process PCV function, stock `get_gl_entries`)
  are isolated and covered by tests. Pin the ERPNext minor version per release.
* **Silent failures** in scheduled jobs: every programmatic path gets a test that fails loudly, and the
  health check lists what the jobs logged.
* **Scale.** The GL hook runs once per GL row; the derivation is cached per request and benchmarked in K.
* **Scope.** Treasury (I) and stock (G) are each larger than everything before them; they are separate
  phases so they can be scheduled or cut without touching the core.
* **Data safety.** Merge tools (B4) rewrite ledger rows; they run behind a preview, a transaction and a
  before/after reconciliation, or are left out.

## 8. Decisions

Settled by the owner on 2026-10-20 ("go with the recommendations"), with the standing principle of 4.1 item 0.

| # | Question | Decision |
|---|---|---|
| 1 | A typed person that contradicts the row's party | Refused **when the connected group's "keep in step" switch is on** (default on); the company can turn it off per source |
| 2 | One person who is both customer and supplier | One leaf with two references |
| 3 | Splitting a master over several groups (حقیقی/حقوقی, customer group) | A filter on each group source (4.3) |
| 4 | Accounts the system posts to by itself | A **default leaf per layer that the company sets**; advisory health check; nothing forbidden |
| 5 | Aging by a non-person layer | Deferred; the person ledger follows the party |
| 6 | Tafsili as item/warehouse on inventory | Supported, derived from the stock ledger; only on accounts the company gives such a layer |
| 7 | Payroll aggregated rows | No system rule. An employee layer on a payroll account is the company's choice; per-employee payroll posting is a setting the company turns on, and the health check advises where an employee layer cannot be filled |
| 8 | Cheques | Own documents in rahparvaz, each cheque a Tafsili account; electronic registry (Sayad) out of scope |
| 9 | Year end | Own Iranian year-end tool, Period Closing Voucher made Tafsili-aware underneath |
| 10 | Standard reports | Hide from menus and redirect drill-through; keep receivable/payable reports |
| 11 | Order | A → B ∥ C → D → E |
| 12 | Missing leaf at posting | Refuse with a one-click "create"; never create silently |

Proposed during the review of the master connection (4.3); they follow from it and will be applied unless
vetoed:

| # | Question | Proposal |
|---|---|---|
| 13 | Routing when several groups could take a master | First matching group by priority; one leaf per master per company unless the user explicitly adds another |
| 14 | A failure creating a leaf | Never blocks the master's save; logged, shown on the master, listed by the sync |
| 15 | Companies that already have leaves | Adoption tools in phase B (link leaves to masters, create masters from leaves) |
| 16 | The system creating groups | Never; the company creates and connects them (a wizard may offer, on an explicit click) |

## 9. Adjacent tracks, not part of this plan

Iranian VAT and tax rules, the Moadian system, payroll calculation (daily-wage model, insurance and tax
tables), the financial-reporting templates and notes, the desk themes, and the data imports. They touch the
same ledger, so each plan must keep the native-flow matrix green, but they are tracked in their own designs.
