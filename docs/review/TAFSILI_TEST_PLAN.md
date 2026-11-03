# Tafsili verification — test roadmap

Branch `claude/tafsili-verification` (worktree `.claude/worktrees/tafsili-verification`, cut from `refactor/live` a7d88f2).
Written 2026-11-03. Owner's request: review and test every Tafsili implementation in the system, check it is built the way it was
intended and that nothing is missing, using test data in the test companies. This document is the plan; `TAFSILI_TEST_RESULTS.md`
(next to it) records what was run and found.

## 1. Rules of engagement

| Rule | Why |
|---|---|
| Only new files in my worktree: `rahparvaz/tests/tafsili_verification/` and `docs/review/`. No edits to `tafsili/`, `register/`, hooks, patches, DocType JSON, `fa.csv`. | Those files are owned by the audit session (its step 7 fixes Tafsili code). |
| Bugs found are **reported** to the audit session with their mechanism, not fixed by me. | Agreed 2026-11-03. |
| No `migrate`, `build`, `clear-cache`. | Only the audit session deploys. |
| Rolled-back checks run through my own runner (`run_checks.py`, one `frappe.db.rollback()` after each check) with `PYTHONPATH=<my worktree>`. | Same pattern as the review session; nothing is left behind. |
| Persistent data only in **one new company** whose name contains «آزمایشی» (`شرکت آزمایشی تفصیلی کامل`). Never in the four existing companies. Created only after the audit session says "go". | Their snapshots of live companies skip «آزمایشی» companies; their count-based tests use the old test company. |
| Real companies (Veresk, the fund): **read-only** invariants only (SQL reconciliations), never a write. | Real data is precious. |
| No `rahparvaz.register.*` runs while the audit session is deploying. | Agreed. |
| Never run two DB-touching runs at once; never edit Python in the worktree while a run reads it. | Corrupts results. |

## 2. What "built the way we intended" is measured against

1. `docs/design/tafsili_design_v2.md` (v2.2) §1 principles P0–P9, §2 data model, §3 connections, §4 posting (stages A/B/C, completion
   steps 0–6, special cases), §5 screens, §6 integrity, §7 correction, §8 reports/invariant/health, §9 security/performance/upgrade.
2. Its **walkthroughs W1–W15** (§10) and the chief accountant's **acceptance questions Q1–Q10** (§14).
3. `docs/tafsili_roadmap.md` phases A–K and the per-slice claims in `docs/tafsili_implementation_log.md` ("Built / Tested / Compared").
4. The live behaviour of what was built since: Payment Entry (D1), opening import (C4), cheques, voucher register (T1), identity (T2),
   year-end (H2), Purchase Invoice rows (E1), person card (J2a).
5. Principles fixed by the owner: the company decides structure; no company-specific code; Persian terminology; no notes feature.

Each requirement gets an ID `R-<group>.<n>`. A requirement is **covered** only if a check *asserts* it (a check that merely runs the
code does not count) and I have seen that check pass in this session.

## 3. Requirement groups, what exists, what is missing (hypotheses to prove or kill)

Legend — E: existing checks (module.function); G: suspected gap → new check id `V-…`.

### R-A Data model and schema (design §2, §6 numbering, §6 migrations)
- A1 Tafsili Type/Group/Group Master/Leaf/Leaf Reference/Connection Skip fields, defaults, permissions, `track_changes`. E: `test_schema_v2`. G: permissions per role and `track_changes` flags asserted from the DocType meta (V-A1).
- A2 Leaf code numbering: auto/manual, widths, leading zeros, optimistic numbering with retry, random names, `code_number`, `title_key`, full-text index. E: `test_schema_v2.run_leaf_code_check`. G: **real** concurrency (two connections creating leaves in one group) (V-A2); leading-zero and Persian-digit codes through the API (V-A3).
- A3 Unique constraints and indexes present on the live DB (names, columns) and surviving a migrate. E: `run_constraint_check`. G: introspect `information_schema` for every constraint/index listed in design §2.3 (V-A4).
- A4 Layer columns: `tafsili_1..4` + `tafsili_auto` on GL Entry, JE Account, SI Item/Taxes, PI Item/Taxes, PE Deduction/Advance Taxes, header columns on SI/PI/PE, memorandum rows. Raising `max_layers` to 5–8 adds columns everywhere. E: layer schema in `test_layers`. G: assert every column exists on every doctype for layers 1..max, incl. raising `max_layers` (V-A5, rolled back is impossible for DDL → run on the throw-away doctype set only, or inspect-only; decision in §5).
- A5 Patches idempotent and ordered (`check_tafsili_codes`, `migrate_tafsili_to_layers`, `upgrade_tafsili_schema`, `backfill_tafsili_title_keys`). E: `run_migration_check`. G: run each patch's `execute()` twice in a savepoint, counts equal (V-A6).

### R-B Account layer configuration (design §2.2, roadmap B6)
- B1 Validation of the editor data: layer numbers contiguous?, target group of another company, duplicate targets, scope ALL / ONLY (with leaves) / EXCEPT?, mandatory flag, group accounts, disabled accounts, memorandum accounts, an account that is a group. E: `test_layers.run_account_validation_check`. G: full matrix (V-B1).
- B2 Per-layer settings: default leaf (validated: allowed, same company, enabled), `if_master_has_no_leaf` (Refuse/Use default/Leave empty), `auto_fill_single`. E: `test_completion`. G: validation messages of default leaf; policy × master-has-leaf grid through a real voucher (V-B2).
- B3 Tools: copy layers, apply below a group account, inherit on create (opt-in), add-every-group-of-type. E: `test_account_tools`. G: permission of each tool for each role (V-B3).
- B4 Guards: account merge guard, rename of an account used in layers (`before_rename_account`), deleting an account/group/leaf in use, changing a layer in use, group company change, leaf move. E: `test_layers.run_merge_check/run_usage_check`. G: rename and delete matrix (V-B4).
- B5 Preflight: a layer becoming mandatory on a system account warns/refuses. E: `run_preflight_check`. G: every Company default account type (round-off, exchange gain/loss, write-off, stock adjustment, …) (V-B5).

### R-C Rule engine and completion (design §4.1–4.2, 68-case model)
- C1 Model cases through the real engine. E: `test_completion.run_model_cases`.
- C2 Resolvers: party, cost center, project, bank account (strong/weak), **cheque**; **no** resolver for Item/Warehouse/Asset/Department (connectable, never derived). G: assert that connecting those masters changes no posting (V-C1).
- C3 Typed vs automatic bits, copy/amend recompute, edited automatic cell becomes typed. E: `test_stages`, `test_completion.run_editor_cases`. G: grid for each voucher doctype (V-D*).
- C4 Contradiction rules A (typed leaf belongs to another master of the same doctype) and B (typed leaf in the candidate's group with another leaf), weak sources never contradict, behaviours Fill-and-check / Fill-only / Off. G: behaviour grid (V-C2).

### R-D Posting stages A/B/C and special cases (design §4.3–4.4) — the **voucher matrix**
Existing: JE (`test_entries`, `test_stages`, sample_data lifecycle/multi-currency/inter-company), SI, PI (item/tax rows), PE (sides, deductions), native flows 2 (POS write-off, reconciliation, credit note), `test_matrix` (invoice lifecycle, returns, receipts).
Missing (G) — each becomes `V-D<n>`, for every posting document type that can exist on this site (ERPNext + HRMS are installed):
- JE voucher types: Journal, Bank, Cash, Credit Card, Debit Note, Credit Note, Contra, Excise, Write Off, Opening, Depreciation, Exchange Rate Revaluation, Exchange Gain or Loss, Deferred Revenue/Expense, Closing Entry, Account Closing Entry; JE > 100 rows (background submit) with a refusal at row 101; JE templates; inter-company; multi-currency.
- Sales Invoice: return, POS, deferred revenue release, advance allocation, discount, rounding/round-off, tax rows incl. withholding, inter-company, loyalty, asset disposal; Purchase Invoice: update-stock, return, advances, TDS, landed cost, expense account vs stock account rows, deferred expense.
- Payment Entry: every payment type incl. foreign currency, multi-invoice, advance, write-off difference, deductions and taxes, cheque; Payment Reconciliation (with exchange gain/loss JE); Payment Request; Bank Transaction reconciliation voucher creation.
- Stock: Purchase Receipt, Delivery Note, Stock Entry (all purposes), Stock Reconciliation, Landed Cost Voucher (rows built by stage C only: warehouse/item are not resolvers → expect fill from cost center/default leaf or refusal logged).
- Assets: depreciation schedule JE, asset disposal, asset repair/capitalization.
- HRMS: Expense Claim, Salary Slip/Payroll Entry (payroll accounting phase F is **not built** — expectation: employee-party rows derive the person via party; rows without a derivable value on a mandatory layer are refused/logged, never silently posted wrong).
- Period Closing Voucher (native), Exchange Rate Revaluation (native), Process Deferred Accounting, Subscription/Dunning, Invoice Discounting, Repost Accounting Ledger and Repost Item Valuation, Journal Entry copy/amend/cancel, cancellation with immutable-ledger mode ON.
- Special cases: cost-center allocation (stage A defers, each part derives at C), offsetting rows (accounting dimension), merge key (`_skip_merge`), post-submit edit of cost center/project (`before_update_after_submit`), three repost flags, Payment Ledger keyed by party, Journal Entry party-first validation order.
For each: submit → assert the GL tuple per row; cancel → mirror rows copy the original; amend/copy → recompute; repost → reproduces stored values; the invariant (R-H1) holds afterwards.

### R-E Connections, lifecycle, bulk (design §3, roadmap B1–B3)
- E1 Registry masters (Customer, Supplier, Shareholder, Employee, Cost Center, Project, Bank Account, Item, Warehouse, Asset, Department, Cheque): lifecycle hooks on **every** one (title follows, merge guard, delete drops connection, rename, company change, disable ↔ leaf state). E: `test_connection` (hook presence, Customer paths). G: run the lifecycle for each registry master (V-E1).
- E2 Dialog data (`connection_targets`, `apply_connection`), default group, similar accounts, same-person confirmation, per company blocks, skip records, **permission** (user who cannot create leaves). E: `test_connection`. G: W7, W9 (customer shared by two companies), skip semantics (V-E2).
- E3 Leaf side: create a master at once vs hand over its form, link, quick entry wrapper, `process_after_insert`. E: `run_leaf_side_check`. G: every master doctype the registry can create (V-E3).
- E4 Bulk: connect/disconnect many, create masters from leaves, link by title, background worker, cancel, retry, preview. E: `test_bulk` (BACKGROUND flag, no real queue). G: one real worker run through the queue on a small set + W10 volume (50,000 masters is **not** run; run 5,000 and extrapolate) (V-E4).
- E5 Excel by code: export/import, dry run, leading zeros, Persian digits. E: `test_excel`. G: errors per row, big file, conflicting codes (V-E5).

### R-F Correction, merge, move (design §7, W15)
- E: `test_correction` (replace, blocked lines, merge, move, header rules, role/reversal, partial/repost, memorandum).
- G: immutable-ledger mode (reversing + new rows), voucher register status gate (Permanent needs the changer, Final blocked) **with Tafsili in play**, correction of PE/PI rows, cheque vouchers, year-end vouchers, three years of history volume (V-F1..F4), period closed / frozen date, tie-out per account-layer-leaf.

### R-G Health, refusal log, advisories (design §8, P7–P8)
- E: `test_health`, `run_refusal_log_check`. G: each of the 12 health checks has a positive and a negative case on synthetic data; the refusal log is written after rollback for scheduled/batch-style documents (deferred accounting, depreciation, POS closing) and listed (V-G1..G2).

### R-H Reports and invariants (design §8)
- H1 **Invariant**: per account with layers, Σ(leaf balances in a layer) + postings with no value = account balance — for every layered account of every test company, and read-only on the real companies. E: partly in `test_health.run_remainder_check`. G: universal invariant sweep (V-H1) — the single most valuable check.
- H2 Iranian Accounting Ledger (Kol / Moein / Tafsili / Journal modes, Tafsili filter, opening vs in-range, show-opening switch, party columns, source-number, balance sign column), Iranian Trial Balance Tafsili level with remainder row, Journal Entry print, Voucher Register print with tuples, Person Card, Cheque statement/forecast, memorandum ledger report. E: `test_ledgers.run_complete_reconciliation_suite`, trial balance smoke + IntegrationTests. G: reconcile every mode against raw SQL on the new company's corpus, including layers 2–4 and memorandum rows (V-H2..H4).
- H3 Statements (financial position, P&L, comprehensive income) unchanged by Tafsili columns and by closing/opening documents. G: before/after comparison (V-H5).

### R-I Cheques, register, identity, year end, opening (the later slices)
- Cheque: all 7 steps × both types, undo, cancel rules, opening cheques, reconcile, Tafsili person×cheque×bank tuples, settings refusals. E: `cheque.test_*`. G: repost/correction of cheque vouchers; cheque leaf renamed/disabled mid-life; cancellation of the first voucher with later steps (V-I1..I3).
- Register: numbering across *every* voucher type in R-D (document number appears for each), guards vs Tafsili Correction, print with tuples. E: `register.test_*`. G: numbering coverage of the whole R-D matrix (V-I4).
- Year end: step 1–3 with person, cost center, project, **cheque** and memorandum tuples, carry choices, foreign currency, reversal, register Final. E: `test_year_end`. G: all 4 layers populated, party rows, cheques open at year end, reversal after a post-close correction (V-I5).
- Opening import: sheet → tuples → tie-out per leaf; party rows; unbalanced; P&L refused. E: `tafsili.test_opening`. G: 4-layer tuples and 200+ rows chunking (V-I6).
- Identity & person card: E exists; G: person card on a person with Employee + Shareholder roles, multi-company (V-I7).

### R-J Importers
- Nosa/Behandish/fund-SQL importers write Tafsili with `skip_tafsili_validation`; the standard Data Import does **not** (design §4.3). E: `test_nosa_xml` (parsing). G: end-to-end import of a synthetic Nosa file into the new company, then the invariant; Data Import of a Journal Entry CSV refuses a bad leaf (V-J1..J2).

### R-K Security and permissions (design §9, acceptance Q10)
- Roles: Accounts Manager, Accounts User, Auditor, Sales User, Purchase User, a user with **no** accounts role, a branch accountant limited by User Permission on Cost Center. G: for each whitelisted function in `tafsili/api.py` (37), `connection`, `bulk`, `correction`, `register`, `cheque`, `year_end`, `person_card`: permission check present (call as a user without rights → PermissionError). E: partial (`run_permission_check`, `test_security_checks`). (V-K1..K3)
- Audit trail: `track_changes` and version entries on Account/Type/Group/Leaf/Correction.

### R-L Performance and concurrency (design §9)
- Posting overhead per GL row, 100-row JE insert/submit, leaf search at 100,000 leaves, bulk connect 5,000, ledger of a leaf with 100,000 postings (report limit), register numbering under parallel posting. E: `test_search` benchmark, `test_register_concurrency`. G: the rest with thresholds from design §9 (V-L1..L4).

### R-M UI (design §5, roadmap B2)
Browser checks with the built-in browser on the new company (the grids are JS-driven; server tests cannot see them):
JE grid (layer columns appear per account, derive on party/cost-center change, typed code `9501/1001` and Persian digits resolve, quick-create button), SI/PI/PE forms (header + row columns, both PE sides), Account form layer editor (+ copy/apply tools), Tafsili Group/Leaf/Type forms and master dialogs (new master → dialog; new leaf → mirror dialog), Correction form (preview, blocked lines), Bulk Run form, Company dialogs (opening, cheques), Cheque form, voucher forms register banner, ledger report filters and drill-down, trial balance Tafsili level. Plus the existing node tests (`npm test`). (V-M1..M10, screenshots recorded.)

### R-N Hygiene
- Every `_()` / `__()` string in Tafsili modules has a Persian row in `fa.csv` (static scan) (V-N1); no stray debug flags (`skip_tafsili_validation`, `tafsili_mirror`) left set after use (V-N2); contract list of design §9 (each ERPNext internal) mapped to a contract check — missing ones added (V-N3); every `doc_events`/hook entry for Tafsili resolves to a callable (V-N4).

## 4. Test data design

**Rolled-back worlds** (existing `World`/`ChequeWorld`, plus mine): built per check inside the runner's transaction. No residue.

**Persistent company** `شرکت آزمایشی تفصیلی کامل` (abbr `آتک`), IRR, fiscal years of the *calendar-style test year* and the next, created only after "go":
- Chart: a small Iranian chart with 1-digit Kol, 2-digit Moein levels and every account type we need (cash, bank ×2 incl. a USD bank, receivable, payable, notes receivable/payable/in-collection/returned, stock, fixed asset + accumulated depreciation, tax payable/receivable, withholding, equity, retained earnings, P&L summary, closing/opening, income ×3, COGS, expense ×6, round-off, write-off, exchange gain/loss, stock adjustment, a memorandum group 9).
- Layer scenarios on accounts (one account per scenario so every rule is reachable): single mandatory, single optional, multiple mandatory, mixed, alternative groups, ONLY-selected, EXCEPT?, manual-only, default leaf, `auto_fill_single`, 4 layers deep, foreign-currency account with layers, memorandum account with layers.
- Groups/types: persons (Customer, Supplier, Employee, Shareholder in one group + an individuals/legal-entities split), cost centers, projects, banks, cheques, items, warehouses, assets, departments, a manual group, a group of another company (negative), a disabled group.
- Masters: ≥ 30 customers/suppliers (some sharing national codes), employees with HRMS records, 5 cost centers with one allocation, 3 projects, 2 bank accounts, 6 items, 2 warehouses, 1 asset category + assets, departments.
- Document corpus (one of each type listed in R-D, dated across two fiscal years, some cancelled/amended/reposted/corrected), cheques in every status, a year-end run, opening import.
- Users: one per role in R-K.
A **second** persistent company (`شرکت آزمایشی تفصیلی دوم`) for multi-company cases (shared customer, inter-company JE, leaf-in-other-company refusals).
The builder is idempotent (`build_world.ensure_world()`), prints what it created, and a teardown note says how to remove the companies.

## 5. Execution order (each tier ends with a results entry; bugs go to the audit session as they are found)

| Tier | Content | Where it runs | Output |
|---|---|---|---|
| 0 | Baseline: the 52 existing checks (without `register.*` until told) | rolled back | pass/fail list, pre-existing failures named |
| 1 | Static: hooks resolve, strings translated, contract list vs `test_contract`, DocType meta (permissions, track_changes, indexes), whitelisted-function permission scan | read-only | gap list, V-N*, V-K1, V-A1/A4 |
| 2 | Engine and configuration: R-A, R-B, R-C grids | rolled back (new worlds) | V-A*, V-B*, V-C* |
| 3 | **Voucher matrix** R-D (largest tier) | rolled back, then replayed once in the persistent company | V-D* |
| 4 | Lifecycle/correction/health: R-F, R-G, R-E | rolled back + persistent | V-E*, V-F*, V-G* |
| 5 | Later slices: R-I, R-J | rolled back + persistent | V-I*, V-J* |
| 6 | Reports and invariants: R-H, including the **read-only** sweep on the real companies | persistent + read-only | V-H* |
| 7 | Security, performance, concurrency: R-K, R-L | rolled back + threads | V-K*, V-L* |
| 8 | UI: R-M in the browser | persistent company | screenshots, V-M* |
| 9 | Walkthroughs W1–W15 and acceptance Q1–Q10 re-run **as scenarios** on the persistent companies, answered yes/no with evidence | persistent | scenario table |
| 10 | Full regression: baseline again plus all V-* | rolled back | final table |

## 6. Recording and reporting

- `TAFSILI_TEST_RESULTS.md`: one row per requirement ID: status (✔ verified / ✘ defect / ◐ partly / ⚠ not buildable here), the check that asserts it, and evidence (command, output line).
- Defect format sent to the audit session: file:line, mechanism, minimal reproduction (the V-* check id), expected vs actual, severity (data wrong / posting refused wrongly / posting accepted wrongly / UX / performance).
- A requirement the design promises but the code lacks is a **gap**, listed separately from defects (e.g. payroll accounting phase F is not built: documented, not a defect).
- The final message to the owner: what is verified, what is broken, what is missing, what I could not test and why.

## 7. Stop conditions

I stop and ask the owner before: anything that writes to a real company, any DDL on the live site (raising `max_layers`), a change to files I do not own, creating more than the two named persistent companies.
