# Tafsili verification — results (interim, 2026-11-03)

Plan: `TAFSILI_TEST_PLAN.md`. Branch `claude/tafsili-verification`. Checks live in `rahparvaz/tests/tafsili_verification/`.
Runner: rolled-back checks with `run_checks.py` (rollback after every check), persistent data only through `run_persist.py` in the
company `شرکت آزمایشی تفصیلی کامل` (and nothing in the four older companies).

## 1. Baseline of the existing checks (code at refactor/live a7d88f2)

48 of 51 entry points pass (register checks excluded while the audit session deployed).

| Failing | Verdict |
|---|---|
| `tafsili.test_stages.run_all` | Test defect, already known: `run_post_submit_check` shadows the helper `_group` (TypeError). Not a product defect. |
| `financial_reporting.test_filters.run_all` | Known: the fund's profile layout hides NP_CONT. Not Tafsili. |
| `financial_reporting.test_views.run_all` | Passes alone (45.8 s). In the sequence it failed with «SAVEPOINT nature does not exist» right after `test_filters` failed: a failed check leaves its savepoint state behind. Runner artefact, not a product defect. |

## 2. Requirement status

✔ verified by a check I ran · ✘ defect · ◐ partly / open · — not yet run

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| R-A | Schema, constraints, numbering | ✔ existing `test_schema_v2` (baseline); — real concurrency, information_schema introspection | |
| R-B1 | Account layer editor server rules (13 refusals + valid setups of every scope, two layers, group account) | ✔ | `test_configuration.run_editor_matrix_check` |
| R-B2 | Per-layer settings (default leaf validity, policy needs a default, unknown policy) | ✔ | `run_layer_settings_check` |
| R-C | Completion model (68 cases) and stages | ✔ existing; ✔ auto_fill_single picks the only leaf of a manual group (a one-leaf manual group is *not* refused) | `test_voucher_matrix.run_purchase_receipt_refusal_check` needed two leaves |
| R-D | Voucher matrix: Purchase Receipt, Delivery Note, Stock Entry (receipt/issue), Stock Reconciliation, POS invoice, deferred-revenue invoice on layered accounts: tuples derived from the cost center at stage C, cancellation nets to zero per tuple, invariants not worsened | ✔ | `test_voucher_matrix` (7 checks) |
| R-D | Mandatory layer nothing can fill on stock accounts → refused naming the account | ✔ | `run_purchase_receipt_refusal_check` |
| R-D | Expense Claim, payroll, assets/depreciation, Period Closing Voucher (native), Exchange Rate Revaluation, landed cost, Repost Item Valuation, offsetting dimension rows, post-submit edit of SI/PI/PE | — pending (audit's H-8 landed; test after migrate) | |
| R-E1 | Master lifecycle (connect through the product API, retitle follows, rename keeps the connection, delete drops the reference and keeps the leaf, duplicate and wrong-group refusals): Customer, Supplier, Cost Center, Project, Item, Bank Account | ✔ | `test_master_lifecycle` |
| R-E1 | same for Warehouse, Department, Shareholder | ◐ **open**: Warehouse and Department end with the reference still on the old name after a title change/rename (ERPNext renames these on title change and adds the company abbreviation); Shareholder passes alone but fails after the others in one process. Needs a focused re-run after the audit's migrate to decide product defect vs test artefact. | |
| R-F | Tafsili Correction under ERPNext's immutable ledger | **GAP G-F1**: design §7 promises reverse-and-repost; the code refuses explicitly («not supported yet»). Safe, documented, not built. | `run_immutable_ledger_correction_check` pins today's refusal |
| R-H1 | Invariants: no stray layer value, no leaf of another company, nothing outside today's rules, cancelled vouchers net to zero per tuple, JE row = ledger row | ✔ on all four companies incl. the real ones (fund 106,817 live rows: all zero; Veresk 2,450 rows: zero; 3 cancelled vouchers off by 1.35 / 2.25 / 1.19 rial = imported fractions rounded on reversal, not Tafsili) | `invariants.sweep_all` (read-only) |
| R-H2 | Tafsili ledger of every person leaf, Moein ledger, Journal and the Tafsili trial balance (with remainder row and total) against independent SQL | ✔ | `test_report_reconciliation` (3 checks) on the new company |
| R-K1 | Whitelisted entry points vs users without rights | ✘ see §3 | `test_security` |
| R-K2 | Role table of design §9 | ✘ the Auditor has no read right on any Tafsili doctype and is refused the Tafsili health report and the Tafsili trial balance | `test_roles` |
| R-M | UI: Journal Entry grid (layer columns per account, person derived from the party, cost center derived, saved cells render as titles), Sales Invoice (receivable header + item row), Payment Entry (both sides incl. bank leaf from the company bank account), Account layer editor dialog, new-Customer connect dialog (one block per company) | ✔ (browser, persistent company) | transcript |
| R-M | Leaf form + mirror dialog, Correction form, Bulk Run form, Company dialogs, Cheque form, typing codes in a cell, Persian digits | — pending | |
| R-N | Translations: ~35 project-specific strings have no Persian row (migration messages, `preflight` message, `utils` «must contain digits only», `status` «Unknown status», memorandum journal-entry row messages, «Account not found.») | ✘ minor | static scan |

## 3. Defects found (for the audit session's step 7; none fixed by me)

Severity: A data/posting wrong · B access wrong · C functional gap · D minor.

| # | Sev | Where | Mechanism | Reproduce |
|---|---|---|---|---|
| T-1 | B | `cheque/opening.py reconcile` via `api.cheque_opening_reconcile` | Only `Company` read is checked: a Sales User (no Cheque rights) receives cheque names, amounts, statuses and accounts. | `test_security.probe`, user «Sales User» |
| T-2 | B | `register/renumber.py preview` | No role check: any user with Company read sees which documents would be renumbered. | same |
| T-3 | B | `api.search_group_leaves`, `match_group_leaves`, `get_editor_groups`, `connection_targets`, `connection_connected_names`, `get_company_layers`, `account_below`, `opening_temporary_account` | A Sales User, who has no read right on Tafsili Leaf/Group, gets leaf codes and titles (persons, employees, shareholders) and the structure of the chart. Intended for the connect dialog of customers, but employee/shareholder leaves are exposed as well. | same |
| T-4 | C | DocType permissions of Tafsili Type/Group/Leaf/Correction/Refusal Log/Bulk Run | The **Auditor** role has no read right at all, although the Tafsili Health Check report lists Auditor and design §14 Q10 asks for the auditor's lists. The Auditor is refused the Tafsili trial balance too. | `test_roles.run_all` fails at the auditor assertion |
| T-5 | B/D | `tafsili_health_check` report, `health.run` | Runs for a Sales User (checks Company read only). | `test_roles.matrix` |
| T-6 | D | `api.bulk_cancel`, `bulk_retry`, `register.entry_info`, `cancel_with_reason` | Look the object up before any permission check (answer differs for unknown vs forbidden). | probe: «error» for every user |
| T-7 | D | `api.excel_import`, `opening_import`, `cheque_opening_import` | Authorisation relies on the later insert; the attached file is read first. Add an explicit `has_permission` up front. | probe |
| T-8 | D | translations | 35 strings (see R-N). | static scan |
| T-9 | ? | Warehouse/Department/Shareholder lifecycle | See R-E1, open. | `test_master_lifecycle.run_all` |

Not defects of Tafsili but found on the way: (a) the site's Mode of Payment rows (Cash, …) reference a deleted company and accounts, so **ERPNext cannot create any new company** on this site until they are cleaned (my builder works around it in-process only); (b) tests that `db_set` Company defaults leave the value in the document cache (redis) after the rollback: the runner now clears it; the existing suite does not.

## 4. What exists now

- Persistent company `شرکت آزمایشی تفصیلی کامل` (abbr آتک): standard chart + 13 Persian accounts, 12 layer scenarios (single/multiple, mandatory/optional, two groups per layer, manual group, cheque layer), 8 groups, 10 masters connected **through `connection.apply_connection`**, 2 Cheque Settings roles filled, 3 sales invoices, 2 purchase invoices, 2 cheques (received settling an invoice, issued settling a bill), one draft journal entry, register numbers 1–7 gapless across Sales/Purchase/Payment Entry. Builder: `build_world.py` (idempotent).
- `invariants.py`, `test_security.py`, `test_roles.py`, `test_configuration.py`, `test_voucher_matrix.py`, `test_master_lifecycle.py`, `test_report_reconciliation.py`.

## 5. Not yet run (continues after the audit session's migrate)

Health-check grid (12 checks, positive and negative), correction under H-9, post-submit recompute under H-8, HRMS/asset/closing/revaluation documents, the second persistent company and multi-company cases, importers (Nosa/Behandish/fund) end to end, Data Import refusing a bad leaf, concurrency and volume (parallel leaf creation, 5,000-master bulk, 100,000-leaf search), contract-list mapping (design §9), UI of the remaining screens, walkthroughs W1–W15 and acceptance questions Q1–Q10 as scenarios, and the final full regression.
