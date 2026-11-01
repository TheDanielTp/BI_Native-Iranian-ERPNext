# Structure of `rahparvaz`: what it is, what it should be, what moved (2026-11-01)

Companion to `REVIEW.md`. Section 1 is the layout as found at `573e69a`; section 2 the target; section 3 the
moves done by this review and how to roll each back; section 4 the moves and removals **proposed, not
executed** (removals wait for the owner's approval, and most files belong to the concurrent audit session's
steps); section 5 the duplicated helpers and where each should live; section 6 the structural facts behind
these decisions (import graph, cycles, oversized files, asset scope, translation coverage).

Nothing here changes a database name, a fieldname, a DocType module or a dotted path that the Patch Log
holds. Every move keeps the old import path working through a shim until the owner retires it.

---

## 1. Layout as found

```
rahparvaz/                        app root (editable install: the repo root is on sys.path)
  AUDIT.md                        the audit session's working document (1,230 lines)
  README.md                       Frappe boilerplate
  data-migrations/                one-off company scripts, hyphenated so bench execute cannot import them
  docs/                           10 design documents + tafsili_completion_model.py (executable spec) + review/
  scripts/                        build_persian_input_digits.py, themes/ (3 CSS templates + generator)
  tests/                          5 node tests (*.cjs) run by `npm test`
  rahparvaz/
    hooks.py  modules.txt  patches.txt
    accounting/        document kinds, statement monkeypatch installer
    accounting_import/ Nosa XML importer, import fields, Rial column widening, rial_precision (test-only)
    cheque/            cheque lifecycle, opening cheques, reports
    financial_reporting/ Standard 1 statements engine, classification, EPS, layouts
    ledger_reports/    Iranian books engine (+ acceptance.py probe, + README.md)
    localization/      Jalali adapters (14), exports, prints, digits, number words, desk themes
    memorandum/        انتظامی accounts and ledger (+ migration.py, one-shot, patch-referenced)
    party_identity/    identity rules, report, person card (merged here by this review)
    person_card/       two-line shims at the old paths (this review)
    register/          voucher register
    tafsili/           layered Tafsili: 52 modules incl. sample_data.py (1,965 lines), sample_v2.py, migration.py
    tests/             fixtures.py, test_security_checks.py
    utils/             permissions.py, reports.py
    year_end/          three-step close
    rah_parvaz/        the one Frappe module: doctype/ (40), report/ (14), print_format/ (2),
                       financial_report_template/ (3)
    patches/v1_0/      10 patches
    public/js (20 files, 1 bundle entry), public/css (8), public/fonts (2 + licences)
    translations/fa.csv (988 rows)
```

Facts that shape the decision (details in §6):
- Python packages are **by domain**, which is right. The Frappe module is one, `Rah Parvaz`, plus an empty
  `Accounting`. The 40 DocTypes and 14 reports all live under `rah_parvaz/`.
- 71 of 72 `test_*.py` files sit beside the code; 41 are `bench execute` scripts, 21 real `TestCase` modules,
  10 bare functions. Node tests have their own root (`tests/`).
- 8 package-level import cycles, all through lazy (function-level) imports; only two lazy imports dodge a
  real module cycle, the other ~68 only hide package cycles.
- 9 of 10 global JS files are justified as global; two (`ledger_columns.js`, `performance_statements.js`)
  serve one or two reports.

---

## 2. Target layout

This agrees with `AUDIT.md` §11 (one app, packages by domain, DocTypes stay in `Rah Parvaz`, a `setup/`
package for schema, bundles, `locale/fa.po`, real tests) and differs in three places, marked **(differs)**.

```
rahparvaz/
  README.md                       one paragraph per subsystem, how to run the checks, where the designs are
  docs/
    design/                       the nine design documents (differs: audit keeps docs/ flat)   [done]
    design/archive/               tafsili_design.md (v1), superseded                            [done]
    tafsili_completion_model.py   stays here while tafsili/test_completion.py loads it by path (P-1 remainder)
    review/                       REVIEW.md, STRUCTURE.md
  data-migrations/                unchanged
  scripts/                        unchanged (build tools whose outputs are committed)
  tests/                          node tests, unchanged
  rahparvaz/
    hooks.py                      thin; master list read from tafsili.registry; no "*" events (audit step 6)
    setup/                        NEW (audit step 9): every custom field and property setter with module="Rah Parvaz",
                                  after_install == after_migrate, Rial capacity through property setters
    accounting/                   document kinds, statement hooks, + tree.py (one Kol/Moein derivation, differs: new)
    accounting_import/            Nosa importer only, renamed data_import/ when it is generalised (audit Q9)
    cheque/  register/  year_end/  memorandum/  tafsili/  party_identity/   unchanged as packages
    financial_reporting/  ledger_reports/  localization/                      unchanged as packages
    utils/                        permissions.py, reports.py, + digits.py (one digit converter), + savepoint in tafsili/safety.py stays
    rah_parvaz/                   unchanged (one Frappe module; the empty "Accounting" Module Def removed, audit step 10)
    tests/                        IntegrationTestCase modules per package, fixtures, one bench-execute acceptance list (audit step 12)
    public/js/rahparvaz.bundle.js, public/css/rahparvaz.bundle.css      (audit step 13)
    locale/fa.po                  (audit step 15)
```

**Decisions and why**
1. **Keep packages by domain; do not fold them into fewer top-level packages.** Twelve domain packages of
   200-7,000 lines each are the right granularity for this app; a `core/` or `accounting/` umbrella would only
   add a path segment. The one merge worth doing was the one-module `person_card/` into `party_identity/`
   (done, §3). `accounting/` (document kinds + statement hooks) and `utils/` are small shared bases and stay.
2. **Keep one Frappe module.** Moving DocTypes between Frappe modules rewrites `module` on 40 rows and every
   folder path for no user benefit; the Python packages already carry the domain structure. Remove the empty
   `Accounting` Module Def (audit step 10).
3. **Tests move into `rahparvaz/tests/` as they are converted** (audit step 12), not before: moving a
   `run_all` script changes its `bench execute` path, which the owner's scratch runners and the memory notes
   name. Convert and move in the same commit, per package.
4. **`docs/design/` (differs).** Ten design documents, an executable model and a review folder in one flat
   `docs/` is already hard to scan; a `design/` folder with an `archive/` for the superseded v1 is cheap. Code
   references to `docs/*.md` live in five files (three owned by the audit session), so the move waits for its
   step 6 to land and is done in one commit with the reference fixes (agreed with that session).
5. **One Kol derivation and one digit converter (differs: the audit lists them as duplication, not as
   modules).** `accounting/tree.py` (from the trial balance's `get_account_structure`, the most complete of
   five copies) and `utils/digits.py` (from `tafsili/text.normalize_digits` and `display_digits.to_persian`),
   §5.
6. **`sample_data.py` and `sample_v2.py` leave the product package** with step 12 (they are fixtures that
   create persistent companies); until then they stay where the checks import them from.

---

## 3. Moves done by this review (branch `claude/rahparvaz-review-cleanup-4d5b0f`)

| Commit | Move | Why | Roll back |
|---|---|---|---|
| `b94ac6e` | `rahparvaz/person_card/card.py` → `rahparvaz/party_identity/person_card.py`; `person_card/test_card.py` → `party_identity/test_person_card.py`; the Person Card report imports the new path; `person_card/__init__.py`, `card.py`, `test_card.py` become two-line shims (`from rahparvaz.party_identity.person_card import *`, `run_all` re-export) | the card is the report side of party identity (one person across roles via identity numbers); a one-module package is noise; nothing in hooks, JSON or JS names the package, and the Report's module path (`rah_parvaz/report/person_card`) is unchanged, so **no migrate, no DocType change** | `git revert b94ac6e` (pure file move + import line); or keep and delete the shims once no script outside the repo names `rahparvaz.person_card` |
| `c77ce73` | `translations/fa.csv`: 68 rows «لایه» → «سطح»/«سطوح», in place | the owner's settled term for a Tafsili layer | `git revert c77ce73`; the rows keep their line numbers, so the concurrent session's appended rows merge cleanly |
| (this) | `docs/review/REVIEW.md`, `docs/review/STRUCTURE.md` | deliverables | delete the folder |
| (this) | the nine design documents → `docs/design/`, the superseded v1 → `docs/design/archive/tafsili_design.md`; prose references inside them updated; a "Documentation" section in `README.md`. **`docs/tafsili_completion_model.py` stays at the docs root** because `tafsili/test_completion.py:20` loads it by file path (`MODEL_PATH`); moving it needs that file's owner and would break the check in between | one folder for designs, one for reviews, the archive marked | `git mv` back; four code docstrings in the audit session's files name the old paths (list sent to that session): `register/__init__.py:2`, `cheque/__init__.py:1`, `rah_parvaz/doctype/cheque/cheque.js:1`, `year_end/__init__.py:2` |

Verified after the moves: ruff check and format clean (pinned 0.14.10); all 318 modules import from the
worktree inside the bench environment; all 52 `hooks.py` dotted paths resolve; all 10 patches import; the old
and new person-card paths resolve to the same functions.

---

## 4. Proposed, not executed

### 4.1 Moves (owner of the files in brackets)

| # | Move | Owner | Needs | Risk |
|---|---|---|---|---|
| P-1 | **done** (§3) for the `.md` files; still proposed: `docs/tafsili_completion_model.py` → `docs/design/` together with `tafsili/test_completion.py:20` (`MODEL_PATH`) and the docstrings at `tafsili/completion.py:5`, `test_completion.py:3` | audit session (step 7 touches those files) | one commit, model and path together | none |
| P-2 | `ledger_columns.js`, `performance_statements.js` out of `app_include_js` into the reports that use them (or the bundle) | audit step 13 | hooks.py | none |
| P-3 | `accounting/tree.py`: one `account_structure(company)` (leaf → Kol → group) used by the trial balance, `ledger_reports/presentation.py`, `financial_reporting/statements.py`, the classification review | ledger/statement owners | tests of the four consumers | low |
| P-4 | `utils/digits.py`: `to_persian`, `to_latin` (both Arabic sets) replacing `calendar.PERSIAN_DIGITS`, `statements._persian` and the inline `maketrans`, `party_identity/checks.PERSIAN_DIGITS`; `tafsili/text.normalize_digits` becomes an import of it | localization/tafsili owners | the `title_key` index depends on `normalize_digits` staying byte-identical: keep its behaviour, test with the search check | low |
| P-5 | `tafsili/settings.py`: one `VOUCHERS` table (doctype → header fields, row tables, account field, party fields) from which `HEADER_COLUMN_DOCTYPES`, `posting.ROW_ACCOUNTS`, `stages.voucher_rows` derive; `correction.INVOICES` (dead) goes | audit step 7 | the matrix and stages checks | medium (touches the hot path) |
| P-6 | `hooks.py` master loop iterates `tafsili.registry.MASTERS`; `tafsili_masters.js` receives the list from the server (boot or an existing xcall); `type_templates.SHIPPED` references the registry | audit step 7 (`M-13`) | a `"*"` guard for unregistered masters, or refuse them | medium |
| P-7 | `cheque/__init__.py` gets the one open-status tuple; `reports.py:15-16`, `opening.py:263`, `person_card.py:18`, `cheque_list.js:15`, `cheque_statement.js:21-30` read it (the JS through the report's filter options or a constant served once) | audit step 8 | fixes `cheque_list.js` omitting *In Collection* | low |
| P-8 | `tafsili/safety.py`: a `savepoint(label, dry_run=False)` context manager replacing the hand-rolled copies in `accounting_import/masters.py`, `vouchers.py`, `cheque/opening.py`, `tafsili/account_tools.py`, `tafsili/excel.py`, `tafsili/opening.py`, `rah_parvaz/doctype/tafsili_leaf/tafsili_leaf.py` | audit steps 7-9 | savepoint-hygiene check | low |
| P-9 | `rahparvaz/person_card/` shims removed | me | the owner confirms no external script names the old path | none |

### 4.2 Removals (verified dead; **approved by the owner on 2026-11-01, "remove all"**)

**Outcome.** Executed on this branch, one commit per package, each message carrying the grep evidence:
D-1 (`0c7382c`), D-3 (`1a21494`), D-10 (`3db3097`), D-11 (`4b43bf2`), D-12 and D-13 (`5968100`), D-15
(`3d6a107`), D-18 and D-19 (`e32a4e4`), D-20 (`8f14ce8`; 40 rows, see below). Handed to the audit session by
agreement, because it is editing those files next: D-2, D-4 to D-9 in its step 7 (it will confirm the Tafsili
removals with the owner itself), D-17 in its step 12 (folded into the real tests, not deleted). Kept on purpose:
D-14's `balance`/`rebuild_all` (test-only, the audit agreed) and `TAFSILI_COLUMNS` (in `memorandum/posting.py`,
the audit's file; its last user went with D-1); D-16 waits for the audit's step 9. After the removals: ruff and
format clean, 321 modules / 54 hook targets / 11 patches import, node tests 5/5, and the checks of every touched
package pass (memorandum, register ×2, cheque reports, year end, inheritance, person card, ledger suite,
classification review: 9/9).

**D-20 as executed.** The whole-string search over-counted: eight of the 74 "stale" rows are messages the
code builds from concatenated literals (`setup.py` descriptions, `tafsili_group.py`, `ledger_reports/tafsili.py`,
`layouts.py`, `preflight.py`) and are live; the layer labels (`Tafsili 5`…, `Receivable/Payable/Paid From/Paid
To Tafsili 1-4`) and theme modes (`Firuzeh Dark`…) are built at run time and are live. 40 rows went, each
verified as a whole and by a distinctive fragment, and absent from frappe/erpnext/hrms as well; row 276 went
because the live wording has its own row (401).

Grep = whole-word hits over every tracked file type (`py js json html txt md csv cjs`), excluding the
definition itself, `AUDIT.md` and `docs/`. "Patch-referenced" means `patches.txt` lists a patch that imports it,
so a fresh install needs it importable.

| # | Item | Lines | Evidence | Verdict / how to remove |
|---|---|---|---|---|
| D-1 | `rahparvaz/memorandum/migration.py` (whole module) | 497 | imported only by `patches/v1_0/migrate_memorandum_to_ledger.py:4,13`; `old_model_exists()` returns False on every site now; also imports the two companies' source-kind maps | **patch-referenced**: delete the module and reduce the patch body to a no-op (keep the line in `patches.txt` so executed-patch logs stay consistent) |
| D-2 | `rahparvaz/tafsili/migration.py` (whole module) | 383 | imported by `patches/v1_0/migrate_tafsili_to_layers.py`; `migrate()` returns `{"skipped": ...}` when the old tables are gone | same treatment as D-1; also carries `STALE_COLUMNS` for the already-dropped `tafsili_account` columns |
| D-3 | `rahparvaz/ledger_reports/acceptance.py` | 280 | no `run_all`; its two `run_*_probe` functions have 0 references; built on the dead "allocation" vocabulary; one unused import | delete (audit step 12 lists it) |
| D-4 | `rahparvaz/tafsili/validation.py`: `validate_sales_invoice`, `validate_purchase_invoice`, `validate_gl_entry` | ~60 | 0 references (hooks name `stages.*`); the module docstring "the hooks refer to them" is false; `validate_journal_entry` is used by `sample_data.py:14` | delete the three, or the module after `sample_data.py` imports `stages.complete_voucher` |
| D-5 | `tafsili/sales_invoice.py:23-42` `posting_rows`/`_HeaderRow`; `purchase_invoice.py:18-33` same | ~40 | in-file only; replaced by `stages.voucher_rows` | delete |
| D-6 | `tafsili/layers.py:241 validate_row`, `tafsili/utils.py:16 natural_layer_sort`, `tafsili/correction.py:24 INVOICES` | ~30 | 0 references each | delete |
| D-7 | `tafsili/bulk.py:20 LINK` and the "Link pairs" kind; `fa.csv:532` "Link pairs" | ~15 | no DocType option, no JS; raises `KeyError` if ever selected | delete (and the translation row) |
| D-8 | `tafsili/registry.py` `master_info(row=...)` parameter | 5 | 9 call sites, all single-argument | simplify the signature |
| D-9 | `tafsili/api.py`: `connection_remove:202`, `bulk_start_disconnect:289`, `account_below:442` (whitelisted) | ~20 | no `frappe.call`/`xcall`/`get_attr`/JSON `method` string anywhere; `bulk.start_disconnect` itself stays (used by `bulk.retry`) | remove the endpoints, or wire the buttons that were planned (B3 "disconnect many" exists in the design) |
| D-10 | `financial_reporting/inheritance.py:140 classification_source` (whitelisted) | 17 | tests only (`test_inheritance.py`); no UI caller | drop the `@frappe.whitelist()` or the function |
| D-11 | `register/status.py`: `assert_status:229`, `STATUSES` (`register/__init__.py:6`) | 10 | 0 references (`status_of:224` is test-only) | delete (`status_of` stays for the test) |
| D-12 | `cheque/reports.py:15-16 OPEN_STATUSES / CLOSED_STATUSES` | 2 | 0 references | fold into P-7 |
| D-13 | `year_end/__init__.py:8 STEPS` | 1 | 0 references (the `STEPS` in `cheque/__init__.py` is another symbol, used) | delete |
| D-14 | `memorandum/posting.py` `TAFSILI_COLUMNS:23`, `balance:147`, `rebuild_all:136` | ~25 | `TAFSILI_COLUMNS` only from D-1; the other two test-only | `TAFSILI_COLUMNS` with D-1; keep the two or move them to the test |
| D-15 | `accounting_import/masters.py:80 complete_reference_masters`, `service.py:59 create_batch_from_path`, `vouchers.py:94 validate_sample` | ~60 | 0 references; `create_batch_from_path` is a CLI helper by docstring | keep `create_batch_from_path` if the Nosa importer stays a product tool (audit Q9), delete the other two |
| D-16 | `accounting_import/rial_precision.py` | 31 | `configure` used only by `cheque/test_cheque.py:78` | audit step 9 folds the IRR setting into `setup/`; then delete |
| D-17 | `tafsili/test_native_flows2.py` | 117 | three checks that duplicate `test_matrix` cases; not in any runner | merge into the matrix or delete |
| D-18 | `jalali.bundle.js:67 window.rahparvaz.calendar` export; `report_tables.js` exports `rtlContent`, `prepareColumns` | 5 | 0 readers (node tests import `dates.js` directly; only `fitColumns` is used outside) | delete the exports |
| D-19 | `rahparvaz/public/.gitkeep` | 0 | the folder is populated | delete |
| D-20 | `fa.csv`: 74 rows whose source string appears nowhere in the repo (first ones: "Tafsili Setup", "Tafsili Layer Rules", "Account Tree", "Select Tafsili", "Tafsili Summary", "Full Code", "Memorandum Voucher Lines", "Link pairs"); 101 more survive only as bare literals (e.g. trial-balance column labels built without `_()`, which Frappe may still translate client-side: **verify, do not delete**) | 74 rows | AST + grep pass | delete the 74 with the `.po` migration (audit step 15) |

Test-only helpers in production modules, to move with step 12 rather than delete: `party_identity/checks.
make_national_code`/`make_legal_id`, `financial_reporting/statements.gl_result`, `preflight.
system_account_labels`, `bulk.BACKGROUND`.

Unused imports hidden by the `F401` ignore (ruff, isolated run, non-test files): `tafsili/correction.py:14
getdate`, `:16 completion`; `tafsili/excel.py:13 connection`; `tafsili/posting.py:3 frappe`;
`ledger_reports/acceptance.py:17-19` (D-3). Two are **intentional re-exports and must stay** with a marker:
`rah_parvaz/doctype/cheque/cheque.py:1 Cheque` (controller lookup) and the three `get_xlsx_styles` imports in
the statement reports (Frappe's xlsx export hook). Re-enabling `F401` in `pyproject.toml` with `__all__` on those
four files keeps this from recurring.

---

## 5. Duplicated helpers: where each should live

| Concern | Copies today | Canonical |
|---|---|---|
| Persian/Arabic ↔ Latin digits (Python) | `localization/calendar.py:27`, `localization/display_digits.py:5,9`, `financial_reporting/statements.py:439,967`, `tafsili/text.py:10,35`, `party_identity/checks.py:3,7` | `utils/digits.py` (P-4): `to_persian` from `display_digits` (both Arabic sets, already a jinja method), `to_latin` from `tafsili/text.normalize_digits` |
| the same in JS | `persian_digits.js:9-21`, `jalali/dates.js:13-19`, `performance_statements.js:4-8`, `iranian_statement_of_financial_position.js:3,21-32` | `window.rahparvazDigits` (`persian_digits.js`: desk and web, null-safe, handles ٬/٫); `dates.js` keeps its two-line copies because it is a Frappe-free ES module tested by node; the other two call `rahparvazDigits` |
| savepoint wrappers | `tafsili/safety.run_in_savepoint` + 9 hand-rolled copies (§4.1 P-8) | `tafsili/safety.py`, with a `dry_run` variant |
| Kol derivation | `iranian_trial_balance.get_account_structure:135-166`, `ledger_reports/presentation.py:63-66`, `ledger_reports/core.py:220-227`, `financial_reporting/statements.py:190-224`, `account_classification_review.source:81-92`, `inheritance.classification_source` (dead) | `accounting/tree.py` from the trial balance's version (P-3) |
| master doctype list | `hooks.py:242-255`, `tafsili/registry.MASTERS`, `tafsili_masters.js:13-26`, `type_templates.SHIPPED`; party subsets in `completion.py:36`, `health.py:21`, `hooks.py:266`, `cheque/document.py:60-63`, three report JS Select options | `tafsili/registry.MASTERS` (the only one with company/title/eligibility fields); `hooks.py` iterates it, JS receives it (P-6) |
| voucher type → row tables/account fields | `settings.HEADER_COLUMN_DOCTYPES`, `posting.ROW_ACCOUNTS`, `stages.voucher_rows`, `correction.INVOICES` (dead), `sales_invoice/purchase_invoice.posting_rows` (dead) | one `VOUCHERS` table in `tafsili/settings.py` (P-5) |
| party → title field | `registry.py:18-21`, `cheque/document.py:53-58`, `party_identity/report.py:11-16`, `party_identity/setup.py:5-10`, `tafsili/opening.py:202-204` (no Shareholder), `tafsili/connection.py:20-21` | `registry.master_info(doctype)["title_field"]` (falls back to `meta.title_field`) |
| open-cheque statuses | `cheque/__init__.py:40`, `cheque/reports.py:15-16` (unused), `:59` inline, `cheque/opening.py:263`, `party_identity/person_card.py:18`, `cheque_list.js:15` (**omits In Collection**), `cheque_statement.js:21-30` | `cheque/__init__.py` (P-7) |
| amount formatting / words | `localization/number_words.amount_in_words` (sole, fine); JS `performance_statements.amount()`, `format_position_axis_number` | `rahparvazDigits.formatAmount` in `persian_digits.js`; the axis formatter delegates digits to it |

---

## 6. Structural facts (from a read-only AST pass over the tree at `b94ac6e`)

**Import graph between packages (non-test code), one example each.**
`accounting → memorandum` (document_kinds.py:362, lazy); `accounting_import → accounting` (source_kinds.py:8),
`→ tafsili` (masters.py:8); `cheque → tafsili` (6, document.py:7), `→ localization` (opening.py:80, lazy),
`→ utils`; `financial_reporting → accounting` (statements.py:14), `→ localization` (10), `→ rah_parvaz` (5,
eps.py:17), `→ utils`; `ledger_reports → accounting` (4), `→ tafsili` (24), `→ rah_parvaz` (acceptance.py:13
only); `localization → accounting` (8, standard_reports.py:24); `memorandum → accounting`, `→ accounting_import`
(both only migration.py), `→ tafsili` (posting.py:49, lazy); `party_identity → tafsili, utils`; `patches → five
packages`; `rah_parvaz → accounting 7, cheque 4, financial_reporting 20, ledger_reports 9, localization 4,
party_identity 2, register 2, tafsili 17, utils 2, year_end 1`; `register → tafsili` (printing.py:6);
`tafsili → accounting_import` (schema.py:14, lazy), `→ cheque` (4, all lazy: api.py:406,417,425, schema.py:17),
`→ memorandum` (sample_v2.py:13 only), `→ rah_parvaz` (api.py:251, lazy), `→ register` (correction.py:175,338,
lazy); `year_end → tafsili` (closing.py:94, lazy).

**Cycles (8 two-package cycles):** accounting↔memorandum, accounting_import↔tafsili, cheque↔tafsili,
memorandum↔tafsili, register↔tafsili, rah_parvaz↔tafsili, financial_reporting↔rah_parvaz,
ledger_reports↔rah_parvaz; longer ones through `rah_parvaz`. Two vanish with D-1 and D-3 (`memorandum/
migration.py` carries both memorandum→accounting edges; `acceptance.py` is the only ledger_reports→rah_parvaz
edge); `tafsili → memorandum` is only the sample script. Of 70 function-level imports in product code, only
two dodge a real module cycle (`accounting/document_kinds.py:210` ↔ `statement_hooks`, `tafsili/layers.py:424`
↔ `completion`); the rest hide package cycles that would import cleanly at module level today. `tafsili/api.py`
alone has 40 lazy imports of its own siblings (a facade by design).

**Oversized or mixed files (> 450 lines, product code):** `tafsili/sample_data.py` 1,965 (fixture + six
checks + factories in one module); `financial_reporting/statements.py` 969 (engine, Jalali headings,
restatement, consolidation, integrity checks, a test helper and presentation); `localization/standard_reports.py`
700 (three engine subclasses + five report wrappers + ratios); `tafsili/correction.py` 618 (permissions,
candidate rows, register coupling, apply/reverse **and** leaf merge/unmerge, a second feature);
`iranian_trial_balance.py` 576; `tafsili/layers.py` 558 (rule model, cache, validation, digit normalisation,
leaf search, usage checks); `tafsili/health.py` 556 (fine, 15 checks); `completion.py` 499 (coherent);
`memorandum/migration.py` 497 (D-1); `stages.py` 489; `connection.py` 481; `api.py` 452 (facade, fine).

**Global assets (`app_include_js`) and their real scope:** `tafsili_entry.js` (shared by the five doctype
scripts: bundle it), `tafsili_masters.js` (list views of 12 masters: global), `ledger_navigation.js` (patches
`open_general_ledger`: borderline), `voucher_register.js` (every submitted form: global), `persian_digits.js`
(global), `report_tables.js` (DataTable patch global, exports single-report), **`ledger_columns.js` (one
report)**, **`performance_statements.js` (two reports)**, `desk_themes.js` (global). Cache busters: 13 of 16
`?v=` values are older than the file's last commit (every public file changed on 2026-10-27); the bundle
gives hashed names for free.

**Translations (`fa.csv`, 988 rows):** 1 duplicate source (`Source Voucher Line Key`, rows 98 and 113, two
translations); 175 rows whose source is in no `_()`/`__()` call or JSON label, 74 of them nowhere in the repo
(D-20); **342 code and JSON strings have no row** (156 Python, 158 JSON labels, 28 JS; 109 are
`throw`/`msgprint` messages, concentrated in `accounting_import/`, `cheque/reports.py`,
`financial_reporting/layouts.py` and `statements.py`). Generic JSON labels are covered by core translations;
the gap that matters is the app's own messages.

**Repo hygiene:** `AUDIT.md` (112 KB) at the root is a working log shipped with the app (keep until the
audit closes, then move it under `docs/review/`); `docs/tafsili_completion_model.py` is an executable spec
never run by `bench run-tests` (the completion check runs its cases); `data-migrations/veresk_legacy_cleanup.py`
is a destructive company script kept in git on purpose (README says so); the two build tools in `scripts/` commit
their outputs beside them; `rahparvaz/ledger_reports/README.md` is the only in-package README (move its content
to `docs/design/` with the others, or keep the pattern and give every package one).
