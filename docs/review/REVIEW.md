# Independent review of `rahparvaz` (2026-11-01)

**Base reviewed:** the live line at `573e69a` (`refactor/live`, which is the running checkout, plus the audit
branch `claude/erpnext-audit-cleanup-995f82` at the same commit when this review started). Frappe 16.53,
ERPNext 16.52.1, HRMS 16.52, MariaDB 11.8 with snapshot isolation on.

**Relation to `AUDIT.md`.** A concurrent session delivered a full audit (2026-10-27) with an approved
seventeen-step plan; its steps 0-5 are done, step 6 (register) was in progress while this review ran. This
document does not repeat that audit. It says where I agree, where I disagree, and what it missed. Finding IDs
from the audit (`C-1`, `H-5`, `M-18`...) are quoted as they are; my own findings are numbered `R-1`...
Everything marked **verified** I confirmed by reading the exact lines, by running a read-only query, or in the
browser; **reasoned** means established from the code without reproducing it.

**Conventions.** Paths are relative to the app root `apps/rahparvaz/`. Severity: **blocker** = gives a
wrong number to an accountant, loses or corrupts data, or lets a user read what they must not;
**should-fix** = wrong under realistic conditions or a real upgrade/maintenance hazard; **nice-to-have** =
quality, consistency, cost.

---

## 1. Verdict on one page

**Where the app is right.**
- The hard architectural decisions are sound and should not be revisited: Tafsili layers as plain columns on
  GL Entry and voucher rows with a completion step at the voucher, the GL dict and the GL Entry; the
  memorandum ledger as its own table that never touches GL; the voucher register as a side table over every
  posting doctype; the Iranian year end as three real documents; opening and closing documents as
  `voucher_subtype` kinds that reports can include or leave out. All of these fit Frappe's extension points
  (`doc_events`, `extend_doctype_class`, custom fields) and none edits core.
- The domain modelling is unusually careful for a custom app: the design documents reason from Iranian
  practice first, the completion rules have an executable 68-case model, every slice has a comparison with
  practice, and the ledgers sum with `Decimal`.
- "The company decides the Tafsili structure" is honoured throughout: no rule by account type, no automatic
  creation, advisory health checks only.

**Where it is drifting.**
- **Reports disagree with each other.** The deferred-closing rule that fixed `C-1` lives only in the two
  Balance Sheet paths. The Kol/Moein/Tafsili books, the memorandum ledger and the trial balance each have
  their own version of "leave the closing document out", and the statement drill-down switches that mode on
  by default. The same account gives three different opening balances in three books (R-1 to R-4). This is
  the one thing I would stop everything else for.
- **Half the engineering is test and migration scaffolding.** 12.8k lines of `bench execute` scripts beside
  17.5k lines of product code, a 1,965-line `sample_data.py` that builds persistent companies, three
  generations of importers, two one-shot migration modules that patches still import. The audit's step 12
  (real tests) is the right answer; until it lands the suite is slow, order-dependent and site-bound.
- **Scope keeps widening before the core is closed.** Desk themes, EPS and dilution, comparative
  restatement, consolidation hooks, non-accounting Jalali adapters (sales/stock/manufacturing analytics) were
  built while no company can yet run an invoice natively (the roadmap's own "minimum to run a company" is
  A + B + C + D + I-core, and C1-C3 are not started). Section 6.6 proposes what to cut and defer.
- **Operational hygiene lags the code.** 156 custom fields with `module = NULL` (not exportable, not
  removed on uninstall), setup spread over eight `after_migrate` functions, no `after_install`, 18 unbundled
  global assets with hand-maintained cache busters, a CSV translation file instead of `locale/fa.po`, and
  until last week nothing committed or backed up. The audit plan covers all of this (steps 9, 13, 15, 16);
  I agree with its order.

**Blockers found by this review:** new ones, not in the audit: the ledger drill-down double count (R-1),
P&L openings that never reset in the books (R-2), the company-wide reopening date (R-3), the trial balance's
different closing rule and default (R-4), banker's rounding in the statements (R-8), the EPS tax split
(R-12), Final years that did not block postings (R-51, fixed by the audit's step 6 while this was written).
Audit items the audit had only reasoned, now confirmed in code and found broader: stale Tafsili after an
invoice or payment is edited after submit (R-30), the correction's account-keyed reverse that corrupts
unrelated rows (R-32), the `"*"` guard that blocked ERPNext's payment reconciliation once a period was
Permanent (R-50, fixed in step 6), the counter under snapshot isolation (R-52, fixed in step 6), the year-end
rows in ERPNext's receivable/payable sub-ledgers (R-64). All are in §4 with the fix.

**On the roadmap:** the sequence is right, the sizes are optimistic, and two tracks (HR/payroll, stock) are
each bigger than everything built so far. Recommendation in §6.6: finish C1-C3 and the register/year-end
hardening, run one synthetic company through a full year end, then stop adding statement features until a
real office has closed a month on this.

---

## 2. Map of the app (Phase 1)

### 2.1 Packages

| Package | Code lines | Test lines | What it is | Frappe surface |
|---|---|---|---|---|
| `tafsili/` | 7,280 | 4,575 | layered detail accounts: schema, completion engine, hooks (`stages.py`), connections to masters, correction, bulk runs, Excel, opening balances, health | 17 DocTypes, 4 class extensions, GL/voucher hooks, 12×4 master hooks, 1 report, 8 JS files, 63 custom fields |
| `financial_reporting/` | 1,264 | 1,807 | Standard 1 statements on ERPNext's Financial Report Template engine, classification inheritance, EPS, restatement, profiles | 7 DocTypes, 3 templates, 3 reports + review, Account hooks |
| `localization/` | 1,925 | 1,406 | Jalali periods and adapters for 14 ERPNext reports, exports, PDF dates, Persian digits, number words, desk themes | `Report` class extension, 4 `override_whitelisted_methods`, `pdf_body_html`, jinja methods |
| `ledger_reports/` | 1,411 | 1,488 | the Iranian books engine (Kol, Moein, Tafsili, Journal) behind one report | 1 report, 3 whitelisted layout methods |
| `accounting_import/` | 1,634 | 79 | Nosa XML importer (generic shape, Veresk assumptions), import fields, Rial column widening | 2 DocTypes, 3 whitelisted methods, `after_migrate` DDL |
| `memorandum/` | 762 | 655 | انتظامی accounts (`Account.is_memorandum`), their ledger table, the Journal Entry section | 2 DocTypes, 1 report, JE extension, Account/JE/GL hooks |
| `register/` | 717 | 506 | gapless document number per company and fiscal year, status موقت/دائم/قطعی, renumbering, سند print | 3 DocTypes, 2 reports, print format, `"*"` hooks, GL `after_insert`, 8 whitelisted methods |
| `cheque/` | 720 | 594 | cheque lifecycle through Payment Entry + Journal Entries, opening cheques from Excel, statement, forecast, calendar | 5 DocTypes, 2 reports, print format |
| `year_end/` | 395 | 194 | three-step close (temporary, اختتامیه, افتتاحیه) with carry choices, tie-outs, reversal | 3 DocTypes |
| `party_identity/` (+ `person_card/`, now merged) | 395 | 211 | national code, legal id, economic, registration and postal code validation; person card | 25 custom fields, 2 reports, 4 party `validate` hooks |
| `accounting/` | 544 | 577 | document kinds (opening/closing/account-closing), the single monkeypatch installer for ERPNext's statements | JE hook, `after_migrate`, property setter on `voucher_type` |
| `utils/` | 69 | 0 | permission condition for raw SQL, "keep reports interactive" | `after_migrate` |
| `rah_parvaz/` | — | — | the one Frappe module: 40 DocTypes, 14 Script Reports, 2 print formats, 3 report templates | |
| `patches/v1_0/` | 260 | — | 10 patches (1 pre-sync, 9 post-sync), all idempotent, all executed on the site | |

Totals: 321 Python files, 44 JS, 62 JSON, 11 CSS, one 988-row `fa.csv`, 10 design documents.

### 2.2 Hooks (`hooks.py`), the risk surface

- **Global assets:** 8 CSS and 10 JS files on every desk page (`persian_digits.js` also on every website
  page), with `?v=` cache busters maintained by hand. `report_tables.js` redefines `window.DataTable`
  through `Object.defineProperty`; `persian_digits.js` installs a body-wide `MutationObserver` and wraps
  seven Frappe control prototypes; `jalali.bundle.js` replaces `make_picker`, `parse`, `validate`,
  `set_formatted_input` on the date controls and four `frappe.datetime` functions.
- **Class extensions:** Report, Sales Invoice, Purchase Invoice, Payment Entry, Journal Entry (two mixins).
- **Document events:** 76 bindings. GL Entry gets `before_validate`, two `validate` and `after_insert`
  (Tafsili, memorandum, register) on **every** ledger row; `"*"` gets `before_cancel`,
  `before_update_after_submit`, `on_cancel` (register) on every document of every doctype.
- **After migrate:** 8 functions (document kinds, Tafsili schema which also creates the cheque and import
  fields, identity fields, memorandum, financial reporting layouts, Rial column DDL, theme options, report
  interactivity).
- **Overrides:** two export endpoints, the account-balance dashboard source, `switch_theme`;
  `pdf_body_html`; 5 jinja methods. No `after_install`, no `fixtures`, no scheduler events.

### 2.3 Patches (`patches.txt`)

`check_tafsili_codes` (pre-sync guard) → `hide_account_abbreviation`, `remove_statement_of_financial_position`,
`reclassify_imported_documents`, `migrate_memorandum_to_ledger`, `remove_old_memorandum_model`,
`migrate_tafsili_to_layers`, `upgrade_tafsili_schema`, `backfill_tafsili_title_keys`,
`backfill_voucher_register`. All guarded and idempotent (verified by reading). Two of them import the one-shot
modules `memorandum/migration.py` (497 lines) and `tafsili/migration.py` (383 lines); both return early when the
old tables are gone, so a fresh install runs them harmlessly, but **they cannot be deleted while
`patches.txt` lists them** (a fresh site would fail at import). `reclassify_imported_documents` imports the
two companies' source-kind maps from `accounting_import/source_kinds.py` (audit `L-6`).

### 2.4 Tests

- 40 `run_all` modules, 6 `sample_data.verify*`, `test_entries.verify`/`run_invoice_check`,
  `sample_v2.verify`, `test_ledgers.run_complete_reconciliation_suite`, the trial-balance smoke test:
  **52 bench-execute entry points**, each meant to run in a savepoint in the test company «شرکت آزمایشی
  صندوق» (rebuilt list: the scratch file `suite.txt` handed over with this review, §7).
- 21 modules with real `IntegrationTestCase` classes (82 tests), added by the audit's steps 3-5, plus 5 node
  tests (`npm test`).
- Test files sit beside the code in every package except `rahparvaz/tests/` (fixtures, security checks).

### 2.5 Stray files, binaries, leftovers

The worktree is clean: no `__pycache__`, no `.pyc`, no empty packages (the audit's step 1 removed them); the
real-figure folders (`reports/`, `research_notes/`, `docs/*.docx`) and the company scripts are git-ignored
in `data-migrations/`. Remaining oddities:
- `rahparvaz/public/.gitkeep` (the folder has content; harmless).
- `rahparvaz/rah_parvaz/.frappe` (empty marker Frappe writes; harmless, conventional).
- `rahparvaz/public/fonts/vazirmatn.woff2` (111 KB) and the digit subset (4 KB) with their licences: fine.
- `rahparvaz/ledger_reports/acceptance.py`: a development probe with no `run_all`, built on the old
  "allocation" vocabulary (`get_or_create_allocation`); audit step 12 moves it.
- `rahparvaz/tafsili/sample_data.py` (1,965 lines) and `sample_v2.py` (341): persistent test-company builders
  inside the product package; they create companies and vouchers that stay (`create()`, `build()`).
- `rahparvaz/tafsili/test_native_flows2.py`: 117 lines whose three checks duplicate `test_matrix` cases.
- Package `person_card/` with one module: merged into `party_identity/` by this review (§7).

---

## 3. Drift between the documents and the code

| Document | State | Drift |
|---|---|---|
| `docs/design/archive/tafsili_design.md` (v1) | superseded by v2.2, says so in v2's header | keeps "as built" notes for the allocation model that no longer exists; should move to an `archive/` folder with a one-line pointer |
| `docs/design/tafsili_design_v2.md` (v2.2) | single source of truth, matches the code for phases A-B, D1, C4 | §3.5 "automatic creation" and §12 "open points" are not updated with the decisions of 2026-10-20/21 |
| `docs/design/tafsili_roadmap.md` | **stale progress block** (2026-10-20): says T1-T3, D2, E1, H2, J2 are "not started" | T1 (register, four slices), T2 (identity), E1, D2/E2 tests, H2 (year end) and J2a (person card) are built and committed; the roadmap's own "where we stand" §1.3 still lists defects that are fixed (party-vs-leaf, Payment Entry refusals) |
| `docs/design/tafsili_implementation_log.md` | sections for A1-A7, B1-B6, D1, C4, I1-I4, E1, D2/E2, T1a-d | **no section for T2 (party identity), H2 (year end), J2a (person card)**, which the memory and commits say were delivered on 2026-10-21; the log's "compared with Iranian practice" discipline is missing exactly for the two features an auditor cares most about |
| `docs/design/voucher_register_design.md` | "Status: design, not built" | T1a-d are built; the header is wrong; §4 edge cases are the right place to record what step 6 of the audit changes (serialised counter, Q5) |
| `docs/design/year_end_design.md` | matches `year_end/` for H2a/b | H3 (FX revaluation, memorandum carry) not built; the "memorandum balances carried" promise in §2 is unmet and not flagged |
| `docs/design/cheque_design.md` | matches `cheque/` | the design's "Returned Cheques (optional)" role and the `Returned` status exist; cheque books, Sayad fetch out of scope as written |
| `docs/design/memorandum_design.md` | matches; has "as built" per slice | fine |
| `docs/design/profit_and_loss_design.md` | matches `financial_reporting/` | does not say that OCI lines are *all* equity movements of a category (R-14) nor the interim non-restatement (R-13) |
| `docs/design/jalali_coverage.md` | test matrix for the adapters | fine |
| `README.md` | boilerplate | says nothing about the app; should carry a paragraph per subsystem and the test instructions |
| `AUDIT.md` | the other session's; current | owned by that session; not edited here |

**Built but undocumented:** desk themes (3 families, generated from `scripts/themes/`), `utils/reports.py`
(report interactivity), the Rial column widening (`rial_capacity.py`), the account-abbreviation hiding, the
report extension's adapter map. **Documented but missing:** memorandum carry at year end, FX revaluation,
automatic Tafsili creation (deliberately deferred), register number column in the books, «لایه»→«سطح»
(done by this review in the translations, §7).

---

## 4. Findings

### 4.1 Blockers (wrong numbers, data, or exposure)

**R-1 · The Iranian books drop closing documents outright; the C-1 deferral never reached them, and the
statement drill-down turns that mode on by default.** *verified*
`ledger_reports/core.py:103` (`exclusion_sql(excluded_kinds(...))`), `kol.py:21-37`, `tafsili.py:27-50`,
`account.py:41`, `rah_parvaz/report/memorandum_ledger/memorandum_ledger.py:105,122`. With «نادیده گرفتن
اسناد اختتامیه» on and the opening documents kept, every earlier year's balance is counted twice in the
opening row of a permanent account, exactly the `C-1` arithmetic (59T instead of 31T on the fund).
`public/js/performance_statements.js:285-291` sets `exclude_closing_documents: 1` and
`exclude_account_closing_documents: 1` on every drill-down from a statement line, so the Kol/Moein book an
accountant opens from a statement **always** runs in this mode. The statement path has the rule
(`document_kinds.with_deferred_closing`, `standard_reports.JalaliFinancialQueryBuilder._deferred_closing`);
the books and the memorandum ledger have no equivalent. **Fix:** when `defers_closing(kinds)` is true,
fetch the excluded closing rows separately, re-date each to `reopening_date(company, posting_date)` and fold
them into the opening (effective date before `from_date`) or list them in the period, as
`standard_reports.py:105-137` does. Add a two-year synthetic test that opens the Kol book from the statement.

**R-2 · Profit-and-loss accounts never reset at fiscal-year start in the Kol/Moein/Tafsili books.**
*verified* `kol.py:21` (`start = "1900-01-01"`), `kol.py:30-37`, `tafsili.py:27,43-50`. The opening is the
sum of all rows before `from_date` whatever the account's `report_type`. In ERPNext the Period Closing
Voucher zeroes P&L accounts; this app's P&L drill-down excludes exactly those documents (R-1), so an expense
Kol opened from the 1404 statement shows an opening equal to every expense since the first year. The trial
balance does reset (`iranian_trial_balance.py:297-299`), so the two books disagree on the same account.
**Fix:** for `report_type = 'Profit and Loss'` start the opening at the company fiscal year of `from_date`
(`get_fiscal_year(from_date, company)[1]`), with the same `show_unclosed_fy_pl_balances` override the trial
balance offers.

**R-3 · The reopening date is company-wide and any `is_opening = 'Yes'` row counts as "the next year was
opened".** *reasoned* `accounting/document_kinds.py:173-192`. The set includes opening-flagged
Sales/Purchase Invoices, the round-off row ERPNext writes (`general_ledger.py:614`) and any later "Opening
Entry" correction. A company that posts its opening in several Journal Entries on different days has the
closing re-dated to the first of them, so between the two dates the balance sheet shows the later accounts
at zero; a mid-year opening-flagged invoice makes the prior closing take effect on the invoice date. **Fix:**
resolve the effective date per account (first `Opening Entry` row **of that account** after the closing;
`with_deferred_closing` already has `row.account`) and restrict candidates to `voucher_subtype = 'Opening
Entry'`.

**R-4 · The trial balance implements a different closing rule and ships the opposite default from the
Statement of Financial Position.** *verified* `iranian_trial_balance.py:318-325` excludes a closing only when
`posting_date >= from_date`; earlier closings always count. `iranian_statement_of_financial_position.js:88-91`
defaults `exclude_closing_documents: 1`; `iranian_trial_balance.js:144-147` defaults `0`. For a date between
a year end and a late opening (the fund's 1404 case) the TB shows zero balances and the SOFP pre-closing
balances; when the re-dated closing falls inside the TB period, the SOFP puts it in the period movement and
the TB in the opening column, so «گردش دوره» per Kol differs between the two books. **Fix:** express the TB
predicate through `reopening_date` (count a closing row iff its effective date ≤ `to_date`, column = the
effective date) and give both reports the same default.

**R-8 · Statement amounts and EPS use Python's `round()` (half-even), not the half-up rounding Iranian
statements use.** *verified* `financial_reporting/statements.py:769-771` (`_scale`), `:736`, `:750`,
`eps.py:81-90`. In million Rial, 12,500,000 prints 12 and 13,500,000 prints 14; a reviewer re-rounding from
the ledger gets 13 and 14 and finds many lines "off by one". Footing stays consistent inside the statement
(subtotals sum the rounded lines), so the difference surfaces against the ledger, not inside the statement.
**Fix:** `Decimal(str(value / divisor)).quantize(Decimal(1), ROUND_HALF_UP)`, or `flt(value / divisor, 0)`
to follow System Settings' rounding method; the same for EPS.

**R-12 · The EPS tax allocation `OP / PBT` explodes when operating and non-operating results have opposite
signs.** *verified from the formula* `financial_reporting/eps.py:79-82`. With OP = 100, non-operating = −90,
PBT = 10 the operating part takes ten times the whole tax and the non-operating part minus nine times; the
two per-share lines are absurd while their sum is right. **Fix:** clamp the share to [0, 1] (all tax to the
part with the positive result when signs differ) and state the rule in `profit_and_loss_design.md`.

**R-20 · Year-end foreign-currency rows can leave the Journal Entry a Rial out of balance.** *reasoned*
`year_end/engine.py:91-96` sets `exchange_rate = |base| / |foreign|` and the balancing row from the stored
`_base`; ERPNext recomputes `debit = debit_in_account_currency × exchange_rate` rounded to the company
currency precision (0 for IRR) in `journal_entry.py set_amounts_in_company_currency`, so a chunk of 90 rows
can drift by several Rials and fail "Total Debit must equal Total Credit", or post with an unintended
difference row. Reproduce on a synthetic company with a USD account before relying on the step; the fix is
to recompute the balancing row from the rounded company-currency amounts ERPNext will use.

**R-21 · اختتامیه/افتتاحیه rows on receivable and payable accounts create Payment Ledger Entry rows and
appear in ERPNext's party reports** (= audit `H-7`, extended). *reasoned* A Journal Entry row with a party
on a receivable account and no `reference_type` is an on-account entry for ERPNext: the closing writes a
credit PLE per party, the opening a debit, invoices stay outstanding, and Accounts Receivable / Payment
Reconciliation show two extra open items per party per year. The app already hides these kinds from the
flow statements; it does not from AR/AP. The three answers to the audit's Q4 (real vouchers with the AR/AP
reports taught to ignore the two kinds; presentation-only documents; Period Closing Voucher plus an Iranian
print) are weighed in §6.2. My recommendation is the first.

### 4.2 Should-fix

**R-5** With a Period Closing Voucher in history the Account Closing Balance path silently ignores "exclude
closing documents" (`document_kinds.py:122-131, 248-255`). Rare (ERPNext blocks the Iranian closing JE after
a PCV), but a company using both gets a statement without the option. Force the GL path or say so.

**R-6** Cancelled rows reach the Kol/Tafsili turnover when the inherited "Show Cancelled Entries" box is
ticked (`iranian_accounting_ledger.js` spreads the stock filters; `kol.py:30-37`, `tafsili.py:43-50` sum them:
zero net, doubled turnover). Restrict the box to the Journal book.

**R-7** The Kol book's «جمع گردش دوره» row carries the net movement in the balance column
(`kol.py:98-103`) while the Tafsili book carries the closing balance there (`tafsili.py:97-101`). Pick one.

**R-9** "Date Range" + "Yearly" produces Jalali calendar years, not twelve-month periods from the from-date
(`localization/calendar.py:43-46,142-146`): a Mehr-to-Shahrivar company gets two half-year columns.

**R-10** The trial balance's default dates come from the global fiscal year
(`iranian_trial_balance.js:16,39,46`); after `H-11` the server now rejects those defaults for a July-June
company on first load. Use `statements.default_fiscal_year(company)`.

**R-11** "Kol" is purely positional (parent of a ledger account) in four places
(`iranian_trial_balance.py:153-161`, `presentation.py:65-67`, `account_classification_review.py:97-113`,
`statements._present:515-522`); a branch one level deeper shows the sub-group as Kol, one level shallower
throws at `report_level = Group`. Derive it once (nearest classified ancestor, else parent) and share it.

**R-13** Interim statements are not restated; the management view's percent lines round half-even
(`statements.py:460, 736, 750`). Document or fix.

**R-14** OCI lines are *all* equity movements of a category, including transfers inside equity that
Standard 1 keeps out of OCI (`iranian_comprehensive_income.json`, `statements.run_statement`). A company
needs a separate transfer account; the design should say so.

**R-15** `iranian_trial_balance.py:407-413` and `memorandum_ledger.py:84` interpolate `dimension.fieldname`
and `tafsili_{layer}` without the identifier check `presentation.get_visible_dimensions` applies. Admin
controlled, not exploitable; add the same `re.fullmatch` guard.

**R-16 · Cash Flow clobbers `erpnext.financial_statements` for the rest of the desk session.** *verified in
the browser* ERPNext's `cash_flow.js:6` does `$.extend(erpnext.financial_statements, {name_field: "section",
...})` on the shared object itself. After Cash Flow is opened, `erpnext.financial_statements.name_field`
stays `"section"`, and `_format_standard_report` (`financial_statements.js:253`) compares the account column
against it, so the Balance Sheet and P&L opened afterwards (without a page reload) lose the tree and the
drill-down link on the account column (`is_tree: false`, `link_set: false`, measured). The **filter
duplication** the owner remembers does **not** reproduce on 16.52.1: upstream's `onload` now re-creates the
shared filters on every report load (`financial_statements.js:334`), and the three reports show 18, 18 and 11
distinct filters after being opened in turn. **Decision:** no workaround for filters; a six-line workaround
for `name_field` is worth adding to the global desk bundle, since these three reports are the most-opened
pages on the site:

```js
// Cash Flow's script replaces name_field/parent_field on the shared object; restore them for the others.
$(document).on("page-change", () => {
	const fs = window.erpnext?.financial_statements;
	if (!fs || frappe.get_route()?.[1] === "Cash Flow") return;
	fs.name_field = "account"; fs.parent_field = "parent_account";
});
```
Report upstream as well (`erpnext/accounts/report/cash_flow/cash_flow.js` should copy, not mutate).

**R-17 · Two patch modules keep company-specific knowledge in the product package.**
`patches/v1_0/reclassify_imported_documents.py` and `memorandum/migration.py:31` import
`VERESK_SOURCE_KINDS` / `FUND_SQL_SOURCE_KINDS`. They cannot be deleted (Patch Log and `patches.txt`), but
`source_kinds.py` can become a generic "source kind → document kind" table on the import batch, and the
patch can read the mapping from the batch. Low urgency; it violates the owner's "design for the standard"
principle in letter rather than in effect.

**R-18 · The identity rules were written from memory.** `party_identity/checks.py`. National code and legal
entity ID algorithms are the published ones (verified against the standard descriptions; the reviewer of
§4.4 cites sources). The **economic code** rule "12 or 14 digits" is out of date: since the 1401 reform the
economic code of a legal entity is its 11-digit national ID and of an individual their 10-digit national
code, while legacy 12-digit codes (411…) are still printed on old invoices. The **postal code** rule (first
digit not 0, fifth digit not 5, no run of four) is a loose approximation of the commonly used pattern (no 0
or 2 in the first five digits, fifth not 5, no 2 at all), and no authoritative public specification exists.
**Fix:** accept 10, 11 or 12 digits for the economic code with a warning (not a refusal) on 12; keep the
postal code as a warning-level check; say in the field descriptions what is checked. See §4.4 for the
reviewer's citations.

**R-19 · The register number is still absent from the Journal and ledger books** (design T1d, §3). Verified
by grep: nothing in `ledger_reports/` or the two book reports names `register_number`. The owner is editing
those reports; it belongs on their list, not mine.

*(Tafsili engine, register, cheque and memorandum findings: see §4.3-4.4, filled from the two reviews that
were still running when this draft was written.)*

### 4.3 Tafsili engine (completion, stages, correction, connections)

The audit raised six items here by reading; this review confirms all six and finds the two "reasoned" ones
to be worse than described. Each claim below was checked against the quoted lines.

**R-30 · blocker · `H-8` confirmed and broader: Sales/Purchase Invoice and Payment Entry have no after-submit
recompute, and a repost keeps the stale leaf silently.** `hooks.py:208` wires
`stages.complete_journal_entry_after_submit` to Journal Entry only; SI/PI/PE get `validate` alone
(`hooks.py:213-221`). ERPNext allows `cost_center`/`project` (and on invoice items `income_account`,
`expense_account`) to change after submit and reposts in `on_update_after_submit`. The repost rebuilds the GL
from the voucher row's **stored** `tafsili_N` (`posting.py:47`) and stamps `_tafsili_keys` from the **new**
entry (`posting.py:74`), so `complete_gl_entry` sees `keys_changed = False` and keeps the old cost centre's leaf;
any problem is swallowed by `if is_repost(doc): return` (`stages.py:102-103`). An `income_account` change puts
the old account's leaf on the new account where the layer allows it and leaves a mandatory layer empty
otherwise, with no message. **Fix:** one generic `before_update_after_submit` for SI/PI/PE built on
`stages.voucher_rows()` (it already yields `previous`), writing with `db.set_value(..., update_modified=False)`
like the JE hook, recomputing only rows whose account/party/cost centre/project differ from `previous`.

**R-31 · should-fix · The JE after-submit hook refuses unrelated saves.** `stages.py:446-480` recomputes every
row with no "did this row's context change?" test and refuses `CONTRADICTION`, `NO_USABLE_LEAF`, `MANDATORY`
even when they come from history (a party relinked since, a layer made mandatory since). ERPNext saves
submitted JEs during payment reconciliation (`accounts/utils.py:710-714`), so an old JE can block a
reconciliation. Skip rows whose context equals `previous`.

**R-32 · blocker · `H-9` confirmed, plus a worse variant: the correction's reverse path is keyed by account,
not by row.** `correction.py:406` sets `old, new = (to_leaf, from_leaf)`; `_update_rows` (`:483-486`) runs
`update ... where parent = %s and account = %s and column = %s`, i.e. **every** row of that account carrying
`to_leaf`, including rows that carried it before a merge and whose GL rows were never in `lines`. The forward
path guards ("continue if a ledger row keeps the old leaf", `:411-424`); the reverse path only checks a count
(`voucher_rows_changed`, `:425`). Result: voucher says `from_leaf` (disabled after a merge), ledger says
`to_leaf`; the next repost posts to the disabled leaf (reposts never refuse). After a Repost Accounting Ledger
with `delete_cancelled_entries` the named rows are gone and `reverse()` throws (irreversible); without it (the
default) the originals survive as `is_cancelled = 1` and `reverse()` does not check that (`:358`, contrast
`before_submit` `:295`), so it "succeeds" on dead rows while the live reposted rows keep the correction.
**Fix:** record each changed voucher row (`doctype`, `name`, column, old, new) in a child table; key ledger
lines on (`voucher_type`, `voucher_no`, `account`, `voucher_detail_no`, layer) and re-resolve live row names at
reverse; refuse reverse when `is_cancelled`. The raw updates also bypass the document cache
(`frappe.clear_document_cache` is never called for the touched vouchers, `:483-499`).

**R-33 · should-fix · The year-end mirror flag is request-wide and stage B still drops tuple values.**
*verified* While `frappe.flags.tafsili_mirror` is set (`year_end/engine.py:190-198`), `complete_gl_entry`
(`stages.py:72`) and `validate_gl_entry` (`:170`) return for **every** GL Entry in the request, not only the
closing JE's: the balancing-account row (no tuple) is neither filled nor checked, nor is anything else ERPNext
posts inside `doc.submit()`. More important, stage B (`posting.py:52-61`) still runs `completion.carry`,
which keeps a stored value only where the account's layer **allows** it, so a closing row for a leaf the
account no longer accepts (a rule tightened since) loses that layer with nothing to fill or refuse it,
contradicting "the rows keep their Tafsili tuple exactly" (`engine.py:168`): that leaf is not zeroed by the
closing and the opening lands in another bucket. **Fix:** the doc flag is enough: `TafsiliPostingExtension.
get_gl_dict` already plants `_tafsili_keys` on the entry; plant `_tafsili_mirror = 1` when
`self.flags.tafsili_mirror`, test `doc.get("_tafsili_mirror")` in both GL hooks, and in that mode copy stored
values verbatim (skip `carry`'s allow-filter) while still checking the company. `CHUNK = 90` keeps JEs under
ERPNext's 100-row background-submit threshold, which would otherwise lose both flags.

**R-34 · should-fix · `M-11` confirmed with the mechanism.** `refusals.py:28-35` commits inside the
`after_rollback` callback; Frappe's `rollback()` runs the queue after `begin()`, `run()` pops callbacks one by
one, and `commit()` calls `after_rollback.reset()`, so this commit empties the deque and every callback
queued after it (file-system cleanup in `file.py`, cache invalidation, realtime) never runs. Also
`rollback(save_point=)` runs no callbacks, so a refusal swallowed by `safety.run_in_savepoint` leaves `write`
queued for whatever rollback comes next. Enqueue the log row instead.

**R-35 · should-fix · `M-12` confirmed.** `tafsili_settings.py:18-19` `on_update → ensure_layer_columns` →
`create_custom_fields(update=True)` → `updatedb` on GL Entry, 7 child tables and SI/PI/PE, each GL column with
`search_index = 1` (an index build on the ledger) synchronously in the request; DDL commits implicitly, so a
timeout half-way leaves the settings row committed with some tables altered (a re-save recovers). Note the
audit's `M-7` wording is outdated: `tafsili_settings.json` already gives write to System Manager only. Validate
in `validate`, run the DDL as a long-queue job with a realtime notice.

**R-36 · should-fix · `M-13` confirmed: four copies of the master list, and an unlisted master gets no
lifecycle.** `hooks.py:242-255`, `registry.py:17-38`, `tafsili_masters.js:13-26`, `type_templates.SHIPPED`.
`registry.master_info` explicitly supports any doctype and `TafsiliGroup.validate_masters` only checks the
doctype exists, so a group connecting e.g. Branch gets no `master_on_trash` (and `ignore_links_on_delete`
lets the delete through: dangling reference), no retitle, no merge guard; after a merge two leaves point at
one master and `DbDirectory.leaf_of` returns whichever `get_value` finds first: a wrong derived Tafsili.
Register the four hooks under `"*"` guarded by a cached set of `master_doctype`s present in `Tafsili Group
Master`, or refuse unregistered doctypes; serve the JS list from the server.

**R-37 · `M-16` confirmed in all three parts.** (a) *Foreign currency, should-fix:* `opening.py:289-296`
writes `debit_in_account_currency` only, no `exchange_rate`/`multi_currency`; ERPNext refuses the JE after
`prepare()` passed, so the user gets a chunk-level crash instead of a row message; `tie_out` compares sheet
amounts with base sums. (b) *Allocation mirror, should-fix, wrong number:* `stages.py:78-81` calls
`mirror_original` only `if layers and not values`; a row under a Cost Center Allocation has its cost-centre
layer deferred at stage A and filled per part at stage C, and the cancel path rebuilds from the **unprocessed**
`gl_map`, so the mirror row has other layers filled, `values` is non-empty, the mirror is skipped and the
cost-centre layer stays empty: the leaf keeps a balance after cancellation and `validate_gl_entry` skips
reversals. Mirror whenever any layer of the account is empty, matching on amount when cost centres differ.
(c) *PCV, reasoned:* the Period Closing Voucher builds dicts by hand (no `get_gl_dict`, no stage B); a P&L
account with a mandatory party-type layer and no default hits `MANDATORY` at stage C and PCV is not a repost,
so it is refused (above 5,000 rows inside the enqueued job). Roadmap H1.

**R-38 · should-fix · Reversal rows are accepted with empty mandatory layers.** `mirror_original` gives up
when candidate shapes disagree (`stages.py:141-143`) and `validate_gl_entry` skips reversals (`:167`); the
cancellation leaves a balance on the leaf and only `health.unbalanced_cancellations` notices. Pick by amount;
if still ambiguous refuse the cancel (not a repost) naming the voucher.

**R-39 · nice-to-have · The repost flag is never reset.** ERPNext sets
`frappe.flags.through_repost_accounting_ledger = True` and never clears it; after one repost in a request or
job `is_repost()` (`stages.py:37-42`) is true for every later GL row, so refusals are silenced for the rest of
that job (an import that edits and then posts). Trust the flag only while the current voucher is in the repost
document's list.

**R-40 · should-fix · Bulk endpoints check no company.** `bulk._check` (`bulk.py:85-89`) requires `Tafsili
Leaf create` + master `read`; `tafsili_leaf.json` gives Accounts User `create`, so any Accounts User can queue
a run creating thousands of leaves in any company whose group name they know (the run is inserted with
`ignore_permissions`). Add a Company read check and require the correction/manager role for bulk writes.
Minor: `complete_row(company, ...)` trusts the client's `company` for an account it checked read on
(`api.py:140-162`); `connection_connected_names` returns up to 50,000 names across companies (`api.py:238-244`).

**R-41 · should-fix (reports) · `_skip_merge` row explosion.** Every GL row that carries a layer is exempt
from ERPNext's merge (`posting.py:64-65`); an invoice with 300 items on one income account and one leaf posts
300 GL rows instead of one, and the General Ledger, the Tafsili books and the voucher print grow with item
count. A post-`process_gl_map` merge keyed on ERPNext's key plus the `tafsili_N` columns restores the netting.

**R-42 · nice-to-have · Correction preview/submit N+1** (`correction.py:142-143, 285-294, 310-318`; ~35k
statements at `MAX_LINES = 5000`); savepoint names are constants (`account_tools._apply`,
`opening.import_opening`) and would collide if nested; `used_layers` ignores ledger data when `max_layers` is
lowered (`tafsili_settings.py:14-16`).

### 4.4 Register, cheques, memorandum, identity, year end

*Status note.* The audit's step 6 landed on its branch while this review was being written
(`3696ee5` H-6, `3ea6a2e` H-5, `2341a77` M-10, `eed126e` M-7; this branch is rebased on them). R-50, R-51,
R-52 and R-54 below describe the code **before** those commits and are kept as the record of what was
confirmed; the commits address each one (edits after submit go to the trail and only ledger reposts are
guarded; every GL row and the memorandum posting refuse a date in a Final year; the counter and the daily
number are locking reads inside `latest_committed()`, which switches snapshot isolation off for those
statements; memorandum-only Journal Entries are numbered on submit). R-55 is being fixed in that step; R-53 is
unreachable from the GL hook (ERPNext's `GLEntry.validate_and_set_fiscal_year` raises first), so it is a dead
defensive branch rather than a defect. Those fixes were **not re-verified** by this review beyond reading the
diffs; the suite run in §8 covers the combined tree.

**R-50 · blocker (fixed in `3ea6a2e`) · `H-5` confirmed: the `"*"` after-submit guard blocks ERPNext's own reconciliation, and
there is no reasoned update path.** `hooks.py:233-237` binds `before_update_after_submit` for every doctype;
Frappe runs it on every `save()` of a submitted document, and `flags.ignore_validate_update_after_submit`
skips only the field check, not the hook. ERPNext's payment reconciliation saves submitted Journal Entries
and Payment Entries exactly that way (`accounts/utils.py:706-714, 768-795`), so once a period is Permanent,
reconciling any payment of that period throws in `guard()` (`register/status.py:151-176`), also in background
jobs. `SYSTEM_FLAGS` (`status.py:16`) exempts only import/patch/migrate/install. The guard's message tells the
changer to "use the reasoned change", but the only reasoned path is `cancel_with_reason`; there is no
reasoned **update**, so even the changer cannot complete these flows. **Fix:** guard only when GL-relevant
fields changed (`get_doc_before_save()` diff on posting date, accounts, amounts, party), exempt
`ignore_validate_update_after_submit` / `ignore_reposting_on_reconciliation`, add an `update_with_reason`
path. (The audit's step 6 is working on this; this is the exact reproduction path for its test.)

**R-51 · blocker (fixed in `3ea6a2e`) · Final/Permanent do not block postings; design §4 is not implemented.** `core.assign`
(`core.py:70-75`) checks nothing about the period; `make_final` (`status.py:98-116`) only rewrites entry
statuses. A back-dated voucher into a Final year gets a **Temporary** number inside a closed year. Fix: a GL
Entry validate hook refusing posting dates inside a year that has Final entries (and Permanent dates for
non-changers), and have `make_final` set an Accounting Period or `accounts_frozen_till_date`.

**R-52 · blocker, concurrency (fixed in `3696ee5`) · `H-6` confirmed.** `core.py:33-36` takes `SELECT ... FOR UPDATE` on the
counter late in the submit transaction (at the first GL insert). Under REPEATABLE READ with
`innodb_snapshot_isolation = ON`, a locking read of a row another transaction changed after this transaction's
snapshot raises error 1020, which Frappe maps to `QueryDeadlockError` and `app.py` turns into HTTP 508 with
no retry: two users submitting in the same company and year, the second loses the whole submit. The daily
number (`core.py:76-84`) is an unlocked `count(*) + 1` with no unique index, so duplicate daily numbers are
possible. Locking earlier does not help (the snapshot starts with the first read of the request). Options:
`innodb_snapshot_isolation = OFF` (the pre-11.6 default, where the locking read waits and sees the latest
version) plus a per-(company, date) counter row; or post-commit numbering by a per-company worker (audit Q5
chose "number at posting, serialised", which needs the first option).

**R-53 · nice-to-have · The "no fiscal year" branch of `assign` is dead.** `core.py:72-74` returns `None`
when `fiscal_year_of()` finds nothing, which reads as "the voucher posts unnumbered"; in fact ERPNext's
`GLEntry.validate_and_set_fiscal_year` (`gl_entry.py:320-322`) already raises for a date outside every fiscal
year before the register's `after_insert` runs, and the memorandum period check raises the same way. Make the
branch a `frappe.throw` so the intent is explicit, or drop it.

**R-54 · should-fix (fixed in `2341a77`) · `M-10` confirmed.** A memorandum-only JE inserts no GL Entry, so `on_gl_entry` never
runs: no number, no trail, no guard; `memorandum/journal_entry.py:77-86` checks the accounting period and the
freeze date but not `validate_against_pcv`. Call `assign()` from the JE `on_submit` hook when the memorandum
section exists and no GL rows do.

**R-55 · should-fix (being fixed in audit step 6) · The «سند حسابداری» print.** `register/printing.py:18` filters `is_cancelled = 0`, so a
cancelled (باطل) document prints the banner over an **empty table**; an auditor needs the original lines.
Rows are GL rows after ERPNext's merge, not the voucher's lines (two JE lines on one account and party print
as one). The header lacks the company name and a Kol/Moein split. For cancelled entries select the original
rows; for JEs read `Journal Entry Account`; add company and Kol/Moein from the account tree.

**R-56 · nice-to-have · Renumbering and backfill details.** The two-phase renumber is sound and trailed
(`renumber.py:51-76`), but the sort key `min(GL Entry.creation)` is the import time for backfilled vouchers,
so imported periods renumber by voucher name (prefer `accounting_import_voucher_number` when present).
`backfill.py:42-49` marks a year Permanent when it has any `Account Closing Entry`, which the year-end tool
posts at step 1 before review. Inter-company JEs are right (one entry per company, A5 in the reviewer's notes).

**R-57 · ok · The cheque lifecycle accounts match Iranian practice** (`cheque/vouchers.py:112-200`:
receive Dr اسناد دریافتنی / Cr customer through a Payment Entry so ERPNext allocates the invoices; deposit,
collect, bounce, endorse, give back, issue, clear, return as the design table says; `holding_account` follows
the status so a step from *Returned* credits the returned-cheques account). `H-12` is fixed in the schema:
`cheque.json` keeps `allow_on_submit` only on `own_bank_account` and `remarks`.

**R-58 · should-fix · Invoice allocation is not undone on bounce or give-back.** The opening PE allocates
`cheque_invoice` rows (`vouchers.py:95-103`); `give_back`/`bounce` post a JE debit on the receivable with no
reference, so the Sales Invoice stays *Paid* while AR shows an unreferenced JE for the same party. Unreconcile
the PE references, or put `reference_type/reference_name` on the JE debit rows.

**R-59 · should-fix · `M-15` confirmed on all three points.** No lock: `run_step` (`document.py:209-231`)
checks `self.status` from the request's copy, so two clicks post two step JEs (re-read with `for_update`).
Foreign currency: the PE hard-codes `source/target_exchange_rate = 1` (`vouchers.py:87-88`), so base amounts
are silently wrong for a foreign-currency party account, while the step JEs set neither `multi_currency` nor
`exchange_rate` and fail loudly. Linked vouchers: no `before_cancel` on JE/PE looks at the `cheque` field, so
cancelling a step JE from its form leaves the cheque in the later status pointing at a cancelled voucher.

**R-60 · nice-to-have · Cheque details.** `own_bank_account` is overwritten per step and `undo_last_step` does
not restore it (which bank held the cheque is only recoverable from JE rows); `deposit` puts `bank_account` on
the Notes-in-Collection row where ERPNext expects it on the bank GL row; `Returned` is shared by both cheque
types, so a returned *issued* cheque is reported as open/overdue (`reports.py:59`); `cheque_list.js:15` counts
`["In Hand", "Issued", "Returned"]` as open and **omits In Collection**, unlike every Python list;
`validate_invoices` does not check the invoice's outstanding (over-allocation surfaces only at PE submit).

**R-61 · ok · Memorandum accounts never reach GL** (`accounts.block_gl_entry` on GL Entry validate, which
every ERPNext posting passes; flag changes guarded against existing rows; cancel flags rows in place with the
same period checks). Gaps: an Account merge via `rename_doc(merge=True)` moves GL rows by SQL and bypasses
the guard; `rebuild_journal_entry`/`delete` have no period checks; the "posting flag" guard on the ledger
doctype never runs because posting uses `bulk_insert` (the docstring overstates it).

**R-62 · should-fix · `memorandum/migration.py` is referenced, not dead** (see §2.3): a fresh site runs the
patch, which is safe only because `old_model_exists()` returns False. To remove the module, reduce the patch
to a no-op stub and keep its line in `patches.txt`.

**R-63 · identity rules, verified against sources.** کد ملی (`checks.py:13-21`) and شناسه ملی
(`:24-32`) are the published algorithms (persian-tools, persian_utils; seven real listed company IDs pass).
**کد اقتصادی is wrong (should-fix):** since 1401/07/01 the economic number of a legal entity **is** its
11-digit شناسه ملی and of a natural person the 10-digit کد ملی plus a 3-digit tax-file id (13 digits); the
legacy code is 12 digits; the 14-digit acceptance has no source. So `economic_code_ok` (`:35-37`) rejects every
current-regime number and `validate()` blocks saving the party. Accept 12 (legacy), 11 passing `legal_id_ok`,
13 whose first 10 pass `national_code_ok`, 10 passing `national_code_ok`; for a legal entity warn when it
differs from `ir_legal_id`. **کد پستی:** both the app's rule and the popular regex are reverse-engineered; no
Iran Post specification exists. Block only on ten digits; report the heuristics in the identity report as
warnings. شماره ثبت: fine. (Sources: ekhtebar.ir on the 1401 circular, zarinpal and sepidar blogs on the
legacy format, Wikipedia "Postal codes in Iran", django-localflavor for the regex.)

**R-64 · year end, extending R-20/R-21.** *Rounding:* `exchange_rate` is a 9-decimal Float, so
foreign × rate differs from base by far less than half a Rial for any realistic balance; the normal case
balances. Two real failure modes instead: (a) `set_exchange_rate` (`journal_entry.py:1023`) **replaces the
rate whenever it equals exactly 1** (base == foreign, which is what imported rows look like when
`debit_in_account_currency` was copied from `debit`), so the JE takes the market rate and misposts or fails;
(b) a foreign account whose foreign balance nets to 0 while base ≠ 0 gets no rate and `debit_in_account_
currency = base`, ERPNext fetches a market rate and the JE fails; base 0 with foreign ≠ 0 is filtered out by
the `having` clause and is never closed. Fix: always pass `exchange_rate` and set
`doc.flags.ignore_exchange_rate = True` (honoured at `:1031-1033`); route zero-foreign residues to an
exchange-difference row. *Sub-ledgers (`H-7`, verified in code):* a party row without reference gets a
Payment Ledger Entry against the JE itself (`accounts/utils.py:2044-2047`); the AR report then shows three
lines per customer (the invoice still outstanding, a year-end JE with −X, a day-1 JE with +X), aging is wrong
(the opening line is 0 days old), and Payment Reconciliation lists the closing row as an unallocated payment
and the opening row as an invoice. Two more hard stops: `validate_against_pcv` refuses the افتتاحیه if any
PCV was ever submitted for the company, and `validate_stock_accounts` refuses اختتامیه rows on stock accounts
under perpetual inventory. *Drafts:* design §3 lists "no draft vouchers" as a pre-check; `before_problems`
(`closing.py:44-60`) omits it and only `preview` reports `draft_count`, so a draft submitted later lands in a
closed year. *Dimensions:* `ledger_balances` collapses custom Accounting Dimensions and `finance_book`, so the
opening loses them.

### 4.5 Nice-to-have

- 21 unused imports hidden by the project's `F401` ignore (ruff, isolated run): 4 in product modules
  (`rah_parvaz/doctype/cheque/cheque.py:1`, `tafsili/correction.py:14,16`, `tafsili/excel.py:13`,
  `tafsili/posting.py:3`, three `get_xlsx_styles` imports in the statement reports), the rest in tests. All
  in files the audit session owns; list handed over.
- `hooks.py` assigns the party `validate` with `=` inside a loop (`hooks.py:255`); today no other `validate`
  exists on those four doctypes, so nothing is overwritten, but the next hook added to Customer will be.
  Use `setdefault(...).setdefault("validate", []).append(...)`.
- `fa.csv`: one duplicated source («Source Voucher Line Key», rows 98 and 113, two different translations);
  the "malformed row 323" from the audit parses correctly with Python's `csv` (every row has 2 or 3 fields);
  74 rows translate strings that no longer exist anywhere, and 342 strings in code and JSON have no row (109
  of them `throw`/`msgprint` messages, mostly in `accounting_import/`). Counts and the first examples are in
  `STRUCTURE.md` §6; the `.po` migration (audit step 15) is the moment to fix both.
- The cheque list view counts `["In Hand", "Issued", "Returned"]` as open and omits *In Collection*
  (`rah_parvaz/doctype/cheque/cheque_list.js:15`), unlike every Python list (`STRUCTURE.md` P-7).
- The `Accounting` Module Def is empty (`modules.txt`), audit step 10 removes it.
- `docs/` mixes design documents with an executable model and this review folder; see `STRUCTURE.md`.
- `README.md` is boilerplate.

---

## 5. Data safety, security, conventions (what I checked beyond the audit)

- **SQL.** Four f-string queries in product code (`rial_capacity.py:79`, `register/renumber.py:83`,
  `tafsili/api.py:103`, `tafsili/layers.py:510`); each interpolates a constant table name, a settings-derived
  column list or a built `where` of parameter placeholders, with the values bound. No injection path found.
- **Commits inside requests.** `accounting_import/vouchers.py` commits per voucher (five places) in a
  whitelisted request; `rial_capacity.py` commits around DDL in `after_migrate`; `tafsili/refusals.py:31`
  commits in an after-rollback callback (audit `M-11`). Everything else that commits is a patch or a job.
- **Whitelisted methods:** 61. The audit's step 4 added permission checks to the import, bulk and report
  endpoints. Still open: `tafsili/api.py connection_connected_names` returns the names of every connected
  master of a doctype the user can read; `register.backfill.number_existing_vouchers` (being fixed in step 6).
- **Permissions in DocType JSON:** every DocType ships Accounts Manager / Accounts User / Auditor (read) /
  System Manager; the settings singles are System Manager-writable after step 4; `Voucher Register Counter`
  and `Entry` have 4 roles each.
- **Patches:** idempotent, guarded, in the right section (`check_tafsili_codes` pre-sync is correct since it
  must run before the unique keys are created). A fresh install runs all ten; the two migration modules return
  early when the old model is absent (verified `old_model_exists()` guards).
- **DDL at runtime:** `Tafsili Settings` save (`M-12`), `rial_capacity` in every migrate (`H-13`, audit step
  9), `backfill_tafsili_title_keys` fulltext index: all MariaDB-only.
- **Live schema (read-only query):** the stale `tafsili_account` columns are gone from `tabGL Entry` and
  `tabJournal Entry Account` (the brief's loose end is already resolved by `tafsili/migration.STALE_COLUMNS`);
  the register is `enabled = 1`; **156 of 156 Custom Fields have `module = NULL`**, two Module Defs exist
  (`Rah Parvaz`, empty `Accounting`).
- **Python version:** `pyproject.toml` says `>=3.14`, the bench runs 3.14.2; ruff targets `py314`. Ruff and
  the formatter pass on the whole tree (pinned ruff 0.14.10 from the container's pre-commit cache).

---

## 6. Direction review

### 6.1 Architecture

**Sound:** layers as columns (no join at report time, index-friendly, survives ERPNext reposts because the
GL Entry stage recomputes), completion in three stages with the GL Entry as the authority, memorandum as a
separate table, register as a side table keyed by (voucher_type, voucher_no). The class extensions are the
documented Frappe mechanism and are used sparingly (five doctypes).

**Over the line, in order of upgrade risk:**
1. The JS layer re-implements the date control (`jalali.bundle.js`: `make_picker`, `parse`, `validate`,
   `set_formatted_input`, four `frappe.datetime` functions) and wraps seven control prototypes and the
   `QueryReport` tree level (`persian_digits.js`). Every Frappe minor can break one of these silently (16.53
   already needed the `datepicker` shim and the Percent control fix). This is the highest maintenance cost in
   the app and the audit's Q7 (font-only digits) is the right lever: it removes the value-rewriting half of
   `persian_digits.js`.
2. `"*"` doc events for the register run three Python functions on every save-after-submit and cancel of
   every document on the site (audit `H-5`); the right scope is the voucher doctypes the register knows, read
   from one list.
3. The statement monkeypatches (`accounting/statement_hooks.py`) are now in one installer with signature
   checks (audit step 5). Acceptable, but each one is a contract with a private ERPNext function; keep the
   contract tests and expect to touch them every upgrade.
4. Fourteen Jalali report adapters copy ERPNext report internals. The five accounting ones are the most-used
   pages and must stay; the nine others (sales/purchase/stock analytics, production, work order and job card
   summaries, issue analytics, fixed asset register, forecasting) adapt modules nobody on the site has used,
   and each is a copy of upstream code that breaks on upgrade. **Recommendation (audit Q8): drop the nine
   until the module is used**, keeping the pattern so one can be re-added in an hour.

**Performance:** the GL Entry hooks are O(1) per row with cached rules (the design measured 0.005 ms warm);
the real costs are the full-history scans in the books and the trial balance (audit `M-18`), the N+1 loops
in connections and bulk runs, and `_skip_merge` disabling GL row merging for every Tafsili row (GL bloat on
invoices with many lines). None of these is urgent at 115k GL rows; all matter at a million.

### 6.2 Correctness for Iranian accounting

- **Books and statements:** see R-1 to R-14. The single most important fix is one definition of "a
  closing document left out" shared by the books, the trial balance, the memorandum ledger and the
  statements, with one default. Until then two reports can disagree on the same date.
- **Kol/Moein/Tafsili model:** right. Kol derivation should be one function (R-11).
- **Memorandum ledger:** right, isolated, balanced per document, excluded from every financial report (the
  code-scan test enforces it). Carry at year end is designed and not built.
- **Year end:** the three-step model is exactly Iranian practice, and the tie-outs (temporary accounts zero,
  permanent accounts zero, opening reproduces closing per account, party and carried tuple) are what an
  auditor checks. Two defects (R-20 FX rounding, R-21 sub-ledger conflict). On the audit's **Q4** my
  recommendation is: keep the real vouchers (the owner's companies have kept their books this way for
  years and auditors expect to see the documents), **and** teach the AR/AP/reconciliation views to ignore
  the two kinds (`voucher_subtype in ('Closing Entry','Opening Entry')`) through the same
  `apply_additional_conditions` wrapper that already hides them from the flow statements; refuse the close
  for a company with stock or fixed assets until G/H1 make the Period Closing Voucher Tafsili-aware. The
  "presentation-only documents" alternative gives a wrong trial balance for the old year and the PCV
  alternative does not close the balance sheet, which Iranian books require.
- **Register:** the model (one gapless number per company and fiscal year over every voucher doctype,
  statuses that only move forward, renumbering restricted to Temporary) is right. The counter and guard
  problems (`H-5`, `H-6`) are being fixed in step 6 with Q5 answered "number at posting, serialised"; that is
  the correct choice for an Iranian office (the number must exist when the سند prints) at the cost of
  serialising postings per company.
- **Cheques:** the lifecycle and the accounts per step match practice (§4.4 for the detail).
- **Jalali:** periods, leap years and short years are handled; two edge cases (R-9, R-10).
- **Rounding and magnitude:** `Decimal` in the books, `flt` on whole Rials (exact below 2^53), JS
  formatting safe at 1e13; the only defect is the half-even rounding of printed statements (R-8).

### 6.3 Data safety

Good: savepoint discipline in the checks, idempotent patches, the correction document's preview, approval
and tie-out, the year-end's tie-outs and reversal. Weak: DDL from a form and in every migrate; commits
inside import requests; `frappe.flags.tafsili_mirror` as a request-wide switch (§4.3 for what else it
skips); the persistent test companies in the development database (audit Q3; my answer: delete them once
step 12 lands, and never create them on a production site).

### 6.4 Security

No `allow_guest`, no injection, no secrets. Step 4 closed the real holes. Residuals in §4.4/§5.

### 6.5 Frappe/ERPNext conventions

- DocType JSON is clean (naming rules set, `track_changes` on the documents that matter, child tables
  without permissions, standard reports with `prepared_report: 0`).
- **One Frappe module for 40 DocTypes** is fine for a single app; the empty `Accounting` module should go.
  I do **not** recommend splitting DocTypes across Frappe modules by domain: it changes `module` on 40 rows
  and the folder paths for no user benefit; the Python packages already carry the domain structure.
- Custom fields and property setters are code-generated but carry no `module` (audit `M-1`, step 9).
- Translations: a 988-row `fa.csv` with the legacy format; v16 apps ship `locale/fa.po` (step 15). The
  `_()`-less Persian strings (`ledger_reports/*`, `calendar.py`, `statements.py`) should be wrapped before
  the move so the extraction catches them.
- Tests: the convention is `IntegrationTestCase` under `tests/` or next to the code, run with `bench
  run-tests`; the 52 bench-execute checks must become that (step 12). Until then one runner (`suite.txt` +
  `run_checks.py`, §7) at least makes the suite one command that always rolls back.
- Tooling: ruff and prettier configured and green; pre-commit not installable on the Windows host
  (documented); `package.json` has `npm test`.

### 6.6 Roadmap

What the roadmap (`tafsili_roadmap.md` §5) gets right: the critical path (A → B ∥ C → D → I-core → E),
"T1 and the correction document before the first real month-end", J starting early. What I would change:

1. **Close the core before widening.** C1 (Iranian chart template), C2 (account roles tool) and C3 (company
   wizard) are the only things between "the two real companies cannot run any native flow" (roadmap §1.3)
   and a company that can. They are listed as L/M/M and not started while EPS dilution, comparative
   restatement and consolidation hooks were built. Do C1-C3 next.
2. **One synthetic year end, end to end, before any new statement feature.** Open a company from Excel
   (C4), post a year of invoices, payments and cheques with layers, close it (H2), open the next year, and
   run every book and statement on both years; fix R-1..R-4 against that fixture. This is the test the
   roadmap's acceptance §6.5 promises and nothing runs today.
3. **Register and year-end hardening (audit steps 6 and 8) before E2-E4.** They gate the first real month
   end; Sales Invoice discount/deferred/POS rows do not.
4. **Cut or defer:** the nine non-accounting Jalali adapters (drop); desk themes (move to a tiny separate app
   or drop: 66 KB of CSS per page and a regression on every Frappe minor, for one user); the Nosa importer
   out of the package unless a third company arrives with Nosa data (audit Q9); B7 automatic creation (stay
   deferred); T3 fast voucher entry (good, but after C1-C3).
5. **HR/payroll (F) and stock (G) are each larger than the whole app today** (the payroll analysis found a
   dozen HRMS defects to work around). Treat them as separate products with their own designs, not roadmap
   phases, and do not start either before a native company has closed a year.
6. **Missing from the roadmap for a Persian-speaking office to run natively:** an Iranian workspace
   (nothing in the app is reachable from navigation; `/app/rah-parvaz` is 404, audit `M-23`); the «سطح»
   wording pass (done for translations here); a printed General Journal / legal books with page continuity
   (J3); VAT and the Moadian system (acknowledged in §9 as "tracked elsewhere", but it is a go-live blocker
   for any trading company, unlike several listed phases); backup and a production deployment profile (audit
   step 16).
7. **Over-engineered for the current stage:** `Financial Reporting Profile` with notes, labels and template
   history; `Comparative Restatement` and `Dilutive Potential Share` DocTypes with zero records; three desk
   theme families; nine report adapters; the person card's identity-based role merging (nice, but J2 lists
   twelve more reports and none of the aging/person statement ones exist). None of this is wrong; it is
   early.

### 6.7 Known loose ends from the brief, verified

| Loose end | State | Recommendation |
|---|---|---|
| Register off until `backfill_voucher_register` runs | **resolved**: the patch ran on 2026-10-27, `Voucher Register Settings.enabled = 1` (read-only query) | fresh installs run the patch too (`switch_on()`), so the default is "on"; the audit's Q5 confirms it |
| Year-end rows skip the Tafsili check through `frappe.flags.tafsili_mirror` | present: `year_end/engine.py:190-198` sets both `doc.flags` and the request-wide `frappe.flags`; `tafsili/stages.py:72,170,406` read it | §4.3 says what else the request-wide flag skips; the doc flag alone is the right scope if the GL Entry stage can see its voucher's flag (it can: `stages.py:406` reads `doc.flags`) |
| Year end depends on `Closing Entry` / `Account Closing Entry` voucher types from `document_kinds.py` | present and correct: `ensure_voucher_types` runs in `after_migrate` and in the reclassify patch, and `validate_closing_type` gates them to Accounts Manager (step 4) | fine; document the dependency in `year_end_design.md` |
| Cheque flow reuses `bank_account` on notes rows | the Cheque stores `own_bank_account`; `run_step(..., bank_account=None)` lets a step change it (`document.py:223-226`) and the vouchers put the Bank Account on the notes-in-collection side | §4.4 |
| Identity rules written from memory | R-18 | fix the economic code, downgrade the postal code to a warning |
| Stale `tafsili_account` column | **resolved**: not in the live schema | remove `STALE_COLUMNS` handling only together with the migration module (never, while the patch lists it) |
| Register number not a column in journal/ledger reports | open (R-19) | the owner's report work |
| Upstream shared `filters` through shallow `$.extend` | **not reproducible on 16.52.1**; the real residual is `name_field` (R-16) | add the six-line guard, report upstream |

### 6.8 Test quality

- Meaningful: yes, unusually so. The checks assert ledger totals, tie-outs and refusals, not just "no
  exception"; the native-flow matrix and the 68-case completion model are real specifications.
- Deterministic and independent of site data: **no**. They need the persistent test company and the 16
  "entries" in it (`test_entries.create`), several assert the names of real fiscal years and companies
  (`test_ledgers.py`), `test_filters` depends on a profile a different session created on the site (the audit
  recorded that failure), and `test_search.benchmark` inserts 100k leaves. `bench execute` commits whatever
  a check leaves behind; the `_isolated` savepoint decorator is applied by convention, not by the runner.
- Untested and important: a multi-year synthetic company (R-1..R-4 would have been caught), the year-end
  on a company with a foreign-currency account (R-20), the register under concurrent posting (step 6 adds
  it), the statements against hand-computed Standard 1 figures (the layouts are checked for completeness, not
  for the numbers of a known case), and the JS layer (five node tests cover the parsers; nothing covers the
  control wrappers).
- Should it become a proper suite: yes, in two steps. (1) Now: one runner that rolls back after every
  check (`run_checks.py` handed over; it is what the audit used for step 5). (2) Step 12: `IntegrationTestCase`
  modules on synthetic companies from `tests/fixtures.py`, run by `bench run-tests --app rahparvaz` on a test
  site, with the live-data reconciliations kept as an explicit read-only acceptance tool.

---

## 7. What this review changed, left alone, and hands over

**Changed (commits on `claude/rahparvaz-review-cleanup-4d5b0f`, each green under ruff and import checks):**
1. `person_card/` merged into `party_identity/` (module `party_identity/person_card.py`, check
   `test_person_card.py`), with two-line shims at the old dotted paths. No hooks, no DocType, no migrate.
2. The 68 Persian translation rows that said «لایه» now say «سطح»/«سطوح», in place, English sources and row
   order untouched.
3. `docs/review/REVIEW.md` and `docs/review/STRUCTURE.md` (this folder).
4. The design documents moved to `docs/design/` (v1 under `archive/`), with their prose references updated and
   a "Documentation" section in `README.md`.

**Deliberately left alone:**
- Everything the audit session owns and is changing (register, memorandum, tafsili, cheque, year_end,
  hooks.py, patches, DocType JSON, financial_reporting, localization, tests), by agreement with that session;
  my findings for those areas are in §4 for it to pick up. The one Persian string in
  `ledger_reports/account.py:215` (the owner is editing the ledger reports).
- **Removals: approved and executed after this report** ("Yes, remove all", 2026-11-01). Nine commits
  remove D-1, D-3, D-10 to D-13, D-15, D-18 to D-20 (`STRUCTURE.md` §4.2 has the outcome per item); the
  Tafsili items D-2, D-4 to D-9 and D-17 went to the audit session for its steps 7 and 12 by agreement, since it
  is editing those files; D-14 stays test-only and D-16 waits for its step 9. All checks of the touched packages
  pass afterwards (9/9), with lint, imports and node tests clean.
- `docs/tafsili_completion_model.py` stays at the docs root (the completion check loads it by path from a
  file the audit session owns); the nine design documents did move to `docs/design/` once step 6 had landed,
  and the four docstrings in that session's files that name the old paths were handed to it.
- `AUDIT.md`.

**Handed over to the audit session:** the F401 list (§4.5), the hooks.py suggestions (R-16 guard, the
`validate` loop), the docs references its files hold, and R-20/R-21 for step 8.

**Decisions needed from the owner** (everything else has a default I took or recommend):
1. **Removal list** (`STRUCTURE.md` §4): approve all, some, or none.
2. **Q4 year-end model:** keep real اختتامیه/افتتاحیه vouchers and hide the two kinds from AR/AP (my
   recommendation), or one of the alternatives in §6.2.
3. **Drop the nine non-accounting Jalali adapters** until their modules are used? (recommend yes)
4. **Desk themes:** separate app, or drop? (recommend a separate app, kept by whoever wants them)
5. **Roadmap re-order** (§6.6): C1-C3 and one synthetic year end before any further statement feature.
6. **Economic code rule:** accept the 1401 regime (10/11 digits) and warn on legacy 12-digit codes?

**Full-suite run:** §8: 50 of 52 checks pass; the two failures predate this branch.

## 8. Verification log

All runs were made from this branch's worktree inside the bench container with `PYTHONPATH` pointing at it,
so the running checkout was never touched; nothing was committed to the database and no migrate, build or
cache clear was run (deploys belong to the audit session).

| Check | Result |
|---|---|
| `ruff check` / `ruff format --check` (pinned 0.14.10) on the rebased tree | clean, 326 files |
| import of every module under `rahparvaz/` | 321 modules, 0 failures |
| every dotted path in `hooks.py` resolves | 54 targets, 0 unresolved |
| every patch in `patches.txt` imports | 10 of 10 |
| `npm test` (node 24) | 5 of 5 |
| the old and new person-card paths resolve to the same functions | yes |
| **bench-execute suite** (52 entry points, `run_checks.py` + `suite.txt`, each rolled back) | **50 passed, 2 failed, 501 s** (not the 40 minutes the brief expected: `bench execute` start-up per check was most of that time) |
| browser (site signed in as Administrator) | the Balance Sheet, P&L and Cash Flow filters do not duplicate on 16.52.1; after Cash Flow, `erpnext.financial_statements.name_field` stays `"section"` and the Balance Sheet formatter stops marking the account column as tree/link (R-16) |

**The two failing checks were already failing on the deployed code** (the audit session reported both before
this run) and are not caused by anything on this branch:
- `rahparvaz.tafsili.test_stages.run_all` → `run_post_submit_check`, `test_stages.py:506`:
  `TypeError: 'TafsiliGroup' object is not callable`. A local variable named `_group` (a group document)
  shadows the helper function `_group` inside the check. A test defect, not a product one.
- `rahparvaz.financial_reporting.test_filters.run_all` → `_check_run`, `test_filters.py:336`: the check
  recomputes each formula line from the shown values, and the fund's Financial Reporting Profile (created on
  the site on 2026-11-01 by another session) selects a layout that hides `NP_CONT`, so the `NP` formula cannot
  be re-derived from what is shown. A limitation of a check that reads live company configuration (the audit's
  step 12 replaces it with synthetic companies).

**Not run:** `bench migrate` on this branch. This branch adds no DocType, patch or custom field; its only
schema-relevant change is none (the person-card move changes Python paths only). The audit session ran the
migrate for step 6 (including its new `v1_1` patch) on the same base this branch sits on.
