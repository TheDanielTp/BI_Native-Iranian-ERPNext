# AUDIT — everything added on top of stock Frappe / ERPNext on this bench

**Status:** Phases 1–3 delivered (read-only). **The plan was approved on 2026-10-27**, with my recommended defaults for the questions not yet answered. Phase 4 is in progress: see [Phase 4 progress](#phase-4-progress).
**Date:** 2026-10-27.

### Phase 4 progress

**Step 0 — secure the work: done, except the push.**

- **Base:** the live line `codex/iranian-ledger-reports` @ `183f7ea` (Q1 default). Branches:
  - `refactor/base` marks the secured baseline.
  - The work continues on `claude/erpnext-audit-cleanup-995f82`.
- **Committed on top of `183f7ea`.** All of the main checkout's uncommitted work, split by origin with the help of the pre-upgrade snapshot `update-backup-20261027/code/rahparvaz-20261027.tgz` (10:56):
  - `49b5661`, `419622f`: the desk-theme commits, cherry-picked from `feat/desk-themes` (identical content).
  - `c1fbdea`: fund SQL source kinds; retire the fund workbook importer.
  - `619daa5`: year-end documents left out of flow statements; reports kept interactive.
  - `b0dc5a7`: Iranian performance statements and account classification (`financial_reporting`).
  - `7d6edf3`: desk themes adapted to Frappe 16.53, plus the template generator.
  - `6ab33eb`: fixes after the 16.53 / 16.52.1 upgrade. All of them come from the upgrade-fix session, except the 2-line Percent-digit fix in `persian_digits.js`, which came from the theme-rework session.
  - `cbd7f15`: ledger stripe shading.
- **Verified:** the committed tree equals the running checkout, apart from line endings and the items deliberately left out.
- **Left out (Q11 default):**
  - `accounting_import/fund_sql.py`, `scripts/extract_fund_sql.py` and `accounting_import/veresk_statement_categories.py` (one-off, company-specific; step 2 moves them out of the package);
  - `reports/`, `research_notes/`, `docs/sandogh_statement_reconciliation_1404.docx` (real company figures);
  - folders that are empty or contain only `.pyc` files (git doesn't track them; step 1 deletes them).
- **Main checkout left as it was:** the main checkout (`apps/rahparvaz`, which the bench runs) was **not touched**. It is still on `codex/iranian-ledger-reports` with the same files uncommitted.
- **Other sessions:** the two sessions that edit it ("Fix rahparvaz breakages after Frappe/ERPNext upgrade", "ERPNext aesthetic theme") confirmed their work was finished, and they are holding edits.
- **`feat/desk-themes` deleted.** It was `0b4158d`; its content is in `49b5661` and `419622f`.
- **Backups:** cron started in the container. The existing 6-hourly `bench --site all backup` job was run once and succeeded for both sites (`logs/backup.log`). It will **stop again if the container is recreated**, until a start command is added to the devcontainer config.
- **Not done: push to GitLab.** `gitlab.psrai.ir` refuses the TLS handshake from this machine (schannel and OpenSSL both fail; curl too), which looks like the server is reachable only over a VPN or the internal network. Nothing is pushed yet: every commit after `c5fc032` (the remote's newest) exists only on this disk. Once the remote is reachable, run `git push origin refactor/base claude/erpnext-audit-cleanup-995f82 codex/iranian-ledger-reports main codex/financial-position-verification claude/erpnext-stock-bpmn-diagrams-dfa8c7`.

**Step 1 — repo hygiene: done, except installing the pre-commit hook and eslint.**

All commits are on `claude/erpnext-audit-cleanup-995f82`, with no behaviour change:
- **`.gitattributes`:** LF everywhere, binaries marked. The index already held LF only. It also dropped the executable bit from the only four files that had it.
- **Empty packages removed:** `config/` and `templates/` held only empty `__init__.py` files.
- **`npm test`:** runs the three node tests.
- **`ruff format`** (ruff 0.14.10, as pinned): 178 files. **Their syntax trees are identical before and after.**
- **Import sorting:** 38 files. Checked statement by statement: only import order and grouping changed.
- **Lint brought to zero:**
  - RUF001–003 are ignored with a reason (162 false positives on Persian text);
  - safe fixes applied, keeping the explanations that followed the dropped `noqa` codes;
  - reviewed behaviour-preserving fixes applied (unused-variable underscores, explicit `zip(strict=False)`, unpacking, `pairwise`);
  - 9 findings fixed by hand.

  `ruff check` and `ruff format --check` now pass on all 308 files.
- **prettier on the JS:** 43 files. **Each one minifies (esbuild) to exactly the same code before and after.** The Iranian ledger script is excluded from prettier and eslint because it contains a Jinja `{% include %}`.
- **`.git-blame-ignore-revs`** lists the three mechanical commits. Use it with `git config blame.ignoreRevsFile .git-blame-ignore-revs`.
- **Checks from the pre-commit config, run by hand:**
  - all 62 JSON files are valid, and the TOML parses;
  - there are no debug statements;
  - the only trailing whitespace is in the Vazirmatn licence text, now excluded from that hook.

**Deployed to the running checkout**
- `apps/rahparvaz` is now on branch `refactor/live`, fast-forwarded to these commits. It got there by a mixed reset onto `refactor/base`, so the working files weren't rewritten.
- Six folders containing only `.pyc` files or nothing were removed from it: `import_veresk/`, `report/statement_of_financial_position/`, `public/js/vendor/`, `www/`, `templates/`, `config/`.
- The six excluded items stay untracked there.

**Not done**
- **Installing the git hook (`pre-commit install`).** `pre-commit` exists only in the container, and a hook installed from there would block every commit made with Windows git, including the other sessions'. It needs `pre-commit` on the Windows host, or all commits made from the container.
- **eslint and the pinned prettier 2.7.1.** pre-commit can't download its Node environment: the TLS connection is cut, like the GitLab push. Formatting used Frappe's bundled prettier 2.8.8 instead.

**Step 2 — move one-off code out: done.**
- **Moved out of the package** into `data-migrations/`:
  - `accounting_import/legacy_cleanup.py` (it deletes the Veresk company), now `data-migrations/veresk_legacy_cleanup.py`;
  - in the running checkout, the untracked `fund_sql.py`, `extract_fund_sql.py` and `veresk_statement_categories.py`, which stay out of git through `.gitignore`.
- **Why a hyphenated folder name:** the repository root is on `sys.path` (editable install), so a plain `migrations/` folder would still be importable with `bench execute`. A hyphen makes it unimportable.
- **`data-migrations/README.md`** says what each script did and how to run one again from a site console.
- **`.gitignore` also covers** `reports/`, `research_notes/` and `docs/*.docx`, which hold real company figures (Q11 default: kept out of git, left where they are).
- **Corrections to the plan:**
  - `tafsili/convert.py` is **not** old-model code. It is the importers' and fixtures' builder from "entire group / specific leaf" rule rows (the shape of the Nosa and Behandish sources), so it stays; only its docstring changed.
  - `accounting_import/rial_precision.py` is a generic IRR whole-Rial setting, not company-specific, so it moves into the setup module in step 9.
  - `ledger_reports/acceptance.py` is a rolled-back development probe and goes with the test scripts in step 12.
- **Verified:**
  - all 303 modules of the app import, and every `after_migrate` and doc-event hook target resolves;
  - no new Error Log entries;
  - the running checkout (`refactor/live`) has nothing untracked; only ignored files remain.

  No hook, schema or asset changed, so no migrate or build was needed.

**Step 3 — Critical/High correctness fixes: done (C-1, H-1, H-2, H-4, M-3, H-11, M-24), plus one new fix (H-17).**

One commit per finding, each with a test:

| Finding | Fix | Test | Verified |
|---|---|---|---|
| **C-1** | A left-out closing document now takes effect from the company's next opening document: re-dated in ERPNext's Balance Sheet path, and folded into the opening or period sums in the template path. With opening documents left out as well, both stay out as before. | `test_closing_documents.py`: 4 tests, on a synthetic company with a late opening document. **Fails on the old code (2 of 4) and passes on the new.** | Fund, real books: total assets **28.49T** at the end of 1403-04 (= ledger before closing) and **30.93T** at the end of 1404-05 (= whole ledger); was 59.42T. |
| **H-1** | A typed ISO date with a year of 1700 or later is Gregorian; Jalali needs a four-digit year from 1200 to 1599. The pure conversions moved to `public/js/jalali/dates.js`. | `tests/test_jalali_dates.cjs` | Browser: `2024-05-10` stays `2024-05-10`. |
| **H-2** | Number inputs drop `٬` and map `٫` to the field's decimal separator. The `persian_digits.js` cache key was bumped. | `tests/test_persian_number_parse.cjs`: 3 number formats | Browser: `۱٬۲۳۴٬۵۶۷` gives 1,234,567. |
| **H-4** | Date controls get a `datepicker` stand-in (`update` sets the field's min/max). | — | Browser: `update({minDate})` sets the field's `min_date`. |
| **M-3** | `obj_to_user` accepts what moment accepts. | — | Browser: works with a string and with no argument. |
| **H-11** | The Trial Balance runs only on the fiscal year ERPNext uses for the company on the start date; the filter lists only applicable years. | `test_company_fiscal_year.py`: 3 tests | — |
| **M-24** | New option "Leave Out the Year's Closing Document". At Tafsili level, a posting with two leaves of the group is refused, as the ledger already does. | `test_closing_and_leaves.py`: 3 tests | — |
| **H-17** (new, fixed) | Company creation with ERPNext's Standard chart failed. The category check refused "Gain/Loss on Asset Disposal" (Expense) under "Other Operating Income"; only categories of another *statement* are now refused. Income/expense crossovers are still listed by the Account Classification Review. | `test_category_statement.py`: 3 tests | — |

**How to run the tests**
- `CI=1 bench --site rahparvaz.localhost run-tests --skip-before-tests --module <dotted module>`. `CI=1` satisfies the runner's test switch without changing `site_config.json`.
- Everything is created inside the test class and rolled back. After the runs there were no `_Test` companies, fiscal years or GL rows left.
- `npm test` runs the 5 node tests.
- Shared fixtures are in `rahparvaz/tests/fixtures.py`.

**Deployed**
- `bench build --app rahparvaz` and clear-cache were run.
- No DocType, patch or schema change, so no migrate.
- No console errors on the Journal Entry form, Iranian Trial Balance or Iranian Accounting Ledger.
- New Error Log entries: only four "From Date cannot be after To Date" from someone entering earlier to-dates in the ledger, which is correct validation. The ledger's defaults parse correctly.

**New findings from step 3 (not fixed: they change existing data, so they need your decision)**
- **H-18 · Fiscal years off the Jalali calendar by a day.** Four global fiscal years were created as Gregorian-length years and don't match Jalali years:
  - 1398-1399 ends on 1399/01/01;
  - 1399-1400 starts on 1399/01/02;
  - 1402-1403 ends on 1403/01/01;
  - 1403-1404 starts on 1403/01/02.

  Veresk's opening documents of 1399 and 1403, dated 1399/01/01 and 1403/01/01 (74 GL rows, plus 2 other rows on 1403/01/01), are therefore filed under the previous fiscal year. Reports by fiscal year include them in the wrong year, and the voucher register numbered them there. ERPNext's daily auto-create keeps making Gregorian-length years. Fixing it means correcting those years (as short years), re-filing the GL rows' `fiscal_year` and the register entries, and deciding about auto-create (Q15).
- **M-25 · Stale Mode of Payment rows.** "Cash" and "Wire Transfer" still name a deleted company (موسسه اعتباری فناوری یکپارچه ایران), a company that no longer exists (راه پرواز) and an old Veresk account. Creating any new company on this site fails, and the Error Log's "set the default account in Wire Transfer" entries come from the same rows. Cleanup candidate for step 10 (Q16).
- **Follow-up (low):** the Iranian ledger's "exclude closing documents" option (off by default) has the same multi-year double count as C-1 when it is ticked. The deferred-closing rule should be applied there too.

**Step 4 — security fixes: done (H-10, H-12, M-6, M-7, M-8, M-9).**

| Finding | Fix |
|---|---|
| **H-10** | `rahparvaz/utils/permissions.py` returns the user's permission condition (`build_match_conditions`) for a raw query, written against the table alias. The Iranian Trial Balance, the Account Classification Review and the statements' GL cross-check now apply it. |
| **H-12** | Cheque `status`, `history` and the opening voucher fields are no longer `allow_on_submit`; the cheque's own steps write them with `db_set`. |
| **M-7** | Voucher Register Settings and Tafsili Settings: write access for System Manager only (was Accounts Manager too). The register's own actions keep their role checks. |
| **M-6** | The Tafsili, opening-balance and open-cheque sheet imports read only a File the user may read. The open-cheque import and temporary-account lookup check the Company. Cancelling a bulk run needs the rights to start one; retry checks read access to the run. Default-leaf labels only for readable Tafsili accounts. |
| **M-8** | Party Identity Check, Person Card and the cheque reports use `get_list` or add the permission condition, so User Permissions apply. |
| **M-9** | "Closing Entry" and "Account Closing Entry" Journal Entries need Accounts Manager or System Manager (patches, migrations and installs exempt). |

**Test:** `rahparvaz.tests.test_security_checks`, 10 tests. The GL-permission case runs the real Trial Balance with a permission condition standing in for a User Permission.

**Verified**
- `bench migrate` applied the DocType changes.
- The 10 new tests pass, and the 13 tests from step 3 still pass.
- The existing cheque lifecycle checks (`rahparvaz.cheque.test_cheque.run_all`, 8 checks) all pass with the locked fields.
- No new Error Log entries come from these changes.
- The devcontainer was restarted between the migrate and the tests, which stopped cron again; it was restarted. It needs a start command in the devcontainer config to survive restarts (see step 0).

**Not changed (low)**
- `connection_connected_names` still returns the names of all connected masters of a doctype the user can read.
- `number_existing_vouchers` (all companies, synchronous, no lock) moves to the register step (6).

**Step 5 — report layer robustness: done (H-3, M-2, M-17).**

| Finding | Fix |
|---|---|
| **H-3** | The Report extension maps each adapted report to its adapter's dotted path, and imports only the adapter of the report being run. If that import fails, the error is logged, the user sees a notice, and the report runs as ERPNext ships it. Other reports are not affected. |
| **M-2** | `accounting/statement_hooks.py` is now the only place that replaces ERPNext or Frappe functions: five functions, all for the statements. It wraps each once, in a fixed order, with one marker. Before wrapping, it checks that the upstream function still takes the parameters the wrapper reads, and refuses with a clear error if not. The wrappers pass every argument through. Before this step, two installers with their own markers both wrapped `apply_additional_conditions`, so after a fast-query block the document-kind conditions were applied twice. |
| **M-17** | <ul><li>**Formulas:** the rounding pass evaluates layout formulas with ERPNext's `FORMULA_FUNCTIONS`. Like the engine, it gives 0 for a formula that can't be evaluated (such as a division by a zero line) instead of crashing the statement.</li><li>**Sync:** a shipped layout is written only when its file changed (the file's hash is kept as a global default). A layout file that fails validation is logged and no longer blocks migrate.</li><li>**Edits:** outside developer mode a shipped layout can't be edited on the site; the message says to copy it and select the copy in the Financial Reporting Profile. In developer mode an edit is still exported to the files.</li><li>**Engine internals:** tests now pin the internals the adapters use (methods, their parameters, data-model fields), so an ERPNext upgrade that changes them fails a test.</li></ul> |

**Q8 (non-accounting adapters): kept.** It has no answer yet, and removing them would delete features, which needs your approval. With H-3 they can no longer take other reports down. Whether to drop them is still open.

**Plan corrections**
- **M-17:** the plan said "stop overwriting templates". Insert-only, as ERPNext does it, would mean a layout fix in a commit never reaches a site without a patch. That contradicts `layouts.py`'s documented design, where the app owns its layouts. So instead, a layout is written only when its file changed, and site edits are refused outside developer mode, so no edit is silently lost.
- **M-2:** the JS prototype patches (`ControlLink`, `QuickEntryForm` and the localization layer's) move to step 13 (one desk bundle).

**Tests:** 20 new tests in 4 modules.
- `rahparvaz.localization.test_report_extension` (4)
- `rahparvaz.accounting.test_statement_hooks` (8: 4 installer tests, 4 engine-contract tests)
- `rahparvaz.financial_reporting.test_layout_sync` (5)
- `rahparvaz.financial_reporting.test_formula_value` (3)

**Existing checks brought up to date:** three of them still asserted the behaviour from before step 3.
- `test_document_kinds.check_statement_exclusion`: the expected totals now follow the deferred-closing rule (C-1).
- `test_foundations.check_account_validation` and `test_account_classification_review`: an income account with an expense category is accepted (H-17), and the review lists it as a root mismatch.

**Verified**
- **Same figures.** 44 report runs on the books of the two real companies give byte-identical results before and after. They cover the five adapted ERPNext statements, the Balance Sheet with closing documents left out, the P&L Margin view, the Iranian Statement of Financial Position, the Iranian P&L (standard and books basis) and the comprehensive income, for each company's two latest years. A second run of the "before" snapshot was identical as well, so the comparison is stable.
- **Existing checks:** 30 of the 31 `bench execute` checks pass. The other, `test_filters.run_all`, fails on the old code too. Since 14:20 today the fund has a Financial Reporting Profile with its own layout, «صورت مازاد درآمد بر هزینه - صندوق». It was created on the site, apparently by the fund-data session, and it hides its `NP_CONT` line, while the check assumes every line a formula uses is shown. That is a limitation of the check, for step 12 (synthetic test companies).
- **Deployed:** `bench migrate`, `bench build --app rahparvaz` and clear-cache all succeeded. Migrate wrote the three shipped layouts once and stored their file hashes. A second sync on the site writes nothing.
- **Tests on the deployed code:** 82 tests in 18 modules pass. They are the 20 new ones, those from steps 3 and 4, and the localization adapters' own tests.
- **Error Log:** no entries come from step 5. After the deploy there are two "Unsupported report periodicity: None" entries (15:42 and 15:53): runs of the Iranian Statement of Financial Position without a periodicity, which the Jalali period builder refuses. That validation hasn't changed since October. Earlier today:
  - two runs of the Iranian Statement of Financial Position without a fiscal year (13:46), which is the report's own validation;
  - three entries left by my first runs of the new tests ("Jalali adapter of Stock Analytics unavailable" twice, and "Shipped layout … not updated"), before the tests mocked the logger. They are test artifacts and can be deleted.
- **Browser:** the Balance Sheet, Iranian P&L and Stock Analytics pages load, with no console errors from the app.

**New finding (low, not fixed): L-14.** The adapted Balance Sheet with a single period (yearly) draws a line chart with one point. Frappe Charts then logs SVG path errors (`M299,undefined`) and `removeChild` errors in the console. The Iranian Statement of Financial Position already switches to a bar chart for one period (`test_single_period_chart_type`); the stock-statement adapters could do the same.

**Step 6 — voucher register: done (H-6, H-5, M-10 numbering and period check, M-7 `number_existing_vouchers`).** Q5, as you answered: numbers are given at posting, and a company's postings are numbered one after another.

| Finding | Fix |
|---|---|
| **H-6** | **Reproduced on this server.** MariaDB 11.8 runs with `innodb_snapshot_isolation` on. When another posting had committed a number after this transaction's first read, the counter's locking read failed with error 1020, so the second of two concurrent postings in a company failed. The counter is now locked and read inside `register.core.latest_committed()`, which turns snapshot isolation off for those statements only: the read waits for the lock and then sees the committed row. The lock is still held until commit, so a rolled-back voucher gives its number back. The daily number is now a locking count taken under the same lock; the non-locking count could give two vouchers the same daily number. |
| **H-5** | <ul><li>**Edits that keep the ledger:** an edit after submit of a Permanent voucher that leaves the ledger as it is goes to the entry's trail.</li><li>**Ledger changes:** a change to the ledger is guarded where ERPNext makes it, in the Repost Accounting Ledger (`before_validate`). It needs the changer role and a reason, like a cancel.</li><li>**ERPNext's own flows:** they mark their saves with `ignore_validate_update_after_submit` (payment reconciliation, process payment reconciliation, asset splits). They are noted in the trail and never refused.</li><li>**Final years:** a Final voucher takes no user edit. Every GL row refuses a date in a fiscal year the register has closed, so new postings, cancellations and reposts are all refused, for everyone, until a System Manager reopens the year. A new index `(company, fiscal_year, status)` keeps that lookup cheap. On existing sites, the patch `v1_1.add_voucher_register_status_index` creates it, because the DocType file itself didn't change.</li></ul> |
| **M-10** | <ul><li>**Numbering:** a memorandum-only Journal Entry gets its register entry on submit.</li><li>**Period checks:** its period check adds ERPNext's period-closing check (`validate_against_pcv`) and the register's closed-year rule, on submit and cancel alike.</li><li>**Backfill and check:** they treat memorandum ledger rows as posting rows.</li><li>**New defect found and fixed:** with an empty accounts table, ERPNext's `validate_stock_accounts` checks every stock account of the company. It refused any memorandum-only entry when one of them held its stock value, as all of a new company's do. That check is now skipped when the entry has no account rows.</li></ul> |
| **M-7** | `number_existing_vouchers` creates the missing counters of the years it numbers, then locks all of the company's counters until it commits, so a voucher posted during the run waits for it. It also checks the System Manager role explicitly. |
| **L-15** (new, fixed) | The print of a cancelled (باطل) voucher showed an empty table: it read only rows with `is_cancelled = 0`, and ERPNext marks a cancelled voucher's rows cancelled. It now prints the voucher's own rows and leaves out ERPNext's reversing rows ("On cancellation of …"). Found by the parallel review session (its R-55). |

**Plan corrections**
- **"Set an Accounting Period on Final":** not done. The GL row check enforces the closed year for every GL row and for the memorandum lines, with the register's own message. An ERPNext Accounting Period would be a second copy of the same state that every `reopen` would have to keep in step.
- **"Guard only GL-relevant fields":** ERPNext decides for each doctype which edits after submit change the ledger, and every such change goes through a Repost Accounting Ledger. So the guard sits on that document rather than on a field list of our own.

**Tests:** 13 new tests in 3 modules.
- `rahparvaz.register.test_register_concurrency` (2): the counter and daily number under a second connection's commit, and the System Manager check.
- `rahparvaz.register.test_register_guards` (8, including the cancelled-voucher print)
- `rahparvaz.register.test_memorandum_vouchers` (3)

The concurrency case fails with error 1020 on the old code and passes on the new. Two existing checks were updated:
- `test_status.run_update_guard_check` now expects the new rule;
- the memorandum isolation rule (`memorandum/test_report.py`) now lists the register, which reads which vouchers posted memorandum rows, never their amounts.

**Verified (before deploying, on the worktree code)**
- **Existing checks:** 13 bench-execute checks cover the register, status, memorandum, cheque (3), year-end, Tafsili correction, payment entry, purchase invoice, native flows, stages and document kinds. 12 pass. `tafsili.test_stages.run_all` fails on the old code too: a local variable shadows the `_group` helper ("'TafsiliGroup' object is not callable"). That is a defect in the check, for step 7.
- **Considered and not changed:** the review's R-53 ("a voucher without a fiscal year posts unnumbered") can't happen. ERPNext's GL Entry validation sets the fiscal year with `get_fiscal_year(raise)` and refuses such a date before the register's hook runs. Its R-56 (the backfill treats a year with an account-closing document as closed, though the year-end tool posts one at its first step) is low: the backfill runs only on the explicit action.

**Deployed**
- **Migrate:** two runs; the second applied the index patch (the index `vre_company_year_status` exists). `bench build` and clear-cache succeeded.
- **Tests on the deployed code:** 44 tests in 8 modules pass: the 13 new ones, steps 4 and 5, and C-1. The 13 bench-execute checks give the same result as before deploying: 12 pass, and `test_stages` has its own defect.
- **Error Log:** no entries since the deploy.
- **Browser:** the Voucher Register report loads, with no console errors.
- **Another session:** "Rahparvaz app review and cleanup" works on its own branch (`claude/rahparvaz-review-cleanup-4d5b0f`). We agreed which files each of us edits, and it doesn't deploy. Its review (`docs/review/REVIEW.md` on that branch) found the same register defects independently (its R-50 to R-55). Merging its branch, and its fa.csv terminology change («لایه» → «سطح» in 68 rows), need your OK.

**Existing memorandum-only entries numbered (approved 2026-11-01).** The patch `v1_1.number_memorandum_only_vouchers` ran the register's backfill once, after a site backup (`20261101_184816`). It numbered 280 vouchers: the 277 live memorandum-only Journal Entries and 3 cancelled ones (Veresk), which keep their numbers marked cancelled (باطل), as every cancelled voucher does. Each took the next numbers of its fiscal year in date order, with that year's status:

| Company | Fiscal year | Status | Numbers |
|---|---|---|---|
| Fund | 1403-04 | Permanent | 144 entries: 3838–3981 |
| Fund | 1404-05 | Temporary | 129 entries: 3252–3380 |
| Veresk | 1398-99 | Permanent | 70 (cancelled), 71 |
| Veresk | 1399-1400 | Permanent | 279 (cancelled), 280 |
| Veresk | 1401-02 | Permanent | 85 (cancelled), 86 |
| Test company | — | Temporary | 19 |

A dry run, rolled back, gave the same result before the patch ran. Afterwards no voucher is unnumbered, and the Voucher Register Check reports nothing for any company: no gaps, no orphan numbers, no counter drift. The fund's Temporary year 1404-05 can be put back in date order with the renumbering tool, if you want that.

**L-16 (new, fixed for later runs).** The backfill stamped `creation`, `modified` and `numbered_on` with the database's clock (SQL `now(6)`). The database runs on UTC, 3.5 hours behind the site, so every backfilled entry, the 280 above included, shows a time 3.5 hours early. The backfill now uses the site's time. The stamps already written are left as they are, because changing them would edit existing data.

**Not changed: needs your decision**
- **Back-dated postings into a Permanent period:** `docs/voucher_register_design.md` §4 decided they need the changer role. That rule was never built and isn't in the plan, so today any user can still post into a Permanent period, and the voucher is numbered at the end of the year.
- **The rest of M-10** (Reverse Journal Entry for memorandum lines, layers 5–8 in the Memorandum Ledger, foreign currency, the print) has no plan step yet.

**Step 7 — Tafsili fixes: done (H-8, H-9, M-11, M-12, M-13, M-16 in part), with the review's and the verification session's findings in the same code.**

| Finding | Fix |
|---|---|
| **H-8** (review R-30, R-31) | Sales and Purchase Invoices and Payment Entries had no after-submit hook. When a row moved to another cost center (or an invoice item to another account), ERPNext's repost kept the old leaf or left a mandatory layer empty, with no error; this site allows reposts of all four types. One `stages.complete_after_submit` now serves the four doctypes. It recomputes only rows whose account or context changed, so a save that moves nothing (payment reconciliation, a title) never fails on history. |
| **H-9** (review R-32) | <ul><li>**What it changed:** a correction now records each voucher row it changed (`voucher_state`), and its reversal restores exactly those rows, auto bits included. It used to reset every row of the account that carried the new account, including rows that carried it before a merge.</li><li>**After a repost:** each line keeps the ledger row's `voucher_detail_no`, so the reversal finds the live row a repost made. It is refused when no live row carries the new account any more (changed again, or the voucher was cancelled).</li><li>**Cache:** the touched vouchers' document cache is cleared.</li><li>**Schema:** two new fields (Tafsili Correction, Tafsili Correction Line). No correction existed on the site.</li></ul> |
| **M-11** (R-34) | The refusal log is written by a background job, not committed inside Frappe's rollback callback, which cut its other callbacks short. |
| **M-12** (R-35) | Saving Tafsili Settings enqueues the layer-column DDL on the long queue, deduplicated, and tells the user. |
| **M-13** (R-36) | The master lifecycle hooks run for every doctype a group connects or a leaf references (`connection.master_doctypes`, cached), not only the registry's twelve. The desk gets the same list at boot instead of its own copy. |
| **M-16 (a)** | The opening-balance import refuses a foreign-currency account when the sheet is checked, instead of crashing a 300-row voucher afterwards. |
| **R-39** | ERPNext never clears its repost flag, so after one repost every later GL row in the job counted as a repost and was never refused. A row now counts as reposted only when it is marked `from_repost`, during a Repost Item Valuation, or for a voucher a Repost Accounting Ledger in progress lists. |
| **Access** (verification T-1 to T-7, review R-40) | <ul><li>**Leaf and group endpoints:** they need read on Tafsili Leaf or Group; a Sales User got leaf codes and titles.</li><li>**Bulk runs:** they need read on the company, Tafsili Leaf create and the correction role; previews need read only.</li><li>**Imports and reconciliation:** imports check the right to create what they make before reading the sheet, and the opening cheques' reconciliation needs read on Cheque.</li><li>**Other endpoints:** the health check needs read on Tafsili Leaf, the renumbering preview needs read on the register, and the reasoned cancel checks cancel permission first.</li><li>**Auditor:** it now reads the six Tafsili doctypes, as the Tafsili design intends.</li></ul> |
| **Dead code** (review D-2, D-4 to D-9) | Removed as listed in the review's STRUCTURE.md 4.2; the owner approved the list. The executed patch `migrate_tafsili_to_layers` became a documented no-op. |
| **test_stages** | A local variable named `_group` shadowed the helper of the same name; that check had failed since before the audit. |

**Not changed (needs a decision)**
- **M-16 (b) / R-37(b): cancelling an allocated voucher.** Reproduced here. On cancel, ERPNext builds a Journal or Payment Entry's reversal from the document's own rows, before the Cost Center Allocation splits them. So one reversal row (−100, on the pool cost center) cancels two original rows (+60 and +40, on the two parts). The parts' Tafsili accounts keep 60 and 40, and the reversal row carries none. ERPNext's own cost-center balances are wrong in the same way. The fix is to reverse such vouchers from their stored GL rows, which changes ERPNext's cancel path for Journal Entries and Payment Entries, so it needs your decision.
- **R-38 (refuse an ambiguous reversal)** would block every such cancellation until M-16(b) is fixed, so it waits with it.
- **R-33 (the year-end mirror flag)** moves to step 8 (year end); fixed there.
- **L-17 (new), an earlier open year:** moves to step 8; fixed there. The year-end closing's first step closes only this year's income and expense, while the second reverses every balance-sheet balance. If an earlier year was never closed, its profit stays behind, and the closing stops at the second step with a message that only names the closing account. The preview doesn't warn. No figures go wrong, because the failed step is rolled back, but the preview should say which year to close first. The test company showed this once its 1403 test year was left open.
- **M-16 (c), Period Closing Voucher:** reasoned only; on the roadmap.
- **T-8, ~35 strings without a Persian row:** step 15 (i18n).

**Tests:** 8 new tests in 3 modules.
- `rahparvaz.tafsili.test_after_submit` (3)
- `rahparvaz.tafsili.test_correction_reverse` (3)
- `rahparvaz.tafsili.test_master_lifecycle` (2)

Existing checks updated for the new rules:
- `test_stages`: the typed-cell refusal now comes from Frappe, the refusal log waits for the worker, and its repost rows are marked `from_repost`;
- `test_layers`: a reposted row is marked `from_repost`, and the sticky flag alone no longer silences a refusal;
- `test_connection`: the hooks are registered under `"*"`.

**Deployed and verified (2026-11-06)**
- **Migrate and build:** migrate succeeded on the second run; the first hit a lock timeout from another session's test run. The two new correction fields and the Auditor's read rights are in place, and the built `tafsili_masters.js` carries the boot list.
- **Tests on the deployed code:** the integration test modules this step touches pass, including the 8 new tests, and so do the 5 JavaScript tests. All 28 bench-execute checks pass.
- **Five checks failed at first, none from a product defect:**
  - `test_stages` still set the old repost flag, which R-39 stopped honouring, so its rows were correctly refused.
  - The other four assumed a nearly empty site. The company they use now holds the statement test books, and other companies hold cheques and customer groups. Each now looks for its own rows, and the year-end world starts from an empty ledger, rolled back.
- **The fund's template statement looked wrong but isn't:** with closing documents excluded, its last column still shows no profit. The fund closes income and expense with Account Closing Entry documents, which that option correctly leaves in. Its year also crosses Nowruz, so a date-range report has a column before the closing.
- **Error Log:** no entries since the final deploy, through all the checks and the browser pass. The 23 entries since 2026-11-03 are validation messages from reports opened with empty filters, and four «صفحه … یافت نشد» page errors (`accounts`, `rah-parvaz`), all from before the final deploy. The last seven carry the time the bench restarted on 2026-11-06.
- **Browser:** the Tafsili Leaf list, a Customer form, a new Tafsili Correction and Tafsili Settings load with no console errors. `frappe.boot.rahparvaz_tafsili_masters` lists the 12 registry doctypes.

**Step 8 — Cheques and year-end: done (M-15, H-7 per Q4, R-33, R-58 to R-60, R-64, L-17).**

**Q4 answered (2026-11-17): "Real vouchers, made safe".** The closing (اختتامیه) and opening (افتتاحیه) stay real posted vouchers, as your books have always had them. None of your companies has stock, registered assets or a Period Closing Voucher today.

| Finding | Fix |
|---|---|
| **H-7** (review R-21, R-64) | <ul><li>**Receivable and payable ledger:** the closing and the opening reverse each other per party, so their Payment Ledger Entries are delinked, also after a reversal. Accounts Receivable/Payable, aging and payment reconciliation keep showing the invoices themselves, instead of two unallocated entries per party and year. The general ledger keeps every row.</li><li>**Refused up front, with the reason, before every step:** a Period Closing Voucher (ERPNext refuses opening entries after one), a balance on a stock account (only stock transactions may post there), or assets registered as ERPNext Asset documents. Fixed assets kept by plain journal entries, as in your books, close like any other account.</li><li>**Drafts:** draft vouchers dated in the year stop the close (design §3). Only the preview used to count them, and only Journal Entries.</li></ul> |
| **L-17** | An earlier year whose income and expense were never closed is named before any step. The close used to fail at the second step with only the closing account in the message. |
| **R-64 / R-20** (foreign currency) | <ul><li>The exchange rate is always passed and kept. ERPNext replaced a rate of exactly 1 with the market's.</li><li>The balancing row uses the base amounts ERPNext will post.</li><li>A foreign-currency balance that is zero in one currency and not in the other is sent to ERPNext's Exchange Rate Revaluation first, as the year-end design's H3 step intends.</li></ul> |
| **R-64** (dimensions) | Custom accounting dimensions are kept apart like cost center and project. Each finance book is closed and opened in entries of its own. Both used to be merged into one balance. |
| **R-33** | The year-end engine set a request-wide flag, so every GL row in the request skipped the Tafsili stages, the balancing row included. Stage B also dropped a leaf the account no longer accepts, which then stayed unclosed. The entry now marks the rows that repeat a ledger tuple by idx: they keep their values verbatim (checking only the company), and the balancing row is completed and checked like any other. |
| **M-15** | <ul><li>**Lock:** a cheque step re-reads the status under a lock and is refused when another request moved the cheque meanwhile. Two clicks used to post two vouchers.</li><li>**Currency:** cheques post at a rate of 1, so a step refuses an account in another currency.</li><li>**Linked vouchers:** a cheque's Payment Entry or step Journal Entry, and a year-end closing's Journal Entry, can no longer be cancelled on their own forms, which left the owner's status stale. Undoing the step, cancelling the cheque or reversing the closing still cancel them.</li></ul> |
| **R-58** | Giving a cheque back to the drawer, or an issued cheque coming back, now reopens the invoices the cheque settled: the party's rows reference them. It used to put the amount on account while the invoices stayed paid. |
| **R-60** | <ul><li>Undoing a step that moved the cheque to another bank account puts the account back (new Cheque History field `previous_bank_account`).</li><li>An invoice can't be allocated more than it owes.</li><li>One overdue rule serves the statement and the list. An issued cheque that came back was reported overdue, and the list and the statement disagreed.</li></ul> |

**L-18 (new, fixed in this step).** A ledger row without a cost center could not be closed. ERPNext gives every Journal Entry row the company's default cost center, so the closing landed in another group and the tie-out failed. The engine now groups such a row with the default cost center, and groups an empty value stored as NULL and as '' as one balance. Imports and direct writes can leave such rows.

**Not changed**
- **Bounced cheques (R-58):** a bounce moves the cheque to the returned-cheques account and doesn't touch the customer, as the cheque design's entry table says, so the invoice stays settled until the cheque is given back.
- **Postings into a closed year:** drafts are now refused at the close. A voucher dated in the old year and posted after the close still lands there, with the same open decision as back-dated postings into a Permanent register period (step 6).
- **Bank account on the deposit row (R-60):** left as it is. It names the collecting bank, which the cheque's Tafsili uses.

**Tests:** 14 new tests in 2 modules.
- `rahparvaz.cheque.test_cheque_safety` (8)
- `rahparvaz.year_end.test_year_end_safety` (6)

The year-end check world also deletes the drafts other checks left in the test company, inside its rollback.

**Owner requests handled with step 8 (2026-11-17)**
- **Theme session fixes, merged as they were:** proportional digits under the desk themes (`ea09547`); the Rial after the amount, with a patch that sets IRR's `symbol_on_right` (`75480ad`, run with `bench run-patch`); report summaries with the Rial after the amount (`78323ef`); the Persian translation of the desk against your glossary (`f3f0e19`); and reports that follow the company's fiscal year, plus labels Frappe left untranslated (`63c0edd`). My 15 new messages use the glossary's terms.
- **Frappe, ERPNext and HRMS were updated to 16.56.0, 16.55.0 and 16.53.2 on 2026-11-17 and migrated, but `bench start` wasn't restarted.** The worker kept the old Frappe and failed every background job from 06:01 UTC. I restarted the bench with your OK at 11:28 UTC.

**Deploying on this bench.** The dev server's reloader doesn't see file changes made from Windows, and in developer mode Frappe keeps the hooks in the web process's memory. So a Python or hooks change goes live only after a bench restart, and the web server then takes about 15–20 minutes to answer while its reloader walks every file under `apps/`.

**Deployed and verified (2026-11-19)**
- **Deploy:** the running checkout is at `b59d9d5`. `bench build --app rahparvaz` and migrate succeeded (migrate took about 27 minutes), the cache was cleared, and the bench was restarted at 14:46 UTC. The new Cheque History field is in place. The deploy waited for the fund data session's Falagh voucher run (656 vouchers), which had the DB to itself.
- **Tests on the deployed code:** all 17 integration test modules pass (93 tests, the 14 new ones included), and so do the 5 JavaScript tests. 27 of the 28 bench-execute checks passed on the first run.
- **The one failure was the ERPNext upgrade, not step 8.** `tafsili.test_contract` watches the ERPNext code that Tafsili relies on. ERPNext 16.55 moved the cost-center allocation split into a new function, `split_gl_entry_by_cost_center_allocation`, which now also rounds cumulatively. The behaviour Tafsili relies on still holds: the parts are deep copies made before the merge, and the round-off row takes the first part. The allocation checks pass, and the contract now reads the new function (`b59d9d5`).
- **Existing closings:** no company had Payment Ledger Entries on a closing or opening entry before this step, so no data needed correcting.
- **Error Log:** one entry since the deploy: the bank-balance chart asking for a bank account for the fund, a validation message raised while someone browsed the desk. Nothing from this step.
- **Browser:** the Cheque list, a Cheque form and the year-end closing YEC-00001 load. Every new asset key is served.

**Found during the browser check (environment, not this step): realtime updates don't connect.** The browser console shows "Error connecting to socket.io: Unauthorized: TypeError: fetch failed". The realtime server authenticates each browser by calling the site's own address, `http://rahparvaz.localhost:8000`. Node inside the container can't resolve `*.localhost`, although curl can, so live list refreshes, progress bars and notifications don't arrive. Two ways to fix it, both a configuration change for you to approve:
- add `127.0.0.1 rahparvaz.localhost` to the container's `/etc/hosts`, through the devcontainer configuration so a rebuilt container keeps it;
- or set `webserver_host` in `common_site_config.json`.

**Fixed 2026-11-19 with the hosts entry (owner's choice).** Nothing in the app or the bench changed.
- `frappe_docker/.devcontainer/docker-compose.yml` (local, git-ignored) gives the `frappe` service `extra_hosts` entries for both sites, `rahparvaz.localhost` and `sandogh.localhost`, pointing to 127.0.0.1. `docker compose config` accepts it. A rebuilt container gets the entries.
- The running container was created before that change, so the same two lines were added to its `/etc/hosts` by hand. Docker writes `/etc/hosts` afresh each time a container starts. Until the container is rebuilt, add the lines again after a restart, together with starting the bench and cron.
- **Verified:** Node in the container resolves both names. The desk's realtime socket connects over websocket with no console errors, and a test event published from the server (`frappe.publish_realtime` to Administrator) reached the open page.
- A rebuild recreates the container's own files: the frappe user's crontab (the six-hourly `bench backup` line) is lost then and has to be added again.

**Step 9 — schema as code: done (M-1, H-13, L-5).** You approved the deploy, and answered the open half of Q5: a new site has the voucher register on from the start.

| Finding | Fix |
|---|---|
| **M-1** | <ul><li>**One package:** `rahparvaz/setup/` creates every custom field (`custom_fields.py`) and every property setter (`property_setters.py`) the app adds to other apps' doctypes. Each is the app's own (`module = "Rah Parvaz"`), so it can be exported and goes away when the app is uninstalled.</li><li>**One hook:** the eight `after_migrate` creators are now one, and `after_install` runs the same steps. A fresh site gets what a migrated one has. It used to miss the Account title setters, which only a patch had made, and the voucher register stayed off.</li><li>**Independent parts:** the cheque and import fields no longer hang off the Tafsili schema step. The importers create their own fields through the same code.</li><li>**Existing rows:** the patch `v1_1.own_custom_fields_and_property_setters` marks the app's 107 custom fields and 26 property setters as the app's. Nothing else in those rows changes. ERPNext's and HRMS's 49 custom fields keep no module.</li></ul> |
| **H-13** | <ul><li>**Every money field:** each Currency field of the ledgers and of the vouchers that post to them gets `length = 30`, through a property setter. That covers GL, Payment Ledger, Account Closing Balance, Period Closing Voucher, Journal Entry, Payment Entry, Sales and Purchase Invoice, with their rows, taxes, advances, references and payment schedule.</li><li>**Frappe widens the columns itself:** its own schema sync widens each column to `decimal(30,9)`, which holds 21 digits with the nine decimals kept. It happens once, and a later migrate finds nothing to do.</li><li>**No raw DDL in migrate:** the raw `ALTER TABLE` that ran on every migrate, read MariaDB's `information_schema` and threw on surprises is gone.</li><li>**Other cases:** a length someone set higher is kept. The app's own money fields (Cheque, Cheque Invoice, Comparative Restatement Line, Dilutive Potential Share) set the same length in their JSON.</li><li>**On this site:** 169 new setters widened 22 ERPNext tables and 4 of the app's own. GL Entry, the journals and the memorandum tables were already wide.</li></ul> |
| **L-5** | A migrate no longer rewrites the prepared-report flags of ERPNext's five adapted statements. Instead, while one of them runs, the Report extension keeps Frappe from switching it to a background report after a run over 15 seconds. An administrator can still make it a prepared report. The app's own reports keep the automation off in their JSON. |
| **Q5 (fresh installs)** | `after_install` switches the voucher register on, so a new site numbers its vouchers from the first one. |

**Also in this step**
- `accounting_import/rial_precision.py` moved to `setup/rial_display.py`. It is still run by hand once per new setup, because it changes the site's own currency and number-format settings.
- `yarn.lock` is committed, so a server's build installs the same `jalaali-js` as this bench.

**Learned while testing:** Frappe reads decimal columns as Python floats. Whole Rial amounts are exact up to 2^53, about 9×10^15 (9,000 trillion Rial); the database stores more digits than Frappe can read back exactly. The test stores and reads back a 15-digit amount.

**Not changed**
- **Stock, assets, orders and HR documents** keep ERPNext's default width. A Sales Order, Purchase Receipt or Asset over 10^12 Rial would still be refused. The rule in `accounting_schema.DOCTYPES` takes more doctypes when those modules come into use (Q8).
- **Four orphan length setters** of the deleted Memorandum Voucher keep no module. Step 10 deletes them.
- **ERPNext's five statements** keep the flags the old hook wrote (prepared report off, automation off). Nothing rewrites them now.

**Tests:** `rahparvaz.setup.test_setup` (13 tests) covers:
- every field and setter exists as defined and is the app's;
- the parts don't collide;
- a higher layer limit adds the memorandum columns;
- the patch marks only the app's rows and can run twice;
- every money column is wide, and a 15-digit amount round-trips exactly;
- a higher length is kept and a lower one raised;
- install and migrate run the same steps, and a new site has the register on.

`localization.test_report_extension` adds 2 tests: an adapted statement never starts Frappe's switch timer, and other reports keep it. The two bench-execute report checks now test the same rule.

**Deployed and verified (2026-11-19/20)**
- **Deploy:** backup `20261119_212517`. The running checkout is at `de5e07c`. Migrate succeeded in about 30 minutes, and the patch ran. The fund data session paused its imports for the window. The container was restarted overnight and the bench started at 07:47 UTC on the deployed code.
- **After the restart:** the hosts lines and cron were gone again, as expected. I added them back.
- **On the site:**
  - 107 custom fields and 195 property setters are the app's (5 properties and 190 money widths).
  - Every money column of the listed doctypes and the app's own is `decimal(30,9)`.
  - The register is on.
- **Tests on the deployed code:** all 18 integration test modules pass, 93 tests in all. The first run failed one new test: it narrowed a setter on purpose, and the class-level rollback came only after the next test saw it. The test now undoes its own writes (`de5e07c`). The database was checked unchanged. All 28 bench-execute checks pass, and so do the two report checks this step changed (`test_ledgers.run_registered_smoke_test`, `test_standard_reports.check_financial_statements_live`).
- **Error Log since the deploy:** six entries, none from this step. They come from someone opening Falagh's Statement of Financial Position for dates in 1405, where Falagh has no fiscal year, and once with the fiscal-year filter empty.
- **Browser:**
  - The Journal Entry form carries the memorandum table, the import fields, the closing types and the optional accounts table.
  - The Sales Invoice form loads with its wide money fields and the receivable Tafsili columns.
  - The realtime socket connects, and the console shows no errors.

**L-19 (found after step 9, reported by the fund data session; fixed in the data on 2026-11-24).** HRMS's Company `on_update` hook (`hrms.overrides.company.set_expense_claim_type_accounts`) gives every Expense Claim Type an account for the company. When a type has none, it creates an «Expense Claims» ledger with no account number. It goes under «Indirect Expenses», or under the first expense group when the chart has no such group.
- **Where it happened:** Falagh, the Rah Parvaz agency and Pishtaz got one each, together with 5 Expense Claim Account rows, when their companies were saved.
- **Why it matters:** an Iranian chart built from a company's own structure then has one ledger that isn't in the source. The ledger holds no postings until someone files an expense claim.
- **Why deleting it isn't enough:** the hook only checks for missing Expense Claim Account rows. It makes the ledger again as soon as a claim type lacks a row, including after the ledger and its rows are deleted.
- **Options, for later:**
  - leave it, since it has no balance;
  - point each claim type's account row at an existing ledger of the company's own chart before the company is first saved, so HRMS creates nothing;
  - uninstall HRMS if the HR modules won't be used (the payroll analysis is still only a design).
- **Fixed on 2026-11-24 (your approval, the second option, done by the fund data session; backup `20261124_135148`):**
  - In four companies, the five Expense Claim Types (Calls, Food, Medical, Others, Travel) now point at an existing general-expense Moein of the company's own chart:

    | Company | Moein |
    |---|---|
    | Falagh | 8010071 «هزینه های اداری و پشتیبانی» |
    | Rah Parvaz agency | 83168 «هزینه های متفرقه» |
    | Pishtaz | 7503 «هزینه های عمومی واداری» |
    | Pars | 621319 «سایر هزینه های اداری و تشکیلاتی» |

  - Their four «Expense Claims» ledgers were deleted; none had postings. HRMS's hook finds the rows on later saves and creates nothing.
  - **Left alone:**
    - «Expense Claims - آتک» in the test company «شرکت آزمایشی تفصیلی کامل»;
    - the Fund and Veresk, which never had one.
  - **For a new company:** set these five rows before its first save, or HRMS adds the ledger again.

**Deploy of 2026-12-08: the Golab theme, table fixes, Persian wording, and two fiscal years**

You approved both parts in the theme session ("Yes to both, put it live").

- **Code:** the theme session's `84a5843`, `7718e27`, `4d7bfa6` and `624730e`, plus `aa0ace8`.
  - `aa0ace8` is mine. The patch `v1_1.restore_sidebar_labels` now returns early on a site without the Sidebar doctype, so it can't stop the migrate of a server on another Frappe version.
  - The patch puts the app's own labels back on sidebar items that were saved with Persian text, so later wording reaches them.
- **Fiscal years (part of Q15):**
  - `2025-2026` is deleted with Frappe's normal delete. It had no company, and nothing linked to it.
  - `2026-2027` is renamed «1405-1406 صندوق». Its dates and its one company, the Fund, are unchanged.
  - ERPNext's daily job `auto_create_fiscal_year`, which made both, is stopped. Each new fiscal year now has to be created by hand, the next one before 21 March 2027.
  - Still open in Q15: the four misaligned years (H-18).
- **Verified on the deployed code:**
  - Migrate took 11 minutes. The patch changed 50 labels, all in the Accounts sidebar, and nothing else about the 33 sidebars and 647 items.
  - The job is still stopped after the migrate, and there are 16 fiscal years.
  - The theme options are in place. The theme files are served exactly as committed.
  - The 25 tests of the four affected modules pass, and so do the 5 JavaScript tests. The Error Log has no new entries since the start.
  - **In the browser:** checked by the theme session, not by me, because my browser pane didn't load any page that day. It found the release fine, and has follow-up fixes ready (`cde4db5`, not deployed).

**Deploy of 2026-12-13: the theme session's follow-up fixes (`c651976`, cherry-picked from `cde4db5`).** You approved in the theme session ("Yes. Go Live."), then chose to restart before the payroll session had answered.
- **What changed:**
  - **Charts:** a chart that names no colours gets the theme's palette again. Frappe now passes its own list, and two series could share a colour.
  - **Statement years:** the financial statements take the selected company's year, as the Trial Balance already did.
  - **Report links:** a link's filters stay as given, and a report never asks for one year with another year's dates.
  - **Translation:** "{0} for {1}" is translated.
- **Deploy:** no migrate, a bench restart at 06:44 UTC, and a clear-cache.
- **In the browser (checked by the theme session after the deploy):**
  - **Accounts dashboard:** the charts use the theme's palette, so income and expense differ.
  - **Statement of Financial Position:** switching the company from the Fund to Veresk sends one request, with Veresk's year.
  - **Trial Balance from a link:** it runs once, with exactly the link's year and dates.
  - **Translation:** "{0} for {1}" shows in Persian.
- **Tested:** the 6 JavaScript tests pass, including the new `test_report_fiscal_year.cjs`. Frappe 16.56 has the methods the change wraps: `QueryReport.set_route_filters` and `frappe.utils.get_chart_palette`.
- **The start script worked on a real restart:** the container started at 06:01 UTC that morning. The hosts lines, the backup cron line and cron came back by themselves, and the first backup ran at 06:11 UTC.
- **Clean install:** the data session's new site `veresk-import-test.localhost` installed erpnext, hrms and rahparvaz `f0fd050` without errors, twice (it dropped and reinstalled the site). It is the second clean install after `payroll-test.localhost`.
  - **Then:** the setup wizard and all of Veresk's import files worked there, and the voucher register numbered the 52 imported vouchers in posting order in 1405-1406.
  - **Two limits of ERPNext's own importers, not of the app, that matter when setting up the live server:**
    - **Chart of accounts:** ERPNext's Chart of Accounts Importer can't replace the chart after the setup wizard on a site with HRMS. HRMS's Expense Claim Types (see L-19) and the wizard's Item Tax Template «Iran Tax» link to accounts the importer would delete, and it refuses (LinkExistsError).
    - **Updating accounts:** "Update Existing Records" on Account sets `parent_account` from the file, so a file without that column empties it.

**Second deploy of 2026-12-13: one-period charts and Zarrin's chart colour (`9ba5f3a`, theme session).** You approved in the theme session: asked "Shall I ask the audit session to put this live?", you answered "Ask.". The commit was cut from `main`, so it went in as a fast-forward, with the same commit id. Before it, `9adc08d` (the payroll session's HR and payroll design, docs only) had reached `main` the same way.
- **What changed:**
  - **One-period charts:** a line through a single point draws nothing, so ERPNext's Balance Sheet for one fiscal year with accumulated values showed an empty chart. A line chart with one label is now drawn as bars, and a chart updated in place switches between bars and lines.
  - **Zarrin Light:** the second chart colour, a near-black, is now the theme's deep olive `#5b6e3a`.
- **Deploy:** no migrate, a bench restart at 09:00 UTC, a clear-cache, and the web answered at 09:09 UTC.
- **Verified:** the 10 JavaScript tests pass, including the new `test_chart_single_period.cjs`. The served `desk_themes.js` and `zarrin_theme.css` are byte for byte the committed files, and the Error Log has no new entries.
- **In the browser (checked by the theme session after the deploy):** Veresk's Balance Sheet for 1405-1406, yearly with accumulated values, loads the new files and draws 3 bars for its one period. In Zarrin Light they are `#8a6a12`, `#5b6e3a` and `#c9a227`.
- **Seen in review (low):** for an `axis-mixed` chart updated in place, the new code compares the requested type with the type frappe-charts stores, `line`, so it redraws fully once and then treats the chart as `axis-mixed`. That starts its y-axis at zero. Frappe 16 doesn't reach this: reports draw a new chart each time, and dashboards and report views update only line, bar and round charts in place. **Fixed the same day**, see the next entry.

**Third deploy of 2026-12-13: mixed charts keep their type (`f05ecc4`, theme session).** You approved in the theme session: asked "Do you want me to fix that gap now, or leave it?", you answered "Fix it and put it live.". A fast-forward from `main`.
- **What changed:** the one-period check compares with the type frappe-charts draws, `line` for a mixed chart, so an ordinary in-place update no longer redraws it or changes its type.
- **Deploy:** no migrate, a bench restart at 09:13 UTC, a clear-cache, and the web answered at 09:23 UTC.
- **Verified:** the 11 JavaScript tests pass, including a new case for a mixed chart updated in place. The served `desk_themes.js` (`?v=20261213-2`) is byte for byte the committed file.
- **In the browser (checked by the theme session after the deploy):** the new file loads and the single-year Balance Sheet still draws 3 bars. A test mixed chart keeps the type `line` and its `line-chart` drawing through an ordinary update, switches to bars for one period and back, and shows no errors.
- **Error Log:** two new entries, both from the Accounts dashboard's bank balance chart, not from this change. Its message asks to choose a bank account in the chart's filters or to set a default bank account for the Fund, which has none. Each load of the dashboard for the Fund logs it: 8 entries since 2026-12-08. **L-22 (new, low):** the message is right and shows on the chart, but a user-facing message should not fill the Error Log. Setting the Fund's default bank account stops it. That is company configuration, and your call. **Your decision (2026-12-13):** leave it for now.

**Fourth deploy of 2026-12-13: each financial statement gets its own filters (`7e240dc`, theme session).** You approved in the theme session: asked "Shall I ask the audit session to put this fix live?", you answered "Yes, put it live.". A fast-forward from `main`.
- **The bug (ERPNext's own):** ERPNext's statements share one settings object, `erpnext.financial_statements`. Profit and Loss and Balance Sheet copy it shallowly and add their filters to the shared filter list, and Cash Flow changes the shared object itself. Only a statement's `onload` renews the list. The Accounting workspace's Profit and Loss chart loads that report's script without opening the report, so the next statement opened showed seven filters twice.
- **The fix:** `public/js/statement_filters.js`, loaded right after `ledger_navigation.js` (the only other script that changes the shared settings). It watches `frappe.query_reports`, and when a statement registers, it gives that statement its own filter list. Cash Flow gets a full copy, and the shared settings are put back as they were at start-up.
- **Deploy:** no migrate, a bench restart at 11:06 UTC, a clear-cache, and the web answered at 11:14 UTC.
- **Verified:** the 17 JavaScript tests pass, including the new `test_statement_filters.cjs`. The served `statement_filters.js` is byte for byte the committed file. The Error Log has no new entries.
- **In the browser (checked by the theme session after the deploy):** the workspace first, then Balance Sheet (18 filters), Cash Flow (15), Balance Sheet again (18) and Profit and Loss (18). No filter shows twice, the Balance Sheet keeps "accumulated values" ticked and Profit and Loss unticked, and the console shows no errors.
- **The Fund's empty Profit and Loss for «1405-1406 صندوق»** (noticed by the theme session) reflects the books, not a fault. That year starts on 2026-06-22, and the Fund's last posting is on 2026-06-21, the last day of its year 1404-1405.

**Fifth deploy of 2026-12-13: the ERPNext and Frappe HR logos take the theme's colour (`5af1199`, theme session).** You approved in the theme session: asked "Shall I ask the audit session to put this live?", you answered "Yes.". A fast-forward from `main`.
- **What changed:** under a Rahparvaz theme, the two logo pictures are painted in the theme's primary colour with the logo's own corners, and the letter mark is cut out with a CSS mask, so it shows the surface behind it. Frappe's own themes keep the original logos. CSS only (`desk_themes.css`).
- **Deploy:** no migrate, a bench restart at 11:43 UTC, a clear-cache, and the web answered at 11:53 UTC.
- **Verified:** the 17 JavaScript tests pass. The served `desk_themes.css` (`?v=20261213-1`) is byte for byte the committed file. The Error Log has no new entries.
- **In the browser (checked by the theme session after the deploy):** in Zarrin Light the panel logo is gold (`#8a6a12`) with the mark cut out, both on Accounting (the ERPNext logo) and on HR Setup (the Frappe HR logo).

**Deploy of 2026-12-13 evening: Rahkaran phase 1a (`71229e1`, Hamkaran research session), and a fix (`df27861`).** You approved in the research session: "Yes, deploy it". Your earlier answer there sets the rule for locked periods: "Allow with role + reason". A fast-forward from `main`.
- **What it adds:**
  - **Account nature control:** Debit or Credit, with Warn or Block, set per Kol. It is off until a nature is set. There is a Contrary Nature Balances report and a nature-adjustment step at year end.
  - **Locked periods:** posting on or before a year's permanent-through date, or into a year whose closing voucher exists, needs the changer role and a reason. Imports are no longer exempt.
  - **Year-end completion:** memorandum balances are carried, and the year can be made Final.
  - **Legal books:** a legal journal and a legal general ledger, with print formats.
- **Before the deploy, read-only, on the live data:**
  - **Closed-year rule:** it locks only years that already have a closing voucher: Veresk's years up to 1404-1405, the Fund's 1403-1404 صندوق, and the test company's 1402-1403. Every company's current year stays open.
  - **Permanent-through date:** it is empty until vouchers are next made Permanent.
- **Deploy:**
  - **Backup:** `20261213_232146`, also copied to `development/kept-backups/20261213-before-phase-1a/`.
  - **Build, migrate and restart:** build done; migrate of rahparvaz.localhost 19:54–20:10 UTC, without errors; restart with the web up at 20:20 UTC. The new doctypes, fields, report and print formats are present.
  - **Other sites:** payroll-test.localhost and hk-test.localhost belong to their sessions, which migrate them.
- **The standing rollback checks after the deploy: 3 failures.**
  - **A regression, fixed the same night in `df27861`:** every account rename failed. Account's `after_rename` hook passes five arguments, and the new cache hook took two. `tafsili.test_layers` passes again. A second restart, for the background workers, was under way when you shut down.
  - **For the research session:** the memorandum guard in `memorandum/test_report.py` flags the year-end tool reading the memorandum ledger. It is a structure rule, not a runtime fault.
  - **Not from this deploy:** `accounting.test_document_kinds` needs a fiscal year for the test company covering 2025-03-21, which it no longer has.
- **After the next start (2026-12-14):**
  - **Restart:** the restart that loaded the rename fix into the background workers had finished before the shutdown, at 20:45 UTC.
  - **Checks:** on 2026-12-14, after you started the container and the bench, the web answered at 09:21 UTC. The standing rollback checks passed except the two known failures (the memorandum guard and `test_document_kinds`).
  - **Error Log:** no new entries since the deploy.

**Deploy of 2026-12-15: your own apps on the desk's apps screen (`31d9bb5` in rahparvaz, `0268cf7` in iranian_erpnext_hr, theme session).** You asked in the theme session: "Add both apps. Do not move any reports. Use حسابداری and منابع انسانی as the names of the apps.", then "Ask the audit session to put both apps live on the main site but they will decide when to do it." Then you answered "Keep منابع انسانی on the payroll test site for now", so iranian_erpnext_hr is still not installed on the main site. Both were fast-forwards: rahparvaz from `main` (`08029f0`, the payroll design doc, had reached `main` just before), and iranian_erpnext_hr's `version-16` from `7f3140a`.
- **What changed:**
  - **rahparvaz:** an apps-screen entry «حسابداری» (sequence 3, after ERPNext and Frappe HR), shown to Accounts User, Accounts Manager, Auditor and System Manager. It opens the app's own Workspace and Sidebar «Iranian Accounting», which link the app's statements, Tafsili, voucher register, cheques, memorandum accounts, year end and data checks. A Dock record, a logo, and the themed-logo CSS (`desk_themes.css?v=20261213-2`).
  - **No reports moved:** the reports stay in ERPNext's Accounts sidebar as before.
  - **iranian_erpnext_hr:** the same for «منابع انسانی» (sequence 4).
- **Deploy:**
  - **Backup:** a backup was taken first, `20261215_094658` (25 MiB, intact), and copied to `development/kept-backups/20261215-before-own-apps/`.
  - **Build and migrate:** both apps were built. `rahparvaz.localhost` was migrated 06:21–06:41 UTC, exit 0.
  - **Restart:** the bench was restarted at 06:42 UTC and the cache cleared. The web answered at 06:53 UTC.
  - **Test sites:** the payroll session migrates `payroll-test.localhost` (both apps), and the research session migrates `hk-test.localhost`. That site's database login had broken when the container got a new address. The research session restored it on 2026-12-15 with your approval, by giving the site's own database user a `'%'` host entry.
- **Verified:**
  - **Apps list and assets:** the boot's apps list reads ERPNext, Frappe HR, حسابداری, چارچوب. The new logo and CSS are served.
  - **Error Log:** no new entries.
  - **In the browser:** the apps screen shows the four icons. «حسابداری» opens `/desk/iranian-accounting` with its Persian sections. The Accounts sidebar still lists the Iranian reports. The console shows no errors.

**Second deploy of 2026-12-15: the year-end checks hook, nature warnings for dry runs, and two fixes (`5eaeb0d`, Hamkaran research session).** You approved in the research session: "Yes, build the hook and flag", then "Yes, deploy". The payroll points it serves are the ones you approved there with "Yes, both sides". A fast-forward from `main`: three docs commits on the Rahkaran plan, then three code commits.
- **What changed:**
  - **Year-end checks hook (`7627fcd`, HK-P2):** another app (payroll) can register a check that stops every year-end step, for example while that year's payroll is unposted. Its messages show under that app's name. An undo is never stopped. A check that crashes stops the closing, and the crash goes to the Error Log.
  - **Nature warnings in a dry run (`7627fcd`, HK-P3):** a caller that gives the voucher an empty `rahparvaz_nature_warnings` list gets the account-nature warnings in that list instead of popups. A Block still refuses the voucher.
  - **Memorandum guard (`fa1eb93`):** the year end reads memorandum balances through the memorandum package. `memorandum.test_memorandum` passes again.
  - **Account form (`5eaeb0d`):** the collapsed «ماهیت حساب» section had taken in ERPNext's account type, tax rate, freeze, balance-must-be and include-in-gross fields. Phase 1a had placed it after the classification fields. It now follows `include_in_gross`, ERPNext's last field of that section, which every site has.
- **Deploy:**
  - **Backup:** `20261215_110503` (25 MiB, intact), copied to `development/kept-backups/20261215-before-hk-hook/`.
  - **Migrate and restart:** no build was needed (no JS or CSS). `rahparvaz.localhost` was migrated 07:35–07:52 UTC, exit 0. The bench was restarted at 07:52 UTC and the cache cleared. The web answered at 08:02 UTC.
  - **Test sites:** the payroll session migrated `payroll-test.localhost` (its backup `20261215_105500`), and the field there also follows `include_in_gross`. The research session had already migrated `hk-test.localhost` with this code.
- **Verified:**
  - **The research session's tests, on `hk-test`:** 199 site tests pass and ruff is clean. 28 of its 41 check suites pass; the 13 others fail on that test site's missing data, not on the code.
  - **Standing checks on the main site:** they pass except `test_document_kinds` (the known fiscal-year gap). The memorandum guard passes now.
  - **In the browser:** on a Moein account (11101, Veresk), account type and balance-must-be are in the first section, and the nature fields are inside the collapsed «ماهیت حساب». A first page load right after the restart had one truncated download; the reload was clean.
  - **Error Log:** six entries came in at 07:48–07:50 UTC, during the migrate, from someone using the site. One is the Person Card report opened without a person: Frappe logs every exception a report raises, including its "choose a person" message. The other five are Frappe's own clash when the Voucher Register Entry list settings were saved twice at once. Neither comes from this deploy.
  - **L-23 (new, low):** Person Card logs its "choose a person" message to the Error Log each time it runs without a person. The new «حسابداری» home links straight to it, so this will happen more often. It's the same kind of noise as L-22. A fix would make the report return an empty result with the hint instead of raising.
  - **One more entry, from my own check:** at 07:04 UTC my browser check of the first deploy opened `/desk/accounts`, which is not a page in Frappe 16. It logged «صفحه accounts یافت نشد», like the «hr» entry of 2026-12-13. The first deploy's Error Log check had run just before that visit.

**L-23 fixed (`3d643f6`, 2026-12-15).** You answered "Yes, fix it" to "Fix the Person Card report so it stops logging errors?".
- **What changed:** without a person, the report now returns no rows and the hint «شخص را انتخاب کنید: یک حساب تفصیلی یا یک طرف حساب.» as its message, so nothing is raised and nothing is logged. The card function itself still refuses, for any other caller.
- **Test:** `person_card.test_card` checks that the report returns the hint, no rows and no new Error Log entry.
- **Deploy:** ruff passed, and the check passed against the new code before the deploy. A fast-forward, then a bench restart at 08:08 UTC with no migrate; the web answered at 08:18 UTC.
- **In the browser:** Person Card opened from «حسابداری» without a person shows the hint over an empty table. The Error Log stayed at 25 entries.

**Site data change of 2026-12-15, made by the theme session: the Iranian report rows removed from ERPNext's Accounts sidebar.** You asked in the theme session: "Remove our custom report shortcuts from ERPNext's app." Your earlier "Do not move any reports" was about the apps-screen change, before the «حسابداری» home existed.
- **What changed (main site only):** around 07:56 UTC, six rows were deleted directly from the `Sidebar` «Accounts»: Iranian Accounting Ledger, Memorandum Ledger, Iranian Trial Balance, Iranian P&L, Iranian SCI and Iranian SoFP. The rest were renumbered 1–44, and the cache was cleared.
- **Why there is no patch:** the rows had been added by hand on this site and no code of the app adds them, so a migrate won't put them back. The sidebar now has the 44 items of ERPNext's shipped file, like `payroll-test.localhost`, which never had them. All six reports stay on the «حسابداری» home.
- **Copy of the rows:** in `development/kept-backups/20261215-accounts-sidebar/` (copied from the container's `/tmp`, which a restart clears). Backup `20261215_110503` (07:35 UTC) also predates the change.

**Third deploy of 2026-12-15: the Iranian statements' «صورت‌های مالی» menu opens the Iranian statements (`3193f5d`, theme session).** You asked in the theme session: "This button at the top left of some reports redirects user to the default reports of ERPNext. Change it in our Iranian reports to redirect to Iranian reports. Don't change it in default ERPNext report", then "Put the menu change live too." A fast-forward from `main` (`bcc5f7c`, `3193f5d`).
- **What changed:** a new `statement_switcher.js`. In the Iranian Statement of Financial Position, ERPNext's menu is dropped while its onload runs, and Frappe's own functions are restored afterwards. In all three Iranian statements, the menu lists the three Iranian statements and carries company, year, finance book, cost centre and project. ERPNext's Balance Sheet, P&L and Cash Flow keep their own menu. JS plus the two includes in `hooks.py`.
- **Deploy:** no migrate. The 23 JavaScript tests pass. A build at 08:21 UTC, a bench restart at 08:23 UTC and a clear-cache; the web answered at 08:32 UTC. The served `statement_switcher.js` and `performance_statements.js` are byte for byte the committed files.
- **In the browser:** on the Fund's Iranian SoFP, «صورت‌های مالی» lists صورت وضعیت مالی, صورت سود و زیان and صورت سود و زیان جامع. Choosing the P&L opens it with the same company and year «1405-1406 صندوق». ERPNext's Balance Sheet still lists ترازنامه, سود و زیان and صورت جریان وجوه نقد. The Error Log stayed at 25 entries. The console errors all date from the restart window.
- **Not from this change (theme session's note):** moving between the Iranian statements logs "Filter missing" in the browser console, as it did before. The cause isn't traced yet.

**Fourth deploy of 2026-12-15: the Iranian performance statements wait for their default year (`5940a88`, theme session).** You said here: "Put the year fix live too.", and in the theme session: "Put the fix live too." A fast-forward from `main`.
- **What changed:** the Iranian P&L and SCI, opened without a year, fetched the company's default year without waiting. Frappe ran the report right after its onload with the required year still empty ("Filter missing" in the console), then again once the year arrived. Now onload returns the promise, so the load waits, and during the load the year field is set directly, so the report runs once. JS plus the version in `hooks.py`.
- **Deploy:** no migrate. The JavaScript tests pass (23, including the new `test_performance_statements.cjs`). A build at 09:13 UTC, a bench restart at 09:15 UTC and a clear-cache; the web answered at 09:25 UTC. The served `performance_statements.js` is byte for byte the committed file.
- **In the browser (the Fund, opened from «حسابداری» without a year):**
  - **P&L:** it opened with «1404-1405 صندوق», ran once and showed its rows.
  - **SCI:** it also ran once with that year, and shows the standard's note that its presentation doesn't apply.
  - **Console and Error Log:** no "Filter missing" in the console. The Error Log stayed at 25 entries.

**Fifth deploy of 2026-12-15: the three Iranian statements open on one year and run once (`b86f9cb`, theme session).** You said in the theme session: "Put the year fixes live too." A fast-forward from `main`.
- **What changed:**
  - **The SoFP's dates:** the Iranian SoFP ran twice when opened without dates, because ERPNext's onload filled the period dates after the load. They are now filled from the selected years before ERPNext's onload.
  - **One year for all three:** the SoFP took today's year while the P&L and SCI took the latest ended year. A new `rahparvaz_statement_year` flag gives the SoFP the same year (`default_fiscal_year`), set as the filters' default before setup. A company change brings that company's year and dates, and a link's year still wins.
  - **The P&L and SCI with a company from a link:** a company set by a link during the load no longer asks for the default year, which used to replace the link's year and run the report twice.
  - **Files:** JS (`report_fiscal_year.js`, `performance_statements.js`, the SoFP script), the two versions in `hooks.py`, and three tests.
  - **ERPNext's own reports:** they keep their behaviour.
- **Deploy:** no migrate. All nine JavaScript test files pass, together and one by one. A build at 10:47 UTC, a bench restart at 10:48 UTC and a clear-cache; the web answered at 10:56 UTC. The two served scripts are byte for byte the committed files.
- **In the browser (the Fund, opened from «حسابداری» without a year):**
  - **All three Iranian statements:** the SoFP, P&L and SCI each opened on «1404-1405 صندوق» with one `query_report.run`. The SoFP had that year's dates, 2025-06-22 to 2026-06-21.
  - **ERPNext's Balance Sheet:** it still opens on «1405-1406 صندوق».
  - **Console and Error Log:** no console errors, and the Error Log stayed at 25 entries.

**Sixth deploy of 2026-12-15: table rows keep their colours while scrolling, and a new Golab background (`58ca745`, `b965162`, theme session).** You asked in the theme session to fix the row colours that disappear and come back on each scroll, then to make Golab's flowers denser and even, then: "Put both live too." A fast-forward from `main`.
- **What changed:**
  - **Row colours (`58ca745`):** while scrolling, DataTable redraws its rows in an animation frame. `table_rows.js` restyled them from an observer behind a timer, so each redraw was first painted plain. The rows are now styled in the same frame, from the body renderer's `restoreState` (the list's afterRender). The observer styles at once and watches only added and removed rows, so restyling can't loop.
  - **Golab (`b965162`):** the page pattern is generated by `scripts/themes/build_themes.py`, an even "ditsy" rose print with a fixed seed. Its colours are unchanged, and the other themes are untouched.
- **Deploy:** no migrate. All 24 JavaScript tests pass, and rerunning `build_themes.py` reproduces all four theme CSS files byte for byte. A build at 12:29 UTC, a bench restart at 12:31 UTC and a clear-cache; the web answered afterwards.
- **Browser check (2026-12-25, after a 10-day shutdown):**
  - **Rows:** the Fund's General Ledger for three months has 2,637 rows. I scrolled it fast, down and back up, and sampled every frame (235 frames): every rendered row kept its stripe, alternating correctly.
  - **Golab:** the page background is the new 320 px rose tile (about 226 shapes), taken from the served `golab_theme.css`. The owner uses dark mode, so I saw only the night print.
- **Restart after the shutdown (2026-12-25):** the payroll session started the containers with a plain `docker start`, so `on-start.sh` didn't run. I reran it: both hosts lines are back, and cron runs with the backup line. I started the bench at 14:58 UTC, and the web answered at 15:08. The container publishes no ports: Windows reaches 8000 only after VS Code attaches and forwards it.

**Deploy of 2026-12-25: research phase 1b, the equity and cash-flow statements and the Iranian chart templates (`dc2e72c`, research session).** In the research session you were asked "Shall I ask the audit session to deploy phase 1b?", and answered "Yes, deploy it". The branch `claude/awesome-kowalevski-3c00ac` was rebased onto `1746ac5`, so this is a fast-forward of 15 commits and 46 files.
- **What changed:**
  - **HK-A24, statement of changes in equity:** a new report.
  - **HK-A10, statement of cash flows:** a new report. Each account gets a cash-flow item and a look-through tick, inherited from its Kol with its own override, as the nature settings work. Journal Entry Account and Payment Entry rows get a cash-flow item.
  - **Statement menu:** both new reports are in «صورت‌های مالی», and both keep a link's year.
  - **Child companies:** a child company's account may change its nature, cash-flow and role settings alone.
  - **HK-A11, Iranian chart templates:** four templates (trading, services, manufacturing, contracting). They appear first for Iran in ERPNext's setup wizard and Company form, through overrides of `get_charts_for_country` and `get_coa`; ERPNext's own charts follow them.
  - **Companies made our way:** a company made from one of our templates, or copied from an existing company in Iran, gets our chart with every account field, its default accounts from account roles, and the VAT seed (HK-X1, 10% from 1405).
  - **Other new parts:** the Chart Readiness report, «نقش حساب» (`rahparvaz_account_role`) on ledger accounts, and the wizard's first year named by Jalali years.
  - **Year End Closing:** it fills its three accounts from account roles when they are empty.
- **Effect on existing data:** none at deploy time.
  - The new Account fields start empty. The cash-flow statement therefore puts everything in «جریان‌های نقدی طبقه‌بندی‌نشده» until accounts get their item.
  - The Company hooks act only on new companies. No existing account has a role, so the closing fills nothing.
- **Deploy:** I reviewed the hooks, the custom fields and the Company, Fiscal Year and Account hooks. Backup `20261225_185928`, kept in `development/kept-backups/20261225-before-phase-1b/`.
  - Build from 15:30 UTC, exit 0.
  - Migrate of `rahparvaz.localhost` from 15:32 to 15:48 UTC, exit 0. It spent about 13 minutes in Frappe's orphan sweep.
  - Restart at 15:48 UTC; the web answered at 15:56.
  - `sandogh.localhost` doesn't have the app. `payroll-test.localhost` is the payroll session's to migrate, and `hk-test.localhost` the research session's.
- **Checks:**
  - The seven new Custom Fields and the three reports exist.
  - Equity statement: one run, 11 rows. Opening 10,488,591 + 5,174,370 − 3,885,854 + 2,900 = 11,780,007 at 1405/03/31.
  - Cash-flow statement: one run. 1404-1405's 193,691 is all unclassified, and cash moves from 958,970 to 1,152,661, which reconciles.
  - Chart Readiness: one run, 56 rows for the Fund.
  - Account form (10105, the Fund): «نقش حساب» sits after the account type, and a collapsed Cash Flow section follows Account Nature. The form stays unchanged.
  - `get_charts_for_country("Iran")`: the four templates, then Standard and Standard with Numbers.
  - Error Log at 14 before and after; the console is clean.
- **Found:** the two new statements open on 1405-1406, the current year, which has no entries yet. The P&L, SoFP and SCI open on 1404-1405, the last year with books, since `b86f9cb`. Passed to the research session.

**Second deploy of 2026-12-25: the equity and cash-flow statements open on the latest ended year (`75836f6`, research session).** This fixes the finding above. A general script, `report_fiscal_year.js`, fills today's year into every report with a year filter. It skips reports marked `rahparvaz_statement`, and the two new statements lacked that mark. Both now carry it, like the other Iranian statements. You answered "Deploy the fix" here.
- **Deploy:** a fast-forward from `503489b`, report scripts only. All 26 JavaScript tests pass. A clear-cache at 16:06 UTC; no build, migrate or restart.
- **Check:** opened from the desk with no year in the address, both statements take 1404-1405 صندوق, and each runs once on that year: equity 11 rows, cash flow 12. Error Log at 14; no console errors.

**Site change of 2026-12-25: the Iranian HR app (`iranian_erpnext_hr`, «منابع انسانی») installed on the main site.** You wrote in the theme session: "Install the HR app on rahparvaz site." That replaced the earlier "Keep منابع انسانی on the payroll test site for now."
- **Before the install:** the app's only checkout, `apps/iranian_erpnext_hr`, held the payroll session's uncommitted slice 7b. Every site on the bench runs that checkout, so I held the install.
  - You approved the 7b commit in the payroll session ("Yes, commit both"), so the checkout is clean on `version-16` at `36debd9`.
  - The payroll session now develops in a worktree outside `apps/` (`development/hr-worktree`, branch `hr-dev`). It tests on `payroll-test.localhost` through `PYTHONPATH`. The shared checkout moves only by fast-forward, with your approval, as `rahparvaz` does.
- **Install:** backup `20261225_193901`, kept in `development/kept-backups/20261225-before-hr-install/`.
  - `install-app` from 16:09 to 16:10 UTC, exit 0; `bench build --app iranian_erpnext_hr`, exit 0.
  - Restart at 16:13 UTC; the web answered at 16:22.
  - The app's `after_install` added 3 roles, 64 Custom DocPerms, 37 Custom Fields and 8 Custom Roles. The Custom Roles close Frappe HR's pay reports to all but the Administrator.
  - A self-service user can't write their own Employee record, as on `payroll-test`.
  - The main site has one Employee and no salary slips, so no existing HR data was touched.
- **Checks:**
  - The apps screen shows ERPNext, Frappe HR, حسابداری, منابع انسانی and چارچوب.
  - «منابع انسانی» goes through `/iranian-hr` to `/desk/iranian-hr`, with its sections کارگزینی, کارکرد و مرخصی, حقوق و دستمزد, بیمه و مالیات and the payroll settings. The top bar adds «حقوق و مرخصی من».
  - Error Log at 14; no console errors.
- **What it adds to accounting:** its year-end check joins the closing through `rahparvaz_year_end_checks`. It refuses to cancel the Journal Entries that payroll posts. Its daily jobs sync contract terms and send reminders; the main site has no outgoing mail account.

**HR deploy of 2026-12-25: self-service page fixes (`iranian_erpnext_hr` `c193d6d`, theme and payroll sessions).** This was the first HR change on the main site after the install. In the payroll session you answered "Commit and deploy" for the theme session's two fixes to the self-service page: the loans table's header is now Persian («نوع کسور»), and the intro line gets an inset.
- **Deploy:** two lines of `self_service/page/self_service/self_service.js`. The payroll session committed them on `hr-dev` and fast-forwarded the shared checkout from `36debd9` to `c193d6d`, which is clean. I reviewed the diff and cleared the main site's cache at 16:29 UTC; no build, migrate or restart was needed.
- **Check:** the page script the main site serves has both changes. Error Log at 14.

**HR deploy of 2026-12-25: payroll's single readings become settings (`iranian_erpnext_hr` `c9257ee`, design 15.9, payroll session).** In the payroll session you were asked "Send c9257ee to the audit session to deploy on the main site?", and answered "Yes, deploy it". This was the first HR deploy sent to me before the shared checkout moved.
- **What changed:**
  - Payroll Policy gets eleven questions on how the engine treats single readings: Esfand in a part month, the daily divisor, shortfall, status changes, no insured days, suspension, part-month tax brackets and days, overpayment, a second employer's reduction, and debts at termination. The engine, settlement, recalculation and insurance list read the answers.
  - A new single DocType «Iranian HR Settings» (System Manager only) with one tick, off by default: whether self-service users edit their own Employee record. `protect_self_service` follows it; off keeps today's protection.
  - A patch fills existing policies with the answers that match how they were calculated. The main site has no Payroll Policy, so it changed nothing.
- **Deploy:** I reviewed the patch, the setting and the permission change. Backup `20261225_223243`, kept in `development/kept-backups/20261225-before-hr-c9257ee/`. The shared checkout was fast-forwarded from `c193d6d` to `c9257ee`, clean.
  - Migrate from 19:03 to 19:19 UTC, exit 0; the patch ran.
  - Restart at 19:19 UTC; the web answered at 19:27. No build was needed.
- **Checks:**
  - The eleven fields are on Payroll Policy, with Persian labels.
  - «تنظیمات منابع انسانی» opens with the tick off. It shows «ذخیره نشد» because the single has never been saved; I didn't save it.
  - The self-service user type and its Custom DocPerm still give no write on Employee. No console errors.
- **Found (L-24, HR app):** seven Error Log entries at 19:00 UTC, before this deploy, from the deployed `c193d6d`. They came from opening a new Personnel Order for Veresk on the main site: each search of its Salary Component field calls `personnel_order.order_items`, which raises «… سیاست حقوق و دستمزد ثبت‌شده ندارد» because Veresk has no submitted policy. Frappe logs every exception a link search raises, as with L-23. No document was saved. Passed to the payroll session. The Error Log now holds 21 entries.

**HR deploy of 2026-12-26: L-24 fixed (`iranian_erpnext_hr` `8fb9efd`, payroll session).** In the payroll session you answered "Commit and deploy" to "Commit the fix and send it to the audit session to deploy on the main site?".
- **What changed:** the pay-item search of a Personnel Order returns an empty list when the company has no submitted Payroll Policy, instead of raising an error that Frappe logs. The draft form shows the reason in an orange note, to users who can create orders, and not on End or Suspension. Everything else that needs a policy still stops with the same message. One new test checks that the search logs nothing.
- **Deploy:** a fast-forward of the shared checkout from `c9257ee` to `8fb9efd`, clean. No migrate, no build and no data change, so no backup was taken. Restart at 10:04 UTC, then a clear-cache; the web answered at 10:12.
- **Check on the main site:** a new, unsaved Personnel Order for Veresk's one employee shows the note once. Three searches of its Salary Component field returned 200, and the Error Log stayed at 21. The order was discarded: 0 Personnel Orders.
- **Earlier the same day:** the containers had restarted at about 09:35 UTC without ERPNext running. I started it when you answered "Start it"; the web answered at 09:56. Live updates failed at first, because a Jupyter kernel on Windows held ports 9000 to 9004 and VS Code had forwarded 9000 to another local port. They work since the forwarded port was set back to 9000.

**HR deploy of 2026-12-26: loans (`iranian_erpnext_hr` `c021773`, slice 7c, design 15.10, payroll session).** In the payroll session you answered "Yes, deploy it" to "Send 7c to the audit session to deploy on the main site?".
- **What changed:**
  - Payroll Deduction Type gets four loan rules, all off by default: the most a person may owe, deduction only after the loan is paid, instalment rounding, and which instalment takes the remainder.
  - Payroll Deduction Plan gets a status, a number of instalments, the day the loan was paid, and reasons for a rejection or for exceeding the limit. A «رد» button rejects a request.
  - The status follows salary slips and settlements, and a new daily job, `inputs.plans.refresh_ended`, marks plans that ended.
  - A termination no longer recovers a loan that was never paid out.
  - Two older bugs are fixed: the empty loan balance on the self-service page, and an Until Month edited after submit.
- **Deploy:** backup `20261226_151119`, kept in `development/kept-backups/20261226-before-hr-c021773/`. The shared checkout was fast-forwarded from `8fb9efd` to `c021773`, clean.
  - Migrate from 11:42 to 11:57 UTC, exit 0. The patch ran and had nothing to change: the main site has no plans, types, policies or slips.
  - Restart at 11:57 UTC; the web answered at 12:05. No build was needed.
- **Checks:**
  - The eight plan fields and the four type fields exist, and the daily job is registered.
  - The plan list opens with its status column and filter, and the seven statuses are in Persian.
  - An unsaved deduction type shows «وام‌ها» only for the kind Loan.
  - «حقوق و مرخصی من» opens. Error Log at 21, no console errors, live updates connected. Nothing was saved.
- **Found in review (L-25, HR app):** `reject()` saves the plan, so it runs the loan-limit and disabled-type checks first. A request that has since gone over the limit can't be rejected until someone enters a reason for exceeding it. The payroll session confirmed it on `payroll-test` and has a fix waiting for your approval.

**HR deploy of 2026-12-26: L-25 fixed (`iranian_erpnext_hr` `7adcfbd`, payroll session).** In the payroll session you answered "Commit and deploy" to "Commit the reject fix and deploy it on the main site?".
- **What changed:** `reject()` reloads the saved request, checks the submit permission, and saves only the status and the reason, without the plan's own checks. A loan request can be rejected when it has gone over the limit or its type was disabled. Edits typed in the form but not saved are not kept. One new test covers these cases.
- **Deploy:** a fast-forward of the shared checkout from `c021773` to `7adcfbd`, clean. Python only: no migrate, no build and no data change, so no backup was taken. Restart at 12:35 UTC, then a clear-cache; the web answered at 12:42.
- **Check on the main site:** the Payroll Deduction Plan list opens, live updates are connected, and the Error Log is at 21. There are no loans there, so the button itself was not tried. The payroll session ran the loan tests on `payroll-test` (18 passed), but not the full suite, and did not try the button in the browser after this change.

**Deploy of 2026-12-26: equity categories and lock dates (`1692f2e`, research session).** In the research session you answered "Yes, deploy them" to "Shall I ask the audit session to deploy the two fixes?".
- **What changed:**
  - `e264b15`: the equity statement treats ERPNext's category Share Capital as «سرمایه». Reserves and Surplus keeps one column with a Persian title, and a note names its accounts.
  - `66d1ea4`: every permanent year has a stored lock date. Before, a year made permanent before the date existed was locked only by its closing voucher, so cancelling the closing opened it. The register's backfill now stores the date as well.
- **Deploy:** backup `20261226_164123`, kept in `development/kept-backups/20261226-before-lock-dates/`. A fast-forward of `refactor/live` and `main` from `d8e847e` to `1692f2e`.
  - The patch `v1_1.store_permanent_through_dates` ran alone with `run-patch` at 13:12 UTC, exit 0, after a dry run gave exactly the eight expected years. There is no schema change, so no migrate; no build.
  - Restart at 13:13 UTC; the web answered at 13:22.
- **Data:** eight counters have a date and a trail line: Veresk 1398-1399 to 1404-1405, and the Fund's «1403-1404 صندوق» (2025-06-21). The other nine are empty, as before. The table checksums of register entries, GL entries, journal entries and closing vouchers were the same before and after the patch.
- **Checks:** the equity statement of Veresk (1404-1405), the Fund (both years) and Falagh (1404-1405) has the same figures as before, to the rial. Only Veresk's column titles, column order and note changed. The page opens, live updates are connected, and the Error Log is at 21. The lock itself was not tried on the main site; the tests cover it.

**Deploy of 2026-12-28: cheque completion (`rahparvaz` `1f4da28`, HK-T2a, research session) and HR slice 7d (`iranian_erpnext_hr` `cd9bfed`, design 15.11, payroll session), together.** You answered "Yes, both together" to "Put HR slice 7d and the cheque completion live together?" in this session.
- **Cheques:** new steps for legal action, write-off, taking a cheque back from the bank, and an endorsed cheque that bounced. New details: an agreement date, short or long term, normal or guarantee, and the account that holds the cheque. A cheque's vouchers must be in date order. Long-term cheques stay current until a company sets a long-term account in Cheque Settings. The chart templates have accounts for the new roles, for new companies only.
- **HR 7d:** headcount check of job requisitions, usual onboarding and exit tasks, Employment Guarantee, training hours, Appraisal Scale, and service in group companies. All controls are off until a company turns them on. One fix applies at once: after a rehire, severance, Eid months, yearly settlements and the reason of the end follow the employment being settled, not the first contract.
- **Review:** no blocking findings. One point went to the payroll session: the row notes of an item batch and a raise run show the appraisal score to payroll users.
- **Deploy:** backup `20261228_131643`, kept in `development/kept-backups/20261228-before-7d-and-cheques/`. Both checkouts were fast-forwarded, clean: `b28936d` to `1f4da28`, and `7adcfbd` to `cd9bfed`. One migrate, 09:47 to 10:06 UTC, exit 0. Restart at 10:06; the web answered at 10:15. No build was needed.
- **Data:** the patch `fill_cheque_details` filled term, nature and account on the two cheques, both of the test company «شرکت آزمایشی تفصیلی کامل». The patch `hiring_and_exit` found no policies, and set the permissions of Employee Separation and Appraisal Cycle. There are four new doctypes, six Custom Fields and nine Custom DocPerm rows. The table checksums of GL entries, journal entries, payment entries and register entries are the same as before.
- **Checks:** the two cheques, their list and the Cheque Statement open with the new details and steps. The sidebar has «استخدام و توسعه کارکنان». Employment Guarantee, Appraisal Scale, Job Requisition, Payroll Company Settings, Training Event and the employee's form show the new fields in Persian, unsaved. «حقوق و مرخصی من» opens. No cheque step was posted on the main site.
- **Error Log:** 14, and nothing new. It was 21 before: it keeps 14 days, and seven older entries expired.

**Deploy of 2026-12-29: voucher entry aids (`rahparvaz` `af7f223`, HK-A18, research session).** You answered "Yes, deploy it" in that session; I read the answer there.
- **What is new on the Journal Entry form:** a button that fills the balancing amount, a panel with the row's account balance, a «شرح» column with ready texts kept on the account, «کپی سند», and a menu that adds rows from another voucher or from Excel. The aids fill the form only; saving checks the voucher as before.
- **Faults it fixes:** an imported voucher could not be amended or duplicated (its unique import mark was copied), a duplicated row of an unbalanced voucher got a debit and a credit, and an Excel import lost Persian digits.
- **Review:** no blocking findings. There is no patch and no existing data changes; the balance queries bind every value from the browser.
- **Deploy:** backup `20261229_104105` with files, kept in `development/kept-backups/20261229-before-voucher-aids/`. Fast-forward `5a7f9af` to `af7f223`; `docs/hr_payroll_design.md`, uncommitted in the checkout, was left alone. Migrate 07:13 to 07:32 UTC, exit 0. Restart at 07:33; the web answered at 07:42. No build was needed.
- **Data:** one new child table (Account Standard Description), two Custom Fields on Account, `no_copy` on the import fields, three Property Setters for the row description. The table checksums of GL entries, journal entries and their rows, payment entries, register entries, memorandum entries and accounts are the same as before.
- **Checks, nothing saved:** the button balanced a two-row voucher; the panel's balance of account 60208 equals the ledger's sum; a submitted imported voucher offers «کپی سند», and the copy has all 14 rows with their texts and no import mark; an account shows «شرح‌های استاندارد». Console clean, live updates connected, Error Log at 14 with nothing new.
- **To do by hand:** the Administrator login has its own saved column layout for the voucher table, so «شرح» does not show there until it is added with the table's gear. On a narrow screen the balance panel runs past the edge of the form (sent to the research session).

**Deploy of 2026-12-29: Tafsili fixes T-8 and T-10 to T-22 (`rahparvaz` `160c236`).** You asked for the fixes with "Fix all 11" and answered "Yes, put them live" to "Put the Tafsili fixes live once the short recheck passes?" in this session.
- **What was wrong and is fixed:**
  - Correction form: the preview did nothing on a saved, unchanged form (T-16); an account's Merge, Move and Replace buttons sometimes lost the account (T-19); the hint showed twice (T-20).
  - Masters made from an account: cost centers were never made (T-10), a bank account showed a TypeError (T-11), forms opened without the name (T-15), a person without the right got no message (T-21), an asset's reason was empty (T-22).
  - A submitted row moved to a cost center with an allocation was refused (T-12). A row moved to an account that does not take its Tafsili account kept it (T-13), a typed one too.
  - Search in small groups missed short words once the site had 20,000 accounts (T-14). Messages, the tie-out and the health check showed random names (T-17). Three texts had no Persian (T-8). T-18 was already fixed by the cheque completion.
- **Tests:** the Tafsili verification session found the defects, retested all of them on its own site, and ran a short recheck of the final version: 16 of 16 suites and the screens. Here: 49 of 49 checks and 38 form tests. One unit test fails with and without this change (`test_first_invoice_payment_and_cheque`, a fiscal year left in a cache); the research session has the fix on its branch.
- **Deploy:** backup `20261229_120514`, kept in `development/kept-backups/20261229-before-tafsili-fixes/`. Fast-forward `72ff6e6` to `160c236`. No migrate and no build: no schema or patch file changed. Restart at 08:48 UTC; the web answered at 08:57.
- **Checks, nothing saved:** the table checksums of GL entries, journal entries and their rows, payment entries, register entries, memorandum entries, accounts and Tafsili accounts are the same as before. Replace on an agency bank account opens the correction with the account filled in. Every company has a root cost center for new ones. The agency's health check gives 105 findings, none with a random name. Live updates connected, Error Log at 14 with nothing new.
- **Open:** gap G-F1, corrections while ERPNext's immutable ledger is on, needs its own plan.

**Deploy of 2026-12-29: voucher review (HK-A5) and three small commits (`rahparvaz` `01564bc`).** You approved it in the research session ("Yes, deploy it", checked there) and here ("Yes, all four").
- **What it adds:** the status Reviewed (بررسی‌شده) between Temporary and Permanent, and the screen Voucher Review (بررسی اسناد) in the menu above the voucher register. A reviewed voucher is not cancelled, reposted or corrected until a reviewer takes the review back with a reason; new ledger rows from ERPNext end the review. The reviewer shows on the voucher, in the register report and on the printed document.
- **What each company decides** (Voucher Register Settings, both off): the review is required before vouchers become permanent, year-end closing included; nobody reviews what they issued. The reviewer is the Accounts Manager unless another role is chosen.
- **Also in it:** reversing a Tafsili correction now asks the register about each voucher and is noted in its trail (before, it changed permanent and final vouchers unchecked). The balance panel stays inside a narrow voucher form. The chart tests no longer fail on a cached fiscal year.
- **Tests (research session, on `hk-test` with the Tafsili fixes):** 345 site tests and 42 form tests pass. Its older suites give 28 of 41, the same as before the change.
- **Deploy:** backup with files `20261229_125448`, kept in `development/kept-backups/20261229-before-voucher-review/`. Fast-forward `a5bca97` to `01564bc`. Migrate 09:26 to 09:46 UTC, exit 0: one child table, two columns, one page, the print format, the workspace and the sidebar; no patch. Restart at 09:47; the web answered at 09:55.
- **Checks, nothing saved or reviewed:** checksums of GL entries, journal entries and their rows, payment entries, memorandum entries, accounts and Tafsili accounts are the same, and so are the number, status and trail of all 13,983 register entries. The screen lists the open vouchers of every company (Fund 3,380, agency 4,701, Falagh 656, Pars 406, Veresk 34) and opens one with its rows and Tafsili. The voucher form, the printed document and the settings work in Persian. No new console errors, live updates connected, Error Log at 14 with nothing new.
- **Rollback:** back to `a5bca97` and a restart, only while no voucher is Reviewed: the old code does not know that status.

**Deploy of 2026-12-29: review screen and accounting document print (`rahparvaz` `2d95627`).** You approved it in the research session: "Yes, deploy both", and "Include it" for the description line (both checked there).
- **What changed:** the review screen shows earlier years when the current one has nothing waiting (it opened empty for the Fund, Falagh and Pars). The printed accounting document (سند حسابداری) has a table of its own for memorandum rows, with their totals; a voucher with only such rows printed an empty table before. A line at the top shows the voucher's description.
- **Tests (research session, on `hk-test`):** 351 site tests and 46 form tests pass; its older suites give 28 of 41, as before.
- **Deploy:** backup `20261229_140015`, kept in `development/kept-backups/20261229-before-review-print-fixes/`. Fast-forward `994af7d` to `2d95627`. No migrate: no DocType, field or patch changed, so only the print format was loaded, with `frappe.reload_doc`, the import a migrate runs. Its layout was compared with the file. Restart at 10:34 UTC; the web answered at 10:43.
- **Checks, nothing saved or reviewed:** the review screen opens for the Fund with 3,380 vouchers. Printed on screen: a voucher with both kinds of rows and one with memorandum rows only. One voucher of every type, live and cancelled, prints. Checksums, register entries and the Error Log are the same as before.
- **Rollback:** `994af7d`, load the same print format again, restart.

**Deploy of 2026-12-30: posting sources per account (HK-A6) (`rahparvaz` `d1e5dde`).** You approved it in the research session ("Yes, deploy it" to "Deploy the posting sources to the main site?", checked there).
- **What it adds:** a section on every account, Posting Sources (منابع مجاز ثبت), where a company says that only the ticked parts of the system may post to it: vouchers entered by hand, receipts and payments, sales, purchases, stock, fixed assets, payroll, others. Openings, closings, system entries and imports are always allowed. The changer role may post outside the sources with a reason, which goes to the register's trail. The report Account Posting Sources (منابع ثبت حساب‌ها) shows where each account's postings came from. Nothing is restricted until a company ticks it.
- **Tests (research session, on `hk-test`):** 387 site tests and 52 form tests pass; its older suites give 28 of 41, as before.
- **Deploy:** the computer had been restarted and ERPNext was not running. Backup with files `20261230_090611`, kept in `development/kept-backups/20261230-before-posting-sources/`. Fast-forward `bd84ac5` to `d1e5dde`. Migrate 05:37 to 05:45 UTC, exit 0: twelve custom fields on Account, one report, the workspace and the sidebar; no patch. ERPNext started at 05:45; the web answered at 05:54.
- **Checks, nothing saved:** checksums of GL entries, journal entries and their rows, payment entries, memorandum entries and Tafsili accounts, the register entries and the earlier columns of all 2,197 accounts are the same as before. No account is restricted. The report runs for every company (Fund: 188 accounts, 5 s for all years) with nothing outside the sources. The account form shows the section in Persian with nothing ticked, an existing voucher opens, the console has no errors, and the Error Log has nothing new.
- **Noted for the research session:** the report opens on the current fiscal year, so it looks empty for the Fund; `voucher_register.js` changed without a new version in `hooks.py`, so a browser may keep the old copy for up to 12 hours.

**Deploy of 2026-12-30: two small fixes to the posting sources (`rahparvaz` `4cf5613`, head `b19b0b8`).** You approved them in the research session ("Yes, deploy them", checked there). The report Account Posting Sources opens on the fiscal year of the company's last posting instead of an empty current year, and follows the company; dates the user gives stay. `voucher_register.js` has a new version in `hooks.py`, so browsers fetch it at once. Tests there: 37 for the module and 59 form tests pass. Backup `20261230_101036`, kept in `development/kept-backups/20261230-before-report-year-fix/`. No migrate. The restart waited until the payroll session's migrate of its test site had ended: 06:49 UTC, web up at 06:58. Checked, nothing saved: the report opens for the Fund on 1404-1405 with 168 accounts, for Falagh and Pars on 1404 with 117 and 126; an existing voucher opens; totals are the same. The Error Log is shorter (14 to 7) because of ERPNext's own 14-day cleanup; nothing in it is new.

**Deploy of 2026-12-30: HR slice 7e, review tools (`iranian_erpnext_hr` `c91f911`, design 15.12 in `8eac0fe`, payroll session).** You approved it in the payroll session ("Yes, deploy it", checked there). Orders can need two people (HR checks, payroll approves), slips can be marked Checked or Questioned in Payroll Variance, there is a new report Payroll Pivot, and the Eid days of one person can be changed with a reason.

- **Review:** no fault found. The two-step approval is off by default ("One Step") and then none of its code runs; the Workflow for Personnel Order is made only when a company first chooses two steps, and from then on it holds for the whole site. The Eid formula gives the same amount as before when the days are not changed; a parameter set without Eid days is refused before it is used. `rahparvaz_posting_journal_links` matches what `posting_sources.py` reads.
- **Tests (payroll session, on `payroll-test.localhost`):** 36 of 36 engine tests and 286 of 288 site tests. The two failures were wrong expectations in the tests; they were corrected and their files passed. The full run was not repeated after that, and I did not repeat it here.
- **Deploy:** backup `20261230_115919`, kept in `development/kept-backups/20261230-before-payroll-7e/`. `version-16` fast-forwarded `cd9bfed` to `c91f911`. Migrate 08:30 to 08:46 UTC, exit 0. Restart 08:47, web up at 08:55.
- **Checked, nothing saved:** the site has no payroll data and no Payroll Company Settings yet, so no company has two steps; no Workflow exists. Payroll Pivot opens with its filters, Payroll Variance has the Mark menu, the settlement list has Yearly Settlements and Change the Eid Days, and the menu has the new report. All totals are the same and the Error Log has nothing new. Reports with real figures could not be tried here.
- **Rollback:** `cd9bfed` and a restart. The new fields stay in the database and do no harm; if a company has chosen two steps, switch off the Workflow of Personnel Order first.

**Deploy of 2026-12-30: Uninstall All Custom Apps (`rahparvaz` `8b862a3`), done by its own session.** I did not review it in full or deploy it. As that session reported: you told it directly to put the tool live; backup with files in `development/kept-backups/20261230-before-uninstall-tool/`; migrate 09:05 to 09:21 UTC, exit 0; no uninstall was started; only the main site was migrated. I compared the books' totals before and after myself: the same. The tool is described in `docs/app_uninstall.md`. A run deletes for good and makes no backup, so never start one on this bench, not even as a test. The temporary password stays in use until you change it.

**Deploy of 2026-12-30: readable status labels (`rahparvaz` `70a3c2b`, theme session).** You approved it in the theme session ("Put the status label fix live too.", checked there). In the four desk themes, amber and blue labels have darker text in light mode and the grey label is stronger at night; Frappe's own look is untouched. Only `desk_themes.css` and its version in `hooks.py` changed. The 73 form tests pass. Backup `20261230_131014` (database), kept in `development/kept-backups/20261230-before-status-labels/`. No migrate and no build, since the file is served directly. Restart 09:41 UTC, web up at 09:49. Checked on the main site, nothing saved: text contrast of the amber, blue, grey, red and green labels in all eight theme modes is between 4.57:1 and 6.78:1, no console errors, totals and Error Log unchanged. Rollback: revert `70a3c2b` and restart.

**Deploy of 2027-01-01: bench reset button (`rahparvaz` `5211286`), done by its own session.** I did not review or deploy it. As that session reported: you told it "Deploy and push"; backup with files in `development/kept-backups/20270101-before-bench-reset/`; migrate 11:45 to 12:04 UTC, exit 0; site back at 12:16; pushed to GitHub; no reset was started. I compared the books' totals before and after myself: the same. Never start a reset on this bench, not even as a test.

**Step 10 — database cleanup: done and live on 2027-01-01, with your approval of this list ("Yes, run the cleanup").**

The patch is `rahparvaz/patches/v1_1/remove_leftovers.py` (`6cad7b3`). It removed:

| # | What | How much | Why it can go |
|---|---|---|---|
| 1 | Tables Detail Account, Detail Account Type, Tafsili 1, Tafsili Account, Tashilat | 5 tables, 8 rows | Trial DocTypes of September 2026, deleted since. The rows are test names such as «تفصیلی تستی 1». |
| 2 | Columns `تسهیلات_و_اعتبارات`, `تفصیلی_1`, `tafsili_account`, `veresk_key`, `veresk_det_key`, `veresk_det2_key` *(new, not in the plan)* | 152 columns in 54 tables | Left by trial accounting dimensions and the first Veresk import. No field uses them and no row holds a value. |
| 3 | Property Setters of Memorandum Voucher and Memorandum Voucher Line | 4 | The DocTypes are gone. |
| 4 | Translations Detail Account, Accounts Setup and Dr | 3 | The first names a deleted DocType. The app's `fa.csv` has the other two with the same Persian. |
| 5 | Section `tafsili_rules_section` on Account (L-20) | 1 field | Empty. The hidden Tafsili tables now follow `include_in_gross`, which every site has. |
| 6 | Module Def "Accounting" | 1 | Nothing belongs to it. The Python folder `rahparvaz/accounting/` stays. |
| 7 | Private Number Cards Sum of Debit, Sum of Opening_debit, Sum of Period_0 | 3 | On no workspace or dashboard. |
| 8 | Mode of Payment Account: Wire Transfer for «راه پرواز» (M-25, Q16) | 1 row | The company and the account don't exist, and the row stops ERPNext from creating a company. The other two rows of M-25 are already gone. |

- **Safety:** each step checks first. A table goes only if it has no DocType, and a column only if no field uses it and every row is empty. Records 4 to 7 stay in Deleted Document; 1, 2, 3 and 8 come back only from a backup.
- **Kept:** `source_amount_scale` (see §6), the change history of the old memorandum DocTypes, and columns that Frappe, ERPNext or CRM left themselves.
- **Not in this step:** the four fiscal years a day off (H-18, Q15), which touches books, and the test companies (Q3, step 12).
- **Tried on 2027-01-01** on a separate copy of the main site's backup of 2026-12-30, in its own database container (`cleanup-trial-db`, now stopped; it holds a copy of the books, so delete it), with a fingerprint of all 1,051 tables before and after. The patch alone took 24 seconds, and a second run changed nothing. A full migrate from a fresh copy also passed (24 minutes, next to other sessions' tests). Apart from what every migrate rewrites, only the tables of the list changed: no voucher, account or ledger row. The 12 new tests pass.
- **Deploy:** backup with files, kept in `development/kept-backups/20270101-before-database-cleanup/`. Migrate 12:28 to 12:45 UTC, exit 0; the patch took 38 seconds. Restart 12:48, web up at 12:55.
- **Checked on the main site, nothing saved:** the same table comparison as in the trial gives the same result. 1,051 tables became 1,046, and the 13 main tables of the books and masters are identical row by row apart from the dropped columns (GL Entry 234,096, Journal Entry 13,977, Account 2,197). The Error Log has nothing new. Account, Journal Entry and Mode of Payment open without errors, and ten reports show their rows. The two moved translations still work. Creating a company was not tried, since that would save data; the row that stopped it is gone.
- **Checksums:** `CHECKSUM TABLE` of GL Entry, Journal Entry, Journal Entry Account and Payment Entry has new values, because dropping a column changes them. Later comparisons start from the values of 2027-01-01.
- **Rollback:** the records of 4 to 7 can be restored from Deleted Document. For the rest, restore the backup; the code alone (`5211286` and a restart) brings no data back.
- **Noted for step 12:** `test_every_field_exists_as_defined_and_is_the_apps` fails where the HR app is installed, because both apps define the identity fields of Employee and the HR app's version wins. The patch doesn't touch them.

**Clean install compared with the main site (2026-12-08, ahead of step 17).** The payroll session installed the app on an empty site, `payroll-test.localhost`. A read-only comparison found:
- all 106 custom fields of `setup/custom_fields.py`, as defined and owned by the app;
- every money column at `decimal(30,9)`, the closing voucher types and the Account title setting in place, and the register on;
- 11 Tafsili Types and 50 Account Categories on both sites;
- 191 property setters, against 195 on the main site. The four extra ones repeat the length that the memorandum tables' JSON sets.
- **L-20 (new, low; fixed in step 10):** the Tafsili layer tables on Account are placed after `tafsili_rules_section`, a leftover field that only the main site has. They are hidden, so it doesn't show. Step 10 removes that field and has to give them another place anyway.

**L-21 (new, medium; fixed on 2026-12-08, your approval): there was no real backup history.**
- `bench backup` first deletes the site's backups older than 23 hours, unless `keep_backups_for_hours` is set, and it isn't set here.
- The six-hourly backup last ran on 2026-11-20. It needs cron, which stops with every container restart.
- **What this means for this file:** the backups named in earlier entries no longer exist. Copies that do: `development/update-backup-20261027/` and `development/kept-backups/20261208-before-golab/`. The second holds the states before the fiscal-year cleanup and before this migrate.
- **Fix.** It is in the local bench and dev container setup, not in the app, so a server needs its own:
  - `keep_backups_for_hours` is 720 (30 days) in `common_site_config.json`, for every site.
  - `.devcontainer/backup-if-due.sh` runs from cron at 10 minutes past each hour. It backs up each site whose newest backup is about 6 hours old, and sets an incomplete dump aside so the next hour tries again. Bench's own line ran at four fixed times a day, which a machine that is often off misses.
  - `.devcontainer/on-start.sh` puts back the hosts lines, the cron line and cron itself. It runs from the frappe user's `~/.profile`, so the first login shell after a container start does it; VS Code opens one when it connects. A rebuilt container also runs it as `postStartCommand`. VS Code doesn't apply a new `postStartCommand` to an existing container.
- **Tested:**
  - A new backup kept two from November, and a second run did nothing.
  - With cron stopped and the hosts lines removed, a login shell brought both back. The first version of that check was fooled by dead cron processes, which this container never cleans up.
  - Cron's own first run, at 10:10 UTC, made an intact backup.
- **Not tested:** a real container restart, because other sessions were using the bench.
- **Still open:** the backups are on the same drive as the database, and the bench itself still has to be started by hand.

**Decisions on 2026-11-24**
- **Q11:** the files with real company figures stay out of git: the fund and Veresk scripts in `data-migrations/`, `reports/`, `research_notes/` and the reconciliation `.docx`.
- **Q14:** `core.fileMode` is false in the app's repository and in frappe, erpnext and hrms.
- **Branches:** `main` is the one main line. 13 branches that were already part of it are deleted.

**Owner requests handled during Phase 4 (2026-11-03)**
- **Statement of Financial Position:** the account code now comes before the title, and the report offers ERPNext's "Group by Dimension" filter. Requested through the fund data session.
  - The filter needed the adapters too. ERPNext 16.52's Balance Sheet, Profit and Loss and Cash Flow group their columns by a dimension (`build_period_list`), but our Jalali adapters built only the periods, so ERPNext's own filter on those three reports was silently ignored.
  - `standard_reports._statement_periods` now builds the same dimension × period cells from the Jalali periods.
  - **Verified:** the 44 report runs on the real books are unchanged, except the statement's column order (same rows and chart). A new test module, `test_dimension_grouping` (3 tests), covers it. In the browser, grouping Veresk by cost center gives one "Main" column.
- **Typed digits in Vazirmatn under a Rahparvaz theme:** the theme session's change (`62c5dac`), committed as it was so the running checkout stays a fast-forward of this branch.
- **Account Types on the fund's and Veresk's charts:** set by the fund data session (72 accounts, backup `20261103_120132`), so Cash Flow now runs for both companies.

**Conventions**
- Code paths are relative to the **live checkout** `frappe-bench/apps/rahparvaz/`. This is the code the bench actually runs: branch `codex/iranian-ledger-reports`, HEAD `183f7ea`, **plus 66 uncommitted changes** (§3.3).
- This audit's own worktree is based on `main` (`e4199ff`), which is 81 commits behind HEAD. It still contains files that the live line deleted long ago, so it must not be used as the base for Phase 4 (see Q1).
- Every finding has an ID and a rank: **C** = Critical, **H** = High, **M** = Medium, **L** = Low. "Verified" means I confirmed it in the code or the database myself. "Reasoned" means it was established by reading code but not reproduced.
- No secrets appear in this file. Credentials are only ever referred to by key name (`db_password`, etc.).

---

## Contents

1. [Summary](#1-summary)
2. [Environment and method](#2-environment-and-method)
3. [Inventory (Phase 1)](#3-inventory-phase-1)
4. [What I believe was built (Phase 2)](#4-what-i-believe-was-built-phase-2)
5. [Feature map](#5-feature-map)
6. [Necessity verdicts](#6-necessity-verdicts)
7. [Correctness issues](#7-correctness-issues)
8. [Best-practice violations](#8-best-practice-violations)
9. [Code quality](#9-code-quality)
10. [Security and performance risks, ranked](#10-security-and-performance-risks-ranked)
11. [Target structure](#11-target-structure)
12. [Proposed refactor plan](#12-proposed-refactor-plan)
13. [Questions for you](#13-questions-for-you)
- [Appendix A — finding index](#appendix-a--finding-index)
- [Appendix B — evidence queries](#appendix-b--evidence-queries)

---

## 1. Summary

**What exists.** All the custom work lives in **one real custom app, `rahparvaz`**: about 17.5k lines of product Python plus JS and CSS, 12.8k lines of "tests", 40 DocTypes, 14 Script Reports and 2 Print Formats. Its goal is an Iranian accounting layer on ERPNext v16:

- Jalali calendar, Persian digits and RTL
- layered Tafsili (detail) accounts on every posting
- memorandum (انتظامی) accounts
- a gapless voucher register
- cheques
- party identity numbers
- year-end closing
- Iranian books and statements
- importers for two real companies' history

**What doesn't need cleaning:**
- The official apps (frappe 16.53.0, erpnext 16.52.1, hrms 16.52.0) have **no content edits**. Git reports 37 "modified" files, but these are only executable-bit changes caused by the Windows mount.
- There are no Client Scripts, Server Scripts, Workflows, Webhooks or custom DocTypes in either database.

**Other things on the bench:**
- A second custom app, `iranian_erpnext`, is an empty scaffold.
- The second site, `sandogh.localhost`, has never been used: zero transactions, zero page visits, last login 2026-10-04.

**What the usage evidence says.** The only user on `rahparvaz.localhost` is Administrator, so all usage is development and testing. The data consists of:

- **Imported history of two real companies:** Veresk, and the صندوق (the fund), 115k GL rows in total.
- **Two persistent test companies.**

Sales, purchasing, stock, HR and payroll have never been used. Several features built on 2026-10-20/21 have zero records yet (cheques, year-end, corrections, financial-reporting profiles). That means they are **new, not proven unnecessary**.

**Top findings** (the full list is in [Appendix A](#appendix-a--finding-index)):

| ID | Rank | Finding |
|---|---|---|
| C-1 | Critical | The Iranian Statement of Financial Position double-counts history by default. Verified on the fund's data: total assets of **59.42 trillion** Rial with the default "exclude closing documents", against **30.93 trillion** from the raw ledger. |
| C-2 | Critical | The running code is not under control. 66 changes are uncommitted, including the whole `financial_reporting` package that the uncommitted `hooks.py` depends on. 48 commits were never pushed, and other sessions were editing the same checkout today. |
| H-1 | High | The Jalali date parser reads Gregorian ISO dates as Jalali: `2024-05-10` becomes year 2645. |
| H-2 | High | Persian thousands and decimal separators (`٬` `٫`) truncate pasted amounts: `۱٬۲۳۴٬۵۶۷` becomes **1**. |
| H-3 | High | The Report class extension imports every Jalali adapter for every report on the site. The adapters copy ERPNext internals, and today's upgrade broke two of them (25 logged crashes of the P&L Margin view). |
| H-5, H-6 | High | The voucher register guard on every doctype blocks ERPNext's own after-submit saves once vouchers are made Permanent. Its counter is fragile under MariaDB snapshot isolation, which is **verified ON**, and 1020 "record has changed" errors already occur. |
| H-7 | High | Year-end closing posts real اختتامیه/افتتاحیه vouchers, which conflict with ERPNext's stock, AR/AP and PCV logic. |
| H-10 | High | The Iranian Trial Balance ignores user permissions on GL. |
| H-12 | High | A submitted cheque's status can be edited directly by Accounts User. |
| H-15 | High | The "tests" are scripts that run against the live database. They have left permanent test companies and vouchers there, and they create the `zz.*@example.com` user errors in the Error Log. |
| H-16 | High | Backups don't run: cron isn't running in the container. |

**Recommended shape** (detail in §11 and §12):
- Keep one custom app (`rahparvaz`).
- Make schema and settings reproducible from code with `module` set.
- Move company-specific one-off migration code out of the package.
- Turn the scripts into real `bench run-tests` tests on a test site.
- Fix the Critical and High items with tests.
- Bundle the assets.
- Get rid of the leftovers: dead code, orphan tables and property setters, and empty folders.

---

## 2. Environment and method

### 2.1 Versions (detected)

| Component | Version / state |
|---|---|
| Frappe | 16.53.0, `version-16` @ e8d41dd, upstream `github.com/frappe/frappe` |
| ERPNext | 16.52.1, `version-16` @ ade850b, upstream `github.com/frappe/erpnext` |
| HRMS | 16.52.0, `version-16` @ 5c72c06, upstream `github.com/frappe/hrms` |
| rahparvaz | 0.0.1, `codex/iranian-ledger-reports` @ 183f7ea, plus uncommitted changes; remote `gitlab.psrai.ir/veresk/erp-sandogh-rahahan` |
| iranian_erpnext | 0.0.1, `version-16` @ fa1e32a (1 commit, no remote) |
| Python / DB | Python 3.14.2; MariaDB 11.8.8, `innodb_snapshot_isolation=1`, REPEATABLE-READ |
| Runtime | `frappe_docker` devcontainer (Debian 12), `bench start` via honcho, redis-cache and redis-queue containers |

The conventions checked against are those of Frappe/ERPNext v16: `extend_doctype_class`, `doc_events`, `after_migrate`, IntegrationTestCase, bundles, Financial Report Template, and so on.

### 2.2 Sites

| Site | Apps | Use |
|---|---|---|
| `rahparvaz.localhost` | frappe, erpnext, rahparvaz, hrms | All development. 4 companies, 13 fiscal years, 8,168 Journal Entries, 115,454 GL rows. |
| `sandogh.localhost` | frappe, erpnext, iranian_erpnext | Setup wizard only (2026-10-04): 1 company, 96 accounts, **0 transactions, 0 route history, 0 errors**. |

`sites/apps.json` is stale: it still lists frappe 16.31.0 and erpnext 16.32.3, and has no hrms entry.

### 2.3 Method

1. **Git, for every app:** remote, branch, tag, status and diff, comparing with Windows git (container git reports false changes on the mount).
2. **Database, both sites:** read-only Python scripts with `frappe.connect()` that run only SELECTs. The scripts are in the session scratchpad, and the queries are summarised in [Appendix B](#appendix-b--evidence-queries).
3. **Config and infrastructure:** site and common config (secrets redacted), Procfile, crontab, running processes, backups, logs.
4. **Code:** four parallel read-only reviews of the rahparvaz code, one per area (Tafsili; memorandum/register/cheque/year-end/identity; localization/UI/tooling; reports/financial reporting/import). I then re-checked their key claims myself: C-1, H-1, H-2, H-5, H-6, H-12 and M-6 are verified.
5. **Cross-check:** today's post-upgrade compatibility audit (`development/update-backup-20261027/compatibility-audit-20261027.md`) and the earlier design documents in `docs/`.

**Caveat.** The live checkout was being edited by another session during this audit: the localization files were modified between 19:02 and 19:16 today to fix upgrade breakages. Line numbers may drift by a few lines.

---

## 3. Inventory (Phase 1)

### 3.1 Apps

| App | Origin | In scope | Notes |
|---|---|---|---|
| frappe | official | B (core edits) | clean, see 3.2 |
| erpnext | official | B | clean |
| hrms | official | B | clean |
| **rahparvaz** | custom (Veresk) | **A** | the product |
| iranian_erpnext | custom scaffold | A | `hooks.py` holds only metadata; there are no modules, files or patches; installed only on `sandogh.localhost` |
| `archived/apps/*` (outside `apps/`) | removed earlier | A (history) | `erp_sandogh` (2026-08-24, empty scaffold on the same GitLab remote as rahparvaz); `jalali_shamsi_datepicker` ×6 copies; `persian_calendar` (a predecessor of the Jalali report adapters). No code was copied into rahparvaz. |

### 3.2 Edits to official apps

None that matter.

| App | Files reported modified | Content change |
|---|---|---|
| frappe | 15 | none: mode `100755 → 100644` only |
| erpnext | 14 | none: mode only |
| hrms | 8 | none: mode only |

None of the three has untracked files. Nothing needs moving out of core.

The mode noise comes from `core.fileMode=true` on a Windows mount. Setting `git config core.fileMode false` in those checkouts would silence it (config change; asked in Q14).

`development/erpnext-banking-yarn-lock.patch` is for the `banking` app, which isn't installed, and it isn't applied anywhere.

### 3.3 Custom app `rahparvaz`

**Git state**

- **HEAD and history:** HEAD is `183f7ea` (2026-10-21). There are 89 commits. `origin/main` is at `06b1f1d` (4th commit) and `origin/codex/tafsili-test` at `c5fc032`, so **48 commits exist only on this disk**.
- **Uncommitted: 66 entries**, including:
  - `hooks.py`, `patches.txt` and `fa.csv`;
  - the whole `financial_reporting/` package and 7 new DocTypes;
  - 3 reports and 3 Financial Report Templates;
  - the desk themes;
  - `accounting_import/fund_sql.py` (which memory says must never be committed);
  - today's upgrade fixes in `localization/*`;
  - the folders `reports/` and `research_notes/`, and the file `docs/*.docx`.
- **Other branches:**
  - `feat/desk-themes` (2 commits) has been superseded by the newer untracked theme files.
  - `codex/financial-position-verification` and `codex/tafsili-test` are at `c5fc032`, which is old.
  - `main` is at `e4199ff`.
  - Worktree branches: `claude/erpnext-stock-bpmn-diagrams-dfa8c7` (docs), `claude/iranian-hr-payroll-design-414068` (no commits), and this audit's branch.

**Size by area** (lines; tests are counted separately)

| Package | Code | "Tests" | Purpose |
|---|---|---|---|
| `tafsili/` | 7,280 | 4,575 | layered Tafsili engine, UI back end, tools |
| `accounting_import/` | 2,382 | 79 | Nosa XML, Behandish SQL and Excel importers; rial capacity |
| `localization/` | 1,925 | 1,406 | Jalali adapters, exports, prints, themes |
| `ledger_reports/` | 1,411 | 1,488 | Iranian books engine |
| `financial_reporting/` (uncommitted) | 1,264 | 1,807 | P&L / CI on ERPNext's template engine, classification, EPS |
| `memorandum/` | 762 | 655 | memorandum accounts and ledger |
| `cheque/` | 720 | 594 | cheque lifecycle |
| `register/` | 717 | 506 | gapless voucher register |
| `year_end/` | 395 | 194 | year-end close |
| `party_identity/` | 237 | 123 | Iranian identity numbers |
| `accounting/` | 235 | 342 | document kinds (opening/closing) |
| `person_card/` | 158 | 58 | person card |

**Hooks** (`rahparvaz/hooks.py`)

- `app_include_css`: 8 files. `app_include_js`: 9 files plus `jalali.bundle.js`. `web_include_css` and `web_include_js` load the Persian digits on website pages.
- `extend_doctype_class`:
  - Report → `localization.report_extension.JalaliReportExtension`
  - Sales Invoice, Purchase Invoice, Payment Entry → `tafsili.*Extension`
  - Journal Entry → `memorandum.journal_entry.JournalEntryMemorandumExtension` and `tafsili.posting.TafsiliPostingExtension`
- `doctype_js`: Account (3 files), Journal Entry (2), Sales Invoice, Purchase Invoice, Payment Entry, Company.
- `doc_events`, **76 bindings** in total:
  - Account: before_validate ×2, validate ×3, on_update ×2, before_rename.
  - Journal Entry: validate ×2, before_update_after_submit, on_submit, on_cancel, on_trash.
  - Sales Invoice, Purchase Invoice and Payment Entry: validate.
  - GL Entry: before_validate, validate ×2, after_insert.
  - **`"*"`: before_cancel, before_update_after_submit, on_cancel** (voucher register).
  - 12 master doctypes × 4 events (Tafsili connections).
  - 4 party doctypes: validate (party identity).
- `ignore_links_on_delete = ["Tafsili Leaf Reference"]`.
- `after_migrate`, 8 hooks: document_kinds, tafsili.schema (which also creates the cheque and import fields), party_identity, memorandum, financial_reporting, accounting_import.rial_capacity, desk_theme, utils.reports.
- `override_whitelisted_methods`, 4: query report export, report view export, ERPNext account balance timeline, `switch_theme`.
- `pdf_body_html`: Jalali dates and Persian digits in PDFs.
- `jinja.methods`: 5.
- **No `fixtures`, no `scheduler_events`, no `after_install`.**

**Module Defs:** "Rah Parvaz" (all 40 DocTypes and 14 reports) and "Accounting", which is **empty**: it contains no doctypes or reports, only the `accounting/document_kinds.py` package.

**DocTypes (40)**
- **Tafsili** (17): Tafsili Group, Group Master, Leaf, Leaf Reference, Type, Type Master; Settings; Correction (+Account, +Line); Bulk Run (+Failure); Connection Skip; Refusal Log; Account Tafsili Layer, Target, Leaf.
- **Memorandum:** Memorandum Ledger Entry, Journal Entry Memorandum Account.
- **Register:** Voucher Register Entry, Counter, Settings.
- **Cheque:** Cheque (submittable), Cheque History, Cheque Invoice, Cheque Settings, Cheque Settings Account.
- **Year-end:** Year End Closing, Year End Layer Choice, Year End Step.
- **Import:** Accounting Import Batch, Accounting Import Record.
- **Financial reporting** (uncommitted): Financial Reporting Profile, Label, Note, Template History; Comparative Restatement (+Line); Dilutive Potential Share; Share Capital Movement.

**Reports (14 Script Reports):**
- Iranian Accounting Ledger
- Iranian Trial Balance
- Iranian Statement of Financial Position
- Iranian Profit and Loss Statement
- Iranian Statement of Comprehensive Income
- Account Classification Review
- Memorandum Ledger
- Voucher Register
- Voucher Register Check
- Tafsili Health Check
- Cheque Statement
- Cheque Cash Forecast
- Party Identity Check
- Person Card

A 15th folder, `statement_of_financial_position/`, contains only `__pycache__`.

**Print formats:** Accounting Document («سند حسابداری», on Voucher Register Entry) and Cheque Voucher.

**Financial Report Templates** (uncommitted): P&L by function, P&L by nature, comprehensive income, plus 21 Persian Account Categories.

**Patches** (all 10 executed on `rahparvaz.localhost`, see Patch Log):
- `check_tafsili_codes` (pre-sync guard)
- `hide_account_abbreviation`
- `remove_statement_of_financial_position`
- `reclassify_imported_documents` (**edited after it ran**)
- `migrate_memorandum_to_ledger`
- `remove_old_memorandum_model`
- `migrate_tafsili_to_layers`
- `upgrade_tafsili_schema`
- `backfill_tafsili_title_keys`
- `backfill_voucher_register` (ran today at 12:40; numbered 7,888 vouchers and **switched the register on**)

**Client assets:**
- 19 JS files in `public/js`. `vendor/` is empty.
- 8 CSS files, 2 fonts (Vazirmatn, plus a digit-glyph subset of DejaVu; licences present).
- `public/dist/` is a build output and is correctly git-ignored.

**Other folders in the repo:**
- `docs/`: 12 design documents, plus an untracked reconciliation `.docx` holding real fund figures.
- `scripts/`: a theme generator, `build_persian_input_digits.py`, and the untracked `extract_fund_sql.py`.
- `tests/`: 3 node `.cjs` tests.
- `reports/` and `research_notes/` (untracked): AI research output containing real company totals.
- `import_veresk/`: only `.pyc` files of deleted one-off scripts.

### 3.4 Customizations stored in the site databases

No app has a `fixtures` hook, so nothing below is exported as a fixture. Each item is classified by **where it comes from**. Owner is "Administrator" for everything; creation dates are given in each table.

**`rahparvaz.localhost`**

| Type | Count | Origin | Would a fresh install recreate it? |
|---|---|---|---|
| Custom Field | 156 | **107 by rahparvaz code** (after_migrate creators, 2026-09-23 → 10-21; `module` is NULL); 37 by HRMS install (2026-10-09); 12 by ERPNext install | Yes, via `after_migrate`, except leftovers (below) |
| Property Setter | 231 | **≈30 by rahparvaz code**: 21 `length=30` amount columns; JE `voucher_type` options; JE `accounts` reqd=0; `User.desk_theme` options; Account `title_field` and `show_title_field_in_link`; plus **4 orphans** for the deleted Memorandum Voucher/Line. **1 manual** (`Budget.budget_against` options, 2026-09-12, `is_system_generated=0`). **4 manual** list-view columns on Company (today). The rest come from ERPNext/HRMS installs and settings toggles (dimension hides, rounded total and in-words, naming series, provisional account). | The code ones yes; the manual ones **no** |
| Client Script / Server Script | 0 | — | — |
| DocType custom=1 | 0 | 5 experiment DocTypes (Tashilat, Tafsili 1, Tafsili Account, Detail Account, Detail Account Type) were created in the UI, never committed, and deleted on 2026-09-27. **Their tables remain** (8 rows). | — |
| Custom DocPerm | 477 | Copies of standard perms created by HRMS setup (76 on 2026-10-09) and today's migrate (118); the rest carry original stock creation dates. Not custom work. | yes (by the apps) |
| Role (custom) | 1 | "Employee Self Service" (HRMS user type) | yes |
| Workflow / State / Action Master | 0 / 3 / 3 | stock defaults | — |
| Print Format (custom-app) | 2 | rahparvaz files (standard="Yes") | yes |
| Letter Head | 2 | setup wizard | no (data) |
| Report (custom-app) | 14 | rahparvaz files. `keep_reports_interactive` rewrites `prepared_report` on these and on 5 standard reports every migrate. | yes |
| Notification | 2 non-standard | "Error Log" and "Integration Request" (disabled, install-time, exist on both sites) | — |
| Webhook / Assignment Rule / Auto Repeat | 0 | — | — |
| Workspace / Sidebar / Desktop Icon | stock only | synced by migrate; **no workspace links to any rahparvaz report or DocType** | — |
| Number Card | 3 private | "Sum of Debit", "Sum of Opening_debit", "Sum of Period_0" — created from report views (2026-09-14 → 10-20) | **no** |
| Web Form / Web Page | stock / 0 | — | — |
| Translation | 2 | «Accounts Setup → حساب‌ها» (09-05); «Detail Account → حساب تفصیلی» (09-21, for the deleted doctype) | **no** |
| Kanban Board | 6 | stock boards created on first visit (10-01) | — |
| Email Account | 1 | "Jobs" (HRMS default, disabled) | — |
| User | Administrator, Guest | no business users | — |
| Companies | 4 | شرکت آزمایشی صندوق and شرکت آزمایشی بین‌شرکتی صندوق (persistent **test** companies created by `tafsili/sample_data.py`); شرکت اندیشه راه ورسک; موسسه صندوق پس انداز کارکنان راه آهن | data |
| Fiscal Years | 13 | Mixed global and company years, and overlaps. ERPNext's daily job created "2025-2026" (global) and "2026-2027" today. See M-21. | data |

**Settings that differ from defaults and look deliberate**

- **System Settings**
  - Localization: `language=fa`, `country=Iran`, `time_zone=Asia/Tehran`, `currency=IRR`, `date_format=dd-mm-yyyy`, `number_format=#,###`, `first_day_of_the_week=Saturday`, `use_number_format_from_currency=1`, `float_precision=3`, `rounding_method=Banker's Rounding`.
  - **Production risks:** `allow_error_traceback=1`, `enable_mcp=1`, `session_expiry=170:00`, `login_with_email_link=1`.
  - Others: `apply_strict_user_permissions=1`, `dormant_days=4`.
- **Accounts Settings:** `allow_stale=1` with `stale_days=1`, `show_balance_in_coa=1`, `use_legacy_controller_for_pcv=1`, `unlink_payment_on_cancellation_of_invoice=1`, `book_deferred_entries_based_on=Days`.
- **Voucher Register Settings:** `enabled=1` (set by the patch).
- **Tafsili Settings and Cheque Settings:** empty, so defaults apply.
- **Global Defaults:** IRR / Iran.
- **Print Settings:** wkhtmltopdf, A4, "Redesign", with letterhead.
- **Currency IRR:** `#,###` with no fraction.
- **HR and Payroll settings:** HRMS install defaults, `payroll_based_on=Leave`.

**`sandogh.localhost`**
- 12 Custom Fields, all from the ERPNext install.
- 177 Property Setters, all created on install day (2026-10-04).
- 7 Custom DocPerms on Address, from ERPNext setup.
- The "Iranian ERPNext" Module Def, which is empty.
- Nothing else.

### 3.5 Config and infrastructure

| Item | Finding |
|---|---|
| `common_site_config.json` | `developer_mode=1`, `live_reload`, `serve_default_site`, `use_redis_auth=false`, `gunicorn_workers=33` (unused under `bench serve`), `background_workers=1`, `shallow_clone=true`. The maintenance and pause flags left by the failed `bench update` are cleared again. |
| `rahparvaz.localhost/site_config.json` | `db_name`, `db_user`, `db_password` (not shown), `developer_mode=1` |
| `sandogh.localhost/site_config.json` | `db_*` keys only |
| Procfile | development: `bench serve`, socketio, watch, schedule, one worker |
| nginx / supervisor | none (devcontainer): **no production deployment config exists yet** |
| crontab | `bench --site all backup` every 6 h, but **cron is not running** in the container and `logs/backup.log` does not exist (H-16). Only the manual pre-update backups of 2026-10-27 exist, on the same disk. |
| Locks | stale `rahparvaz.localhost/locks/building_website_search.lock` |
| Logs | 46 MB, rotated |
| Extra scripts | `development/installer.py` (frappe_docker), `vscode-example/`, `update-backup-20261027/` (upgrade evidence and scripts), `Guides/خرید.md` |
| Databases | Earlier notes mention a third MariaDB schema `_eb6c80e2b83313ca` that belongs to no site (not verifiable without root; listed for completeness) |

### 3.6 Git history: the order things were built in

Combining git history, the database's Deleted Documents and Route History:

1. **2026-08-18 to 08-24: false starts.** The bench was created and two third-party Jalali apps were tried (`jalali_shamsi_datepicker`, `persian_calendar`), then archived. `erp_sandogh` was scaffolded and archived. `rahparvaz` was initialized on 08-24 with an "Accounting" module and a Module Def "RP Accounting", which was deleted the same day.
2. **08-24 to 09-05:** Jalali utilities and an override, hiding the company abbreviation in account names, Persian numerals. This is where `main` ends.
3. **09-13 to 09-27: DB-only experiments.** The DocTypes Tashilat (loans), Tafsili 1, Tafsili Account, Detail Account and Detail Account Type, plus 3 Accounting Dimensions, were tried and deleted on 09-27. Their routes are still in Route History.
4. **09-23 to 09-27:** "flexible Tafsili" (an allocation model), accounting import staging, the Nosa XML import of Veresk.
5. **09-29 to 10-04:**
   - Iranian Trial Balance; four separate ledgers (General, Tafsili, Moein, Journal); memorandum ledger v1 (the "Memorandum Voucher" doctype).
   - Two attempts at the Statement of Financial Position.
   - The legacy Jalali and digit code was removed in favour of `jalali.bundle.js`.
   - Rial capacity, RTL tables.
6. **10-11:** the four ledgers were consolidated into "Iranian Accounting Ledger" (the old reports were deleted on 10-06); Jalali periods across reports and exports; Persian digits while typing.
7. **10-13:** document kinds; memorandum v2 (the `is_memorandum` flag); the fund imported from Behandish SQL. `fund_sql.py` is uncommitted.
8. **10-18:** memorandum moved into a Journal Entry section with its own ledger, and the v1 doctypes dropped. **Layered Tafsili** replaced the allocation model. Desk themes started on a branch.
9. **10-20:** Tafsili design v2.2 and phases A, B, C4, D1, E1. Cheque core. Voucher register T1a–c.
10. **10-21:** accounting-document print, party identity, year-end close, person card (HEAD).
11. **10-18 to 10-27, uncommitted:** the financial-reporting framework (P&L by function and nature, CI, classification, EPS, restatement), a newer desk-themes version, the fund SQL importer, and today's upgrade fixes.
12. **10-27:** upgrade to frappe 16.53, erpnext 16.52.1, hrms 16.52. The register backfill ran. A compatibility audit was done.

**Replaced and abandoned work**
- Two Jalali apps and one scaffold app (archived).
- Five UI-made DocTypes (tables left behind).
- Accounting Dimensions as Tafsili.
- The Tafsili allocation model (remnant: the `tafsili_rules_section` anchor field and `convert.py` vocabulary).
- Memorandum Voucher v1 (remnant: 4 orphan Property Setters and the dead `memorandum/migration.py`).
- Four separate ledgers (merged).
- Two Statement of Financial Position attempts (remnant: a `__pycache__`-only folder).
- `fund_excel.py` (staged for deletion).
- `veresk_rial_rescale.py` (the `source_amount_scale` field it left is used by the importer; see §6).
- `import_veresk/` (`.pyc` only).
- `account_tree_label.js` (deleted in the working tree; ERPNext 16.52 now does the same thing).

---

## 4. What I believe was built (Phase 2)

All usage below is from `rahparvaz.localhost`. With a single (admin) user, "usage" means **what the developer exercised and what data exists**, not what business users rely on. Zero usage of a feature created after 2026-10-18 is flagged as **new**, not unneeded.

### P1. Run ERPNext in Persian with the Jalali calendar

Every date shows and is entered as Shamsi (picker, list, form, report, Excel export, PDF), every digit is Persian, report tables are right-to-left, and fiscal periods in the standard statements are Jalali months, quarters and years.

- **Code:**
  - `public/js/jalali.bundle.js` and `persian_digits.js`, `public/css/*`.
  - `localization/` (`calendar.py`, `report_extension.py`, `standard_reports.py` plus 7 more adapters, `export_dates.py`, `report_export.py`, `list_export.py`, `print_dates.py`, `display_digits.py`).
  - `translations/fa.csv` (977 lines).
- **Evidence:** the adapted standard statements are among the most-opened pages: Balance Sheet 175 visits, P&L 97, Cash Flow 40. The Persian translations are applied site-wide (`language=fa`).

### P2. Present the chart of accounts the Iranian way

Account names appear without the company abbreviation (`hide_account_abbreviation` patch: `title_field=account_name`). Accounts are organised as group → Kol → Moein, and classified for statements: expense nature, plus Kol-to-Moein inheritance with a manual override.

- **Code:**
  - `financial_reporting/inheritance.py`, `validation.py`, `public/js/account_classification.js`.
  - The Account Classification Review report.
- **Evidence:**
  - Tree/Account is the most-visited page (245).
  - 153 accounts have an expense nature and 61 have their own classification.

### P3. Detail (Tafsili) accounts on every posting

This is the Iranian "تفصیلی" level. An account declares up to 4 (configurable up to 8) layers. Each layer accepts leaves from chosen Tafsili Groups, which can be tied to masters (Customer, Supplier, Employee, Cost Center, Project, Bank Account, Item, Warehouse, Asset, Department, Shareholder, Cheque). Values are entered on JE, SI, PI and PE rows and headers, or derived automatically from party, cost center or project, and carried into every GL Entry. Around it sit:

- health checks and bulk connect tools;
- a correction document;
- Excel import and export;
- opening balances from Excel;
- the Tafsili trial balance and ledger.

**Code:** `tafsili/` (32 modules), 17 DocTypes, `public/js/tafsili_*.js`, 4 patches.

**Evidence:**
- 27 groups and 1,460 leaves (1,395 of them in the fund).
- `GL Entry.tafsili_1` is filled on **73,281 of 115,454** rows (63%).
- Layers 2 and 3 appear on only 5 rows (tests); layer 4 is never used.
- SI, PI and PE carry no Tafsili because there are no such documents.
- Bulk Run, Correction, Connection Skip and Refusal Log have 0 records. They were built on 10-20, so they are **new**.

### P4. Memorandum (انتظامی) accounts

Off-balance-sheet commitments and guarantees. Accounts flagged `is_memorandum` can only be used in a separate section of the Journal Entry. They post to `Memorandum Ledger Entry`, never to the GL, and have their own report.

- **Code:** `memorandum/`, 2 DocTypes, `memorandum_*.js`, `JE.accounts` reqd=0.
- **Evidence:**
  - 35 flagged accounts.
  - **9,350** ledger rows: the fund 9,230, Veresk 116 (58 of them cancelled), test company 4.
  - 395 historic Versions of the v1 doctype.

### P5. Kinds of accounting documents

Journal Entries are classified as Opening, Closing (اختتامیه) or Account Closing, so books and statements can include or exclude them. Two extra `voucher_type` options are added, and a patch reclassified the imported documents.

- **Code:** `accounting/document_kinds.py` and a patch.
- **Evidence:** 17 closing-type and 8 opening-type submitted Journal Entries in the two real companies.

### P6. Gapless voucher register (دفتر ثبت اسناد)

Every posting voucher gets an official sequential number per company and fiscal year, plus a daily number. Vouchers move through Temporary → Permanent → Final. Permanent vouchers can only be cancelled or changed with a reason, by a "changer" role. A renumbering tool and the «سند حسابداری» print complete it.

- **Code:** `register/`, 3 DocTypes, `voucher_register.js`, the "*" hooks, a patch.
- **Evidence:**
  - **7,888** entries, all created today at 09:10 by the backfill patch.
  - Register enabled.
  - 1 visit to each report.
  - Built on 10-20/21: **new**.

### P7. Cheque management

Received and issued cheques as a submittable document. Submitting creates a Payment Entry; each later step (deposit, collect, bounce, return, …) creates a Journal Entry that can be undone. Around it: statement, cash forecast, calendar, Cheque Voucher print, and open cheques from Excel.

- **Code:** `cheque/`, 5 DocTypes, `cheque*.js`, Journal Entry Account / Payment Entry `cheque` fields.
- **Evidence:** 0 cheques; 1 test print. Built on 10-20: **new**.

### P8. Iranian identity of parties

National code, legal entity ID, economic code, registration number and postal code on Customer, Supplier, Employee and Shareholder, with checksum validation, a check report, and a Person Card (all roles, balances, open invoices and cheques of one person).

- **Code:** `party_identity/`, `person_card/`.
- **Evidence:** 0 values filled (4 test customers, 5 test suppliers). Built on 10-21: **new**.

### P9. Year-end closing

Close the temporary accounts into P&L summary and retained earnings, close the balance sheet (اختتامیه), open the next year (افتتاحیه), per account/party/cost-center/Tafsili tuple, with tie-outs and reversal.

- **Code:** `year_end/` and 3 DocTypes.
- **Evidence:** 0 records. Built on 10-21: **new**. Overlaps ERPNext's Period Closing Voucher (H-7).

### P10. Iranian books and statements

- Iranian Accounting Ledger: journal, Kol, Moein and Tafsili books, with a per-user column editor.
- Iranian Trial Balance: 2, 4, 6 or 8 columns, by group/Kol/Moein/Tafsili level.
- Iranian Statement of Financial Position.
- **Uncommitted:** Iranian P&L by function or nature (Iranian Accounting Standard 1), Statement of Comprehensive Income, EPS (Standard 30), comparative restatement, labels and notes, on ERPNext v16's Financial Report Template engine.

**Code:** `ledger_reports/`, `rah_parvaz/report/iranian_*`, `financial_reporting/`, 3 templates.

**Evidence:**

| Report | Visits | Notes |
|---|---|---|
| Iranian Accounting Ledger | 124 | its predecessors had 82 more |
| Iranian Statement of Financial Position | 93 | |
| Iranian Trial Balance | 74 | |
| Iranian P&L | 32 | 0 Financial Reporting Profiles, so it errors with "company has no profile" (13 times) |
| Iranian Statement of Comprehensive Income | 7 | same profile problem |

### P11. Bring two real companies' history in

- **Veresk:** from Nosa XML, one batch on 09-27 (3,252 staged records).
- **The fund:** from the Behandish SQL Server database (`fund_sql.py`, uncommitted), years 1403-04 and 1404-05, one Journal Entry per source document. Earlier it came from Excel (`fund_excel.py`, now deleted).
- Amount columns were widened to DECIMAL(30,9) because the Rial totals overflow ERPNext's 21,9.

**Code:** `accounting_import/` and 2 DocTypes.

**Evidence:** the Veresk and fund Journal Entries are 8,149 of the 8,168 Journal Entries on the site (they carry `accounting_import_source_key`).

### P12. Personalised desk themes

Firuzeh, Lajevard and Zarrin light, dark and automatic themes with the Vazirmatn font.

- **Code:** `localization/desk_theme.py`, theme CSS and JS, a `User.desk_theme` property setter, the `switch_theme` override.
- **Evidence:** Administrator uses "Lajevard Automatic". The sidebar theming broke with Frappe 16.53 (upgrade audit C2).

---

## 5. Feature map

| Feature | Components (all locations) | Inferred purpose | Usage evidence | Main issues |
|---|---|---|---|---|
| Jalali UI | `jalali.bundle.js`, `jalali.css`, `localization/calendar.py`, `report_extension.py`, `standard_reports.py` + 7 adapters, `export_dates.py`, `report_export.py`, `list_export.py`, `print_dates.py`, `account_balance_timeline.py`, override hooks, `pdf_body_html`, jinja | P1 | always on; adapted statements are top pages | H-1, H-3, H-4, M-2, M-3 |
| Persian digits | `persian_digits.js` (desk and web), `persian_input_digits.css` + font, `display_digits.py`, digit maps in 9 places | P1 | always on | H-2, M-4, L-10 |
| RTL report tables | `report_tables.js/.css` | P1 | all reports | M-5 |
| Account presentation and classification | patch `hide_account_abbreviation`, `financial_reporting/inheritance.py`, `validation.py`, `account_classification.js`, Account Classification Review, 2 Account custom fields | P2 | 153 classified accounts; 245 tree visits | M-22, L-1 |
| Tafsili | `tafsili/*`, 17 DocTypes, 8 JS files, 4 patches, 4 class extensions, 13 doc_event groups, 63 custom fields | P3 | 1,460 leaves; 63% of GL rows | H-8, H-9, M-6, M-11, M-12, M-13, M-16, M-18 |
| Memorandum | `memorandum/*`, 2 DocTypes, 2 JS files, JE extension, Account/JE/GL hooks, 3 custom fields, `JE.accounts` reqd=0 | P4 | 9,350 ledger rows | M-10, L-1 |
| Document kinds | `accounting/document_kinds.py`, JE `voucher_type` property setter, monkeypatch, patch | P5 | 25 closing/opening JEs | C-1, M-2, M-9, L-6 |
| Voucher register | `register/*`, 3 DocTypes, "*" hooks, GL after_insert, print format, `voucher_register.js`, patch | P6 | 7,888 entries (backfill) | H-5, H-6, M-7, M-10 |
| Cheques | `cheque/*`, 5 DocTypes, 4 JS files, 2 custom fields (created by `tafsili/schema.py`), 2 reports, print format | P7 | 0 (new) | H-12, M-15, M-16 |
| Party identity / Person card | `party_identity/*`, `person_card/*`, 25 custom fields, 2 reports | P8 | 0 values (new) | M-8, L-13 |
| Year-end close | `year_end/*`, 3 DocTypes | P9 | 0 (new) | H-7 |
| Iranian books | `ledger_reports/*`, Iranian Accounting Ledger, Iranian Trial Balance, `ledger_columns.js`, `ledger_navigation.js` | P10 | 124 + 74 visits | H-10, H-11, M-18, M-24 |
| Iranian statements | Iranian Statement of Financial Position (over the stock Balance Sheet), Iranian P&L, Iranian Statement of Comprehensive Income, `financial_reporting/*`, 3 templates, 7 DocTypes, `performance_statements.js`, 3 custom fields | P10 | 93 / 32 / 7 visits; 0 profiles | **C-1**, M-17, M-19 |
| Import | `accounting_import/*` (Nosa XML, Behandish SQL, Excel), 2 DocTypes, 9 custom fields, `rial_capacity` | P11 | 8,149 imported JEs | H-13, H-14, M-14 |
| Desk themes | `desk_theme.py`, 4 CSS files, `desk_themes.js`, fonts, `User.desk_theme` property setter, `switch_theme` override, branch `feat/desk-themes` | P12 | 1 user | M-5 |
| Report interactivity | `utils/reports.py` (after_migrate) | keep reports out of the prepared-report queue | — | L-5 |

**Where the components overlap** (conflict risk):

| What | What touches it |
|---|---|
| Journal Entry | 2 class extensions (Tafsili, Memorandum); the Memorandum and Tafsili `validate` hooks; the Tafsili after-submit hook **and** the register's "*" after-submit guard; on_submit/cancel/trash hooks; 2 doctype JS files; 3 property setters; 17 custom fields |
| GL Entry | Tafsili before_validate and validate, memorandum validate, register after_insert, the `length=30` setters, the import reclassify patch (raw UPDATE), Tafsili correction (raw UPDATE) |
| Account | 8 hooks from 3 subsystems (Tafsili, Memorandum, Financial reporting), 3 doctype JS files, 7 custom fields, 2 property setters |
| `erpnext.accounts.report.financial_statements` | monkeypatched by `standard_reports.py` **and** `document_kinds.py`, with two different "already patched" markers, so the conditions are applied twice (M-2) |
| Persian digits | converted in 9 places (4 Python, 5 JS) |

---

## 6. Necessity verdicts

**KEEP** = needed as is (bug fixes may still apply). **MERGE** = keep the behaviour but combine or move it. **REMOVE** = delete; this needs your approval, and a patch when data is involved. **ASK ME** = a product decision only you can make.

| Component | Verdict | Evidence / reason |
|---|---|---|
| `rahparvaz` app | **KEEP** | It is the product. |
| `iranian_erpnext` app | **ASK ME** (recommend REMOVE) | An empty scaffold, installed only on the unused site (Q2). |
| `sandogh.localhost` site | **ASK ME** (recommend REMOVE after backup) | 0 transactions or visits since setup. The fund's data lives on `rahparvaz.localhost` (Q2). |
| `archived/apps`, `archived/sites` | **ASK ME** (recommend REMOVE) | Outside the apps; history only. |
| Jalali UI (`jalali.bundle.js`, calendar, exports, prints) | **KEEP** | Core to P1. Fix H-1, H-4, M-3. |
| Report extension plus accounting adapters (Balance Sheet, P&L, Cash Flow, Gross/Net Profit, Financial Ratios) | **KEEP**, refactor | Most-used pages. Fix H-3 and M-2. |
| Non-accounting Jalali adapters (Sales/Purchase Analytics, Stock Analytics, Production, Manufacturing Summaries, Issue Analytics, Fixed Asset Register, Forecasting) | **ASK ME** | These modules have never been used on the site (≤ 4 visits each, no transactions), and each copy of ERPNext logic breaks on upgrades (Q8). |
| `persian_digits.js` value rewriting | **MERGE** into the font-only display (ASK ME, Q7) | The CSS digit font already shows Persian digits. The JS value rewriting causes H-2 and M-4. |
| `report_tables` | **KEEP** | RTL and number fitting for all reports. |
| Desk themes | **ASK ME** (Q6) | 66 KB of CSS on every page for every user; partly broken by 16.53. If kept: commit the working-tree version and delete branch `feat/desk-themes`. |
| `utils/reports.keep_reports_interactive` | **MERGE** | Set `prepared_report` in the app's own report JSON and stop rewriting ERPNext's reports (L-5). |
| `hide_account_abbreviation` patch | **KEEP** | Consider number + name as the title (M-22, Q13). |
| Account classification, inheritance, Account Classification Review | **KEEP** | P2, actively used. |
| Tafsili engine, DocTypes, UI | **KEEP** | P3, central and used. |
| `tafsili/validation.py`, `migration.py`, dead functions (L-1) | **REMOVE** | Dead, or one-shot code for a patch that has already run. *(Corrected in step 2: `convert.py` stays. It is the importers' and fixtures' builder from "entire group / specific leaf" rule rows, not leftover model code.)* |
| `tafsili/sample_data.py`, `sample_v2.py`, test modules as scripts | **MERGE** into real tests | H-15 |
| Memorandum | **KEEP** | P4, used. |
| `memorandum/migration.py` | **REMOVE** | Dead: it refers to dropped tables. |
| Document kinds | **KEEP** | P5. Restrict who may use the closing types (M-9). |
| Voucher register | **KEEP**, redesign the guard and counter | P6. Q5 decides synchronous versus asynchronous numbering. |
| Cheques | **KEEP** | P7, new. Fix H-12 and M-15. |
| Party identity, Person card | **KEEP** | P8, new. Q12 decides economic code versus `tax_id`. |
| Year-end close | **ASK ME** (Q4) | Overlaps ERPNext's Period Closing Voucher and conflicts with AR/AP/stock (H-7). New, 0 use. |
| Iranian books (ledger, Iranian Trial Balance) | **KEEP** | P10, most used. |
| Iranian Statement of Financial Position | **KEEP**, fix C-1 | Used (93 visits). |
| Financial reporting framework (uncommitted) | **KEEP**, commit first | Your active work: Standard 1 / CI / EPS. |
| Nosa XML importer (`service.py`, `nosa_xml.py`, `masters.py`, `vouchers.py`) | **ASK ME** (Q9) | A generic format with Veresk assumptions built in: an onboarding tool, or a finished one-off? |
| `fund_sql.py`, `scripts/extract_fund_sql.py`, `veresk_statement_categories.py`, `legacy_cleanup.py` | **REMOVE from the package**: done in step 2, now in `data-migrations/` | Company-specific, destructive, not product (H-14). *(Corrected in step 2: `rial_precision.py` is a generic IRR display setting and moves into the setup module in step 9; `ledger_reports/acceptance.py` is a development probe and goes with the test scripts in step 12.)* |
| `rial_capacity` | **MERGE** into a core "accounting schema" setup module and cover all ledger tables | H-13 |
| `Accounting Import Batch.source_amount_scale` custom field | **KEEP** *(corrected in step 10; was REMOVE)* | The importer reads it: it multiplies every imported amount and is part of a voucher's fingerprint. Veresk's batch (788 vouchers) holds 100. |
| JE `accounting_import_*` fields | **KEEP** | They hold source-voucher keys and numbers for 8,149 JEs. Create them with the importer, not with the Tafsili schema. |
| Module Def "Accounting" | **REMOVE** (patch) | Empty module. |
| Empty and `.pyc`-only folders (`import_veresk/`, `report/statement_of_financial_position/`, `public/js/vendor/`, `www/`, `config/`, `templates/pages/`) | **REMOVE** | No content and no data. |
| `reports/`, `research_notes/`, `docs/sandogh_statement_reconciliation_1404.docx` | **ASK ME** (Q11) | They contain real company figures and don't belong in the app repo. |
| `tests/*.cjs` | **KEEP** | Wire them into `package.json` and pre-commit. |
| Orphan tables (5), orphan Property Setters (4), the "Detail Account" Translation, Account `tafsili_rules_section` anchor | **REMOVE** (idempotent patch) | Leftovers of removed models. |
| Translation «Accounts Setup → حساب‌ها» | **MERGE** into `fa.csv` | Otherwise it is lost on a fresh install. |
| 3 private Number Cards | **ASK ME** (recommend REMOVE) | Ad-hoc report experiments. |
| Manual Property Setters (`Budget.budget_against` options; Company list columns) | **ASK ME** | Export to the app if wanted, otherwise leave as site preference. |
| Persistent test companies and their data | **ASK ME** (Q3) | Left by test scripts. |

---

## 7. Correctness issues

Items in this section were verified unless marked "reasoned".

### C-1 · Critical · The Iranian Statement of Financial Position double-counts every year after the first closed year

- **Where:**
  - `rah_parvaz/report/iranian_statement_of_financial_position/iranian_statement_of_financial_position.js:86-88` sets `exclude_closing_documents` on by default.
  - `accounting/document_kinds.py:107-169` applies the exclusion to all GL history.
  - `localization/standard_reports.py:~296`.
- **What happens:** with no Period Closing Voucher, ERPNext sums all GL rows up to each column date. Excluding every closing document while keeping every opening document counts the previous year's balances twice (once from its own movements, once via the next year's opening).
- **Verified:** for the fund, balance-sheet asset rows up to 2026-06-21 are:

  | Document kind | Asset balance (Rial) |
  |---|---|
  | All rows | 30.93 trillion |
  | Without the closing documents | **59.42 trillion** (closing entry contribution −28.49 trillion) |

  Today's upgrade audit made the same observation in its "Design note". The report's exact output was not re-run, because this audit is read-only.
- **Fix:** exclude a closing document only when it is dated in or after the column's period, or always exclude the closing document together with the following opening document. Add a regression test on synthetic two-year data.
- A related data consequence comes from your decision that openings keep their source date: the fund's opening documents are dated 1403/07/30 and 1404/07/28. Any balance sheet dated between a closing document (1404/03/31) and the next opening (1404/07/28) has no opening balances. This is a consequence of a decision you already made, recorded here so it isn't a surprise.

### H-1 · High · Gregorian ISO dates are read as Jalali

- **Where:** `public/js/jalali.bundle.js:25-32, 46-59`.
- **What happens:** `isoFromJalali` accepts `YYYY-MM-DD` with any year from −61 to 3177. `"2024-05-10"` is treated as the Jalali date 2024/05/10, which is Gregorian **2645-08-01**. The ISO fallback after it is unreachable for real years. Three-digit years are also accepted.
- **Affects:**
  - typing or pasting ISO dates into Date and Datetime fields;
  - grid paste (`frappe.datetime.user_to_str`);
  - date filters in datatables.

  Postings into a non-existent fiscal year are refused, but other date fields (cheque due date, birth date, validity dates) store the wrong date silently.
- **Fix:** treat `\d{4}-\d{2}-\d{2}` with year ≥ 1700 as Gregorian first; accept Jalali only between 1300 and 1499; add node tests.

### H-2 · High · Persian separators truncate amounts

- **Where:** `public/js/persian_digits.js:13-16` (`toLatin`) and its Int/Float wrappers.
- **What happens:** digits are converted, but `٬` (U+066C) and `٫` (U+066B) are not. Frappe's `flt` then parses `"۱٬۲۳۴٬۵۶۷"` as **1** and `"۱۲٫۵"` as **12**. The app's own `performance_statements.js` displays amounts with exactly these separators, so copying a figure from a statement into an amount field corrupts it silently.
- **Fix:** map both separators to the system separators in a single shared converter; add tests.

### H-4 · High · Replacing the date picker breaks HRMS (and loosens ERPNext constraints)

- **Where:** `jalali.bundle.js:195-199` replaces `make_picker`, so `control.datepicker` never exists.
- **What breaks:**
  - HRMS `attendance_list.js:141`: the Mark Attendance dialog throws.
  - `leave_application.js:199-200`: throws when Half Day is used with different dates.
  - ERPNext buying, sales order and employee forms use `?.`, so they silently lose their min/max dates.
- **Fix:** expose a shim `datepicker` with `update({minDate, maxDate})`, `selectDate`, `clear` and `destroy`.

### H-5 · High · The register guard runs on every doctype and blocks ERPNext's own flows

- **Where:** `hooks.py:229-233`; `register/status.py:131-146`. The only exemptions are import, patch, migrate, install and setup wizard (`SYSTEM_FLAGS`, line 16).
- **What happens:** once a period is made Permanent, any after-submit save of a numbered voucher needs a changer role **and** a reason that only `cancel_with_reason` can supply. ERPNext saves submitted vouchers internally in several flows:
  - Payment Reconciliation (`erpnext/accounts/utils.py:710,768`);
  - Process Payment Reconciliation (`process_payment_reconciliation.py:429`);
  - asset updates (`asset.py:1457`).

  These start failing, including in background jobs.
- **Also:** Final and Permanent don't stop new back-dated postings. `register/core.py:78` numbers them Temporary inside a Final year, and nothing locks the period (no Accounting Period and no `accounts_frozen_till_date` is set).
- **Fix:**
  - guard only GL-relevant fields;
  - exempt `flags.ignore_validate_update_after_submit` and reconciliation contexts;
  - refuse postings into Final years (GL Entry validate);
  - have Final set an Accounting Period or freeze date.

### H-6 · High · The gapless counter under MariaDB snapshot isolation

- **Where:** `register/core.py:24-39, 66-84`.
- **What happens:** the counter row is locked with `SELECT … FOR UPDATE` late in the submit transaction, then held until commit. That serialises all posting per company and fiscal year.
- **Verified:** `innodb_snapshot_isolation=1`, and the Error Log already holds 36 + 2 + 1 `QueryDeadlockError 1020 Record has changed since last read` errors on other tables. With the variable on, a second concurrent submit in the same company and year gets error 1020 and fails.
- **Also:** the daily number is computed with a non-locking `count(*)`, so duplicate daily numbers are possible (there is no unique index on it).
- **Not load-tested here.**
- **Fix** (Q5): assign numbers asynchronously in a single per-company job, which still produces gapless numbers; or keep synchronous numbering, take the lock first, and accept serialised posting. Add a per-date counter either way.

### H-7 · High · Year-end closing with real vouchers conflicts with ERPNext sub-ledgers (reasoned)

- **Where:** `year_end/closing.py:128-165`, `year_end/engine.py:139-167`.
- **What happens:**
  - With perpetual inventory, JE validation refuses rows on stock accounts.
  - Closing and reopening AR/AP accounts with a party but no reference creates unallocated Payment Ledger Entries. Accounts Receivable/Payable and reconciliation then show phantom outstandings and advances.
  - `is_opening` JEs are refused once any Period Closing Voucher exists. Elsewhere, `register/backfill.py:41-47` treats PCVs as a valid close, so the two are inconsistent.
- **Not covered:** custom accounting dimensions, memorandum balances, and blocking on drafts.
- **Fix** (Q4): make اختتامیه/افتتاحیه presentation documents generated from the ledger, or exclude stock, AR/AP and asset accounts and use proper references.

### H-8 · High · Tafsili goes stale after an after-submit edit and repost on Sales Invoice, Purchase Invoice or Payment Entry (reasoned)

- **Where:** `tafsili/stages.py:322-356` covers only Journal Entry; `stages.py:85-87` makes stage C silent during reposts.
- **What happens:** change an invoice item's cost center (or income account) after submit and repost. The GL row gets the new cost center with the **old** cost center's leaf, or mandatory layers end up empty, with no error.
- **Fix:** a generic `before_update_after_submit` recompute for SI, PI and PE over `voucher_rows`.

### H-9 · High · Cancelling a Tafsili Correction corrupts unrelated rows (reasoned)

- **Where:** `tafsili/correction.py:298-299, 357-367`.
- **What happens:** reversal updates every row of the voucher that now carries the target leaf, including rows that carried it before the merge. Voucher and GL then disagree, and the next repost spreads the error.
- **Also:** a correction cannot be reversed after any repost, because its lines key on GL row names (`correction.py:281-292`).
- **Fix:** record the changed child rows, and key lines on voucher, account and `voucher_detail_no`.

### H-11 · High · The Iranian Trial Balance accepts any company's fiscal year

- **Where:** `rah_parvaz/report/iranian_trial_balance/iranian_trial_balance.py:50-64`; the JS default is `erpnext.utils.get_fiscal_year(today)` with no query filter.
- **What happens:** for the fund (years run July–June), picking the global March-based year shifts the opening/period split across the fund's closing documents, which gives a wrong or unbalanced Trial Balance.
- **Fix:** validate with `get_fiscal_year(date, company=…)` and reuse the ledger's `fiscal_year_query`.

### H-12 · High · A cheque's status and history can be edited after submit

- **Where:** `rah_parvaz/doctype/cheque/cheque.json` has `allow_on_submit` on `status`, `history`, `opening_voucher_type`, `opening_voucher`, `own_bank_account` and `remarks`. Verified.
- **What happens:** `read_only` is not enforced server-side, and update-after-submit needs only `submit` permission, which Accounts User has. A PUT can set status to "Collected" without the bank voucher, or delete history rows.
- **Fix:** remove `allow_on_submit` from status, history and the opening voucher fields (the code already uses `db_set`).

### M-15 · Medium · Cheque lifecycle robustness (reasoned)

- **No lock:** `run_step` takes no lock (`cheque/document.py:133-155`), so two clicks post the step twice.
- **Wrong in foreign currency:** `vouchers.py:69` hardcodes the exchange rate to 1, and step JEs aren't multi-currency.
- **Stale status:** a cheque's PE or step JE (and a Year End Step's JEs) can be cancelled from its own form, leaving the cheque or closing state stale.
- **Fix:** take `for_update` on the status; add currency support or refuse foreign-currency accounts; add a `before_cancel` on JE/PE that refuses linked vouchers unless the call comes from the owning flow.

### M-10 · Medium · Memorandum-only Journal Entries fall outside other controls

- **No register number:** they have no GL rows, so `on_gl_entry` never runs.
- **No period close:** they skip the Period Closing Voucher check (`memorandum/journal_entry.py:75-84` omits `validate_against_pcv`).
- **No reversal:** ERPNext's Reverse Journal Entry maps only the `accounts` table.
- **Layers 5–8 invisible:** the Memorandum Ledger hardcodes 4 layers (`memorandum_ledger.py:21`).
- **Company currency only.**
- The print omits memorandum lines on mixed JEs.

### M-16 · Medium · Tafsili edge cases

- **Foreign currency:** the opening-balance import (`tafsili/opening.py:221-274`) and the cheque opening import can't handle foreign-currency accounts, and the tie-out compares account currency against base.
- **Cost-center allocation (reasoned):** cancelling a JE or PE that used a cost-center allocation may leave allocation-derived leaves unmirrored (`stages.py:69-72, 99-114`).
- **Period Closing Voucher (reasoned):** ERPNext's PCV on P&L accounts with a mandatory layer and no default is refused at stage C.

### M-17 · Medium · Reuse of the Financial Report Template engine is fragile (uncommitted code)

- **Private methods:** `financial_reporting/statements.py:83-95` calls private engine methods (`_initialize_context`, …).
- **Formula re-evaluation:** `_rounded_values` re-evaluates formulas with only abs/round/min/max. A template using `ceil(...)`, or dividing by a zero line, crashes the statement.
- **Template sync:** `layouts.sync_layouts` overwrites the shipped templates on every migrate, duplicating ERPNext's own insert-only sync, and calls `frappe.throw` on validation issues, which can block migrate.

### M-19 · Medium · Share counts are 32-bit integers

- **Where:** `share_capital_movement.number_of_shares` and `dilutive_potential_share.potential_shares` are `Int` (max 2,147,483,647).
- **Impact:** listed Iranian companies have 10¹⁰–10¹¹ shares, so EPS (Standard 30) can't be recorded for them.
- **Fix:** use Float, or an Int with a larger length.

### M-24 · Medium · Trial Balance gaps

- **No year-end option:** only the "account closing" kind can be excluded, not اختتامیه.
- **Double counting at Tafsili level:** a posting carrying two leaves of the same group in different layers is counted twice (`iranian_trial_balance.py:292-300`). The ledger refuses that case instead.

### M-3 · Medium · `frappe.datetime.obj_to_user` override is not compatible

- **Where:** `jalali.bundle.js:77-79` calls `date.getFullYear()`.
- **What breaks:** ERPNext passes strings (`crm_activities.html:130,176`), which breaks the Lead/Opportunity Activities tab, and passes nothing (`cheque_print_template.js:32`), which breaks the cheque print preview.

### M-21 · Medium · Fiscal-year sprawl (data/config)

- **Auto-created years:** ERPNext 16.52's daily `auto_create_fiscal_year` created "2025-2026" (global, duplicating Veresk's 1404-1405) and "2026-2027" today, and it will keep doing so.
- **Overlapping global years:** the company-less years 1398-1399 … 1403-1404 overlap the fund's own years.
- **Evidence:** the Error Log has 38 + 6 + 1 `FiscalYearError` entries and "fiscal year … is not of company" errors.
- Needs a decision (Q10).

### Upgrade regressions already patched in the working tree (uncommitted, not re-verified by me)

The P&L Margin `TypeError`, the Report View export `TypeError`, and the missing permission checks in the account-balance-timeline override were fixed by another session today. They exist only in uncommitted files (C-2).

---

## 8. Best-practice violations

| ID | Rank | Rule | Where / evidence | Fix |
|---|---|---|---|---|
| — | — | Edits to core apps instead of hooks | **None.** Mode bits only (§3.2). | `core.fileMode false` (Q14) |
| C-2 | Critical | Work kept out of version control | 66 uncommitted entries, including the package that the uncommitted `hooks.py` imports; 48 commits never pushed; concurrent sessions edit the same checkout; the commit procedure ("commit with plumbing on a temporary index") is a workaround for mixing owners' work | Step 0 of the plan |
| M-1 | Medium | Customizations that exist only in the DB or only as migrate side effects | No `fixtures` hook. 107 custom fields and ~30 property setters are created by 8 after_migrate functions, all with `module=NULL`, so they can't be exported and survive uninstall. `tafsili/schema.after_migrate` also creates the cheque and import fields, so a Tafsili failure skips them. Fresh and upgraded sites differ: the register is only switched on by the backfill patch, which fresh installs skip. Manual DB-only items: §3.4 (Budget options, Company list columns, 2 translations, 3 number cards). | One setup module with `module="Rah Parvaz"`, `after_install` parity, a patch to set `module` on existing rows |
| — | — | Logic in Server or Client Scripts | **None** (0 / 0). | — |
| — | — | SQL injection (string-formatted SQL) | **None found.** All 10 f-string SQL calls interpolate constants, `cint` values or validated fieldnames; values are parameterised. | Keep it that way; prefer `frappe.qb` for new code |
| M-6 | Medium | Whitelisted methods without proper permission checks | `tafsili/api.py:323-374`: `excel_import`, `opening_import` and `cheque_opening_import` read **any** File by `file_url` after only a Company read check (verified). Also: `bulk_cancel` needs only read; `bulk_retry` has no check; `opening_temporary_account` has no check; `get_leaf_labels` crosses companies; `register.backfill.number_existing_vouchers` numbers every company. | Per-record `check_permission`, File ownership check |
| H-10 | High | Raw queries that skip user permissions | `iranian_trial_balance.py:302-319`, `account_classification_review.py:172-189` and `financial_reporting/statements.gl_result` never apply `build_match_conditions("GL Entry")` (the ledger and ERPNext's engine do). | Add match conditions |
| M-8 | Medium | `ignore_permissions` / `get_all` for personal data | `party_identity/report.py:25,42,58`, `person_card/card.py:41,88,106` and `cheque/reports.py:41` read national codes and cheques of every party behind a doctype-level check. 39 `ignore_permissions` uses in non-test code. | `frappe.get_list` / `has_permission` |
| M-7 | Medium | Sensitive settings writable by too broad a role | Voucher Register Settings is writable by Accounts Manager, who can disable the register (leaving gaps) or set the changer role to "All". Tafsili Settings is writable by Accounts Manager, and saving it triggers DDL (M-12). | System Manager only, with a trail |
| M-11 | Medium | Manual `frappe.db.commit()` in the wrong place | `tafsili/refusals.py:22-29` commits inside an `after_rollback` callback, so Frappe drops the remaining rollback callbacks (cache invalidation, file cleanup). Commits inside request handlers: `accounting_import/vouchers.py:36-86`. DDL plus commit in `after_migrate`: `rial_capacity.py:63-66`. 18 commits in non-test code; the patch and bulk-job commits are justified. | Enqueue the log write; move the imports to jobs |
| M-12 | Medium | DDL from a form | `tafsili_settings.py:16-17`: ALTER TABLE on GL Entry and 7 child tables, synchronously, on save | Enqueued System Manager job |
| M-14 | Medium | Heavy synchronous work that should be enqueued | Nosa import (250 MB parse plus mass JE creation in a request; failure status lost on rollback, `service.py:41-49`); corrections up to 5,000 lines; opening imports; year-end steps; `reopen` and renumber loops; `number_existing_vouchers`; link-by-title | `frappe.enqueue` with progress |
| M-18 | Medium | N+1 queries, full scans, missing set-based SQL | Kol and Tafsili books load all GL since 1900 into Python for openings (`kol.py:23-40`, `tafsili.py:27-48`). The Trial Balance re-scans full history (3× at Tafsili level). The health check runs correlated full-GL subqueries. N+1 in `connection.similar_leaves`, `bulk.propose_pairs`, `preflight`, `health.party_vs_leaf`, `register.reopen/renumber`. `_skip_merge` disables GL row merging for every Tafsili row (GL bloat). | SQL aggregates, batching |
| — | — | Logic in the wrong hook / side effects in validate | `memorandum/accounts.py:57-67` throws in `on_update` and updates children with raw SQL. `financial_reporting.inheritance.propagate_classification` runs `db.set_value` per descendant, synchronously, with no version. `hooks.py:250-251` assigns `validate` with `=` and would overwrite another validate hook on those doctypes. | Move checks to validate; use set-based updates |
| M-2 | Medium | Monkeypatching where an extension point exists | Process-wide replacement of `financial_statements.set_gl_entries_by_account`, `apply_additional_conditions` (double-wrapped, two markers), `reportview.build_match_conditions` and `cash_flow.get_account_type_based_gl_data` (`standard_reports.py:192-285`, `document_kinds.py:152-167`). They depend on private pypika state and positional signatures. Two global JS prototype patches (`ControlLink.validate_link_and_fetch`, `QuickEntryForm.process_after_insert`), plus about 25 upstream JS objects patched by the localization layer. | One installer with one sentinel, signature tests, subclass or context var where possible |
| H-3 | High | Overriding a class where a lighter hook would do / blast radius | The `Report` class extension imports ~10 adapter modules (and ERPNext engine internals) for **every** report before checking the name. An import error breaks every Script Report on the site. | Lazy dotted-path map, fall back to `super()` |
| H-13 | High | Schema changes in migrate hooks | `rial_capacity` runs ALTER TABLE on GL Entry (rebuilds and locks the table) in every migrate, uses MariaDB-only `information_schema.column_type`, throws on unexpected definitions (which can block migrate), and still leaves Payment Ledger Entry, Account Closing Balance and invoice/PE amounts at 21,9. A year-end PCV for the fund (yearly income ≈ 7.3×10¹² Rial) would overflow Account Closing Balance (reasoned). | Property Setters plus normal schema sync for every monetary ledger column; warn instead of throwing |
| H-14 | High | Hard-coded companies, paths and destructive helpers in the package | `accounting_import/fund_sql.py:36-40` (company name, abbreviation, site, website, extract path, SHA) and its `delete_previous()` raw-deletes GL, Payment Ledger Entry, JEs and Versions of a company. `legacy_cleanup.delete()` deletes the Veresk company. `veresk_statement_categories.py` assigns one company's categories. `memorandum/migration.py:31` and patch `reclassify_imported_documents` import company-specific mappings. `backfill.py:69,90` hard-code the owner "Administrator". | Move out of the package; generic config instead |
| L-6 | Low | Non-idempotent or edited patches | All patches are guarded and idempotent. But `reclassify_imported_documents` was **edited after it ran**, so the new mapping never applies on this site. `remove_old_memorandum_model` left 4 orphan Property Setters. `migrate_tafsili_to_layers` used `frappe.db.delete("DocType")`, leaving DocField and DocPerm orphans (reasoned). | Never edit executed patches; add a new one |
| L-4 | Low | Missing `_()`, inconsistent errors | Hard-coded Persian strings outside `_()` in `ledger_reports/account.py`, `journal.py`, `kol.py`, `columns.py`, `financial_reporting/statements.py`, `eps.py`, `memorandum_ledger.py`, `jalali.bundle.js`, `ledger_columns.js`, `calendar.py`. Some modules use English with `_()`, others raw Persian. `fa.csv` row 323 is malformed (unquoted comma), two rows give conflicting translations for "Source Voucher Line Key", and the legacy CSV format is used (v16 apps ship `locale/fa.po`). | Wrap in `_()`; move to `.po` |
| L-1, L-2 | Low | Leftover debug code, commented-out blocks, unused files and imports | See §9. No `console.log`; 3 `print()` calls in `fund_sql.py`; duplicate commented "Extend DocType Class" block in `hooks.py:293-299`; `.pyc` files of probe scripts (`_probe*`, `dbg_*`, `mk_user`, `rm_user`, `run_patch`) under `tafsili/__pycache__` show live-site experimentation | Delete |
| H-15 | High | Tests | 62 `test_*.py` files with 12.8k lines, but only 2 contain a TestCase class (both empty), so `bench run-tests --app rahparvaz` runs **nothing** meaningful. The rest are `bench execute …run_all` scripts against the live site. Some commit persistent data (`sample_data.create()`, `sample_v2.build()`, `test_entries.create()`, `test_search.benchmark()` inserts 100k leaves and runs OPTIMIZE). Some write outside savepoints: `test_document_kinds.check_patch_is_idempotent` re-runs the real patch; `test_standard_reports.check_cash_flow_filters_reach_account_types` submits JEs, despite its "(rolled back)" docstring. They create `zz.*@example.com` users inside savepoints, which leaves 58 `create_contact` "User not found" errors in the Error Log (the latest today). `test_ledgers.py` asserts real fiscal-year and company names. | Real IntegrationTestCase tests on a test site |
| L-9 | Low | Tooling | `.pre-commit-config.yaml`, `pyproject.toml` (ruff) and `.eslintrc` exist (v16 boilerplate), but **pre-commit isn't installed** and the code isn't ruff-formatted. No `.gitattributes`: theme files are CRLF, contradicting `.editorconfig` (LF). An npm `package-lock.json` sits on a yarn bench; `package.json` has no test scripts; there are no JS tests for the riskiest files (`jalali.bundle.js`, `persian_digits.js`). | Step 1 of the plan |
| M-5 | Medium | Assets | 8 CSS (~73 KB) and 10 JS (~96 KB) files load raw and unminified on every desk page, the digits also on every website page. Manual `?v=` cache busters are already stale (6 files changed today with old versions). Report-only code is global. | One hashed bundle per type; report JS in report files |

---

## 9. Code quality

**Duplication across sessions**
- **Persian/Arabic digit conversion: 9 implementations.**
  - Python: `localization/calendar.py`, `localization/display_digits.py`, `party_identity/checks.py`, `tafsili/text.py`, `financial_reporting/statements.py` (×2 inline).
  - JS: `jalali.bundle.js`, `persian_digits.js`, `performance_statements.js`, `iranian_statement_of_financial_position.js`.
  - In addition, the CSS font mechanism and the JS value mechanism both show Persian digits in inputs.
- **Savepoint pattern:** `tafsili/safety.run_in_savepoint` exists, but at least 8 hand-rolled copies remain (`account_tools`, `opening`, `excel`, `cheque/opening`, `accounting_import/*`, both migrations, the test helper `_isolated`).
- **"Kol" (group account) derivation: 5 places.** Trial Balance `leaf_to_kol`, `account_classification_review.kol_rows`, `statements._account_rows`, `presentation.add_account_values`, `inheritance`.
- **Voucher layout knowledge** (header prefixes and row account fields per voucher type): 6 places (`settings.HEADER_COLUMN_DOCTYPES`, `posting.ROW_ACCOUNTS`, `stages.voucher_rows`, `correction.INVOICES`, three subclasses, per-voucher JS). `tafsili_purchase_invoice.js` is a near-copy of `tafsili_sales_invoice.js`.
- **Master doctype list for Tafsili: 4 places** (`hooks.py`, `registry.py`, `tafsili_masters.js:13-16`, `type_templates.SHIPPED`), which is one cause of M-13.
- **Other repeats:**
  - party title maps (3);
  - open-cheque status lists (4);
  - "same national code" lookup (2);
  - the balance-equality check (2);
  - the Kol and Tafsili opening loops (copy-paste);
  - two P&L paths (the stock P&L Jalali adapter and `financial_reporting`);
  - ledger opening logic re-implemented in the Trial Balance.
- **Import generations:**
  - Veresk: `import_veresk` → Nosa batch → `veresk_rial_rescale` → `legacy_cleanup`.
  - Fund: `fund_excel` → `fund_sql`.

**Naming and structure**
- All 40 DocTypes sit in one module, "Rah Parvaz", next to an empty "Accounting" module.
- Python packages are by feature, which is good, but setup is scattered across 8 `after_migrate` functions with cross-calls.
- One-off scripts sit beside product code (`accounting_import`, `ledger_reports/acceptance.py`).
- Test generators sit in production modules (`party_identity/checks.make_national_code`).
- `tafsili/types.py` was once a stdlib-shadowing module (lesson recorded in memory).

**Dead code** (verified unused by grep, or one-shot):
- `memorandum/migration.py` (whole module) and `posting.TAFSILI_COLUMNS`, `posting.balance`, `posting.rebuild_all` (tests only).
- `register/status.status_of`, `assert_status`, `STATUSES`.
- `cheque/reports.py:14-15`; `year_end/__init__.STEPS`.
- `tafsili/validation.py` (3 of 4 functions).
- `sales_invoice.py:23-42` and `purchase_invoice.py:18-33` (`posting_rows`, `_HeaderRow`).
- `layers.validate_row`, `utils.natural_layer_sort`.
- `bulk.LINK` and the unusable "Link pairs" Bulk Run kind (raises `KeyError`).
- `registry.master_info(row=…)` path.
- The Memorandum Ledger Entry `memorandum_posting` flag guard.
- `financial_reporting.inheritance.classification_source` (whitelisted, no caller).
- `accounting_import/rial_precision.py`; `ledger_reports/acceptance.py`.
- Three whitelisted methods with no UI caller (`bulk_start_disconnect`, `account_below`, `connection_remove`).
- `window.rahparvaz.calendar`, `rahparvazReportTables.rtlContent` / `prepareColumns`.
- `test_native_flows2.py`.

**Files in the wrong place**
- `reports/` and `research_notes/` (research output with real totals) and `docs/*.docx` (real fund reconciliation) belong outside the app repo.
- `scripts/extract_fund_sql.py` and `accounting_import/fund_sql.py` belong in a migrations repo.

---

## 10. Security and performance risks, ranked

| # | Rank | Risk | Ref |
|---|---|---|---|
| 1 | Critical | Loss of most of the work: uncommitted or unpushed code, with concurrent editors on one checkout | C-2 |
| 2 | High | No backups running; only same-disk manual backups | H-16 |
| 3 | High | GL data exposure to restricted users through the Iranian Trial Balance, classification review and statements | H-10 |
| 4 | High | Integrity: a submitted cheque's status and history can be edited by Accounts User | H-12 |
| 5 | High | Destructive company-deleting scripts importable with `bench execute` | H-14 |
| 6 | High | Posting failures under concurrency (snapshot isolation plus the gapless counter); all posting per company serialised | H-6 |
| 7 | High | Site-wide report outage from a single adapter import error | H-3 |
| 8 | Medium | Private-file read through the xlsx import endpoints | M-6 |
| 9 | Medium | PII (national codes) readable without record-level permission | M-8 |
| 10 | Medium | Accounts Manager can disable the register or hand the changer role to "All"; Closing Entry types open to everyone and hidden from flow statements | M-7, M-9 |
| 11 | Medium | Production settings: `allow_error_traceback=1` (stack traces to users), `enable_mcp=1`, 170-hour sessions, `developer_mode=1` | M-20 |
| 12 | Medium | DDL from a settings form and in every migrate (table locks on GL Entry) | M-12, H-13 |
| 13 | Medium | Heavy synchronous work (imports, corrections, year-end) → request timeouts, lost failure state | M-14 |
| 14 | Medium | Full-history scans in the Kol/Tafsili ledgers and the Trial Balance; N+1 queries; GL bloat from disabled merging | M-18 |
| 15 | Medium | ~170 KB of unbundled JS/CSS and a body-wide MutationObserver on every desk **and website** page | M-4, M-5 |
| 16 | Low | MariaDB-only features (FULLTEXT, `information_schema` checks) | L-11 |

No `allow_guest` endpoints exist, no secrets are committed, and no SQL injection was found.

---

## 11. Target structure

**Apps**
- **One custom app: `rahparvaz`.** Remove `iranian_erpnext` (pending Q2). No second app is needed: the features are tightly coupled (Tafsili ↔ register ↔ memorandum ↔ reports).
- If the HR/payroll work starts later, it can be a separate module of the same app, or a second app `rahparvaz_hr` depending on `rahparvaz` (decide then).

**Inside `rahparvaz`** (Python packages; DocTypes stay in module "Rah Parvaz" to avoid moving 40 DocTypes between modules for no user benefit)

```
rahparvaz/
  hooks.py                 # thin: points to setup/, events, overrides; no logic in loops
  setup/                   # NEW: single source of schema and settings
    custom_fields.py       # every custom field, module="Rah Parvaz"
    property_setters.py    # every property setter
    install.py             # after_install == after_migrate parity (register default per Q5)
    accounting_schema.py   # rial capacity for ALL ledger amount columns (from accounting_import)
  localization/            # jalali/, digits/ (ONE converter, py), exports, prints, adapters (lazy)
  tafsili/  memorandum/  register/  cheque/  year_end/  party_identity/  person_card/
  accounting/              # document_kinds (+ the one patch installer for financial_statements)
  ledger_reports/  financial_reporting/
  data_import/             # generic importers only (Nosa XML if kept, Excel openings)
  public/
    js/rahparvaz.bundle.js      # one desk bundle (imports jalali, digits, tables, tafsili entry, register)
    css/rahparvaz.bundle.css
    js/themes.bundle.js, css/themes.bundle.css   # only if themes are kept (Q6)
  locale/fa.po             # replaces translations/fa.csv
  tests/  (or test_*.py per package)   # IntegrationTestCase / UnitTestCase only
  patches/v1_0, v1_1/      # new cleanup patches (idempotent)
migrations/ (outside the package, or a separate repo)   # fund_sql, extract_fund_sql, veresk categories, legacy_cleanup
```

**Database customizations**
- Generated in code, with `module="Rah Parvaz"` set:
  - the custom fields, because the number of Tafsili layer columns is dynamic;
  - the property setters.
- No Client or Server Scripts, now or later.
- Manual site preferences (Company list columns, Budget options) stay as site data unless you want them shipped (Q in §6).
- `fixtures` only for records that must ship and aren't code-generated: e.g. Tafsili Types (currently inserted by code, which is fine), and Account Categories (already shipped as JSON).

**Tests and tooling**
- `bench run-tests --app rahparvaz` on a dedicated test site, using synthetic companies created per test class.
- Node tests for the JS converters and the date parser.
- pre-commit with ruff, eslint and prettier; `.gitattributes` (LF).

**Deployment**
- A production profile, to be written in Phase 5: nginx and supervisor (or the frappe_docker production compose), `developer_mode=0`, `allow_error_traceback=0`, working scheduled backups.

---

## 12. Proposed refactor plan

Ordered for safety. Each step is one or more small commits, followed by `bench migrate`, `bench build --app rahparvaz` and the tests, plus a check of the Error Log and the browser console.

- **Risk:** L / M / H.
- **Patch:** whether a migration patch is needed.
- **Approval:** whether the step needs a decision from §13 or your sign-off on data changes.

| Step | What | Risk | Patch | Approval |
|---|---|---|---|---|
| **0. Secure the work** | Agree the base (Q1). Create `refactor/base` from `183f7ea`. Commit the uncommitted work in coherent commits (financial reporting + hooks + fa.csv; desk themes; upgrade fixes; staged deletion of `fund_excel.py`), **excluding** `fund_sql.py`, `reports/`, `research_notes/` and `.docx` (Q11). Push all branches to GitLab. Ask other sessions to stop editing the main checkout during the refactor. Restore the 6-hourly backups (start cron in the container, or a host-side job). Delete the superseded branch `feat/desk-themes`. | L | no | **yes** (Q1, Q11) |
| **1. Repo hygiene** (no behaviour change) | `.gitattributes` (LF); remove `.pyc`-only and empty folders; install pre-commit; `ruff format` and eslint/prettier as **separate** mechanical commits; wire `tests/*.cjs` into `package.json`. | L | no | — |
| **2. Move one-off code out** *(done)* | Move `fund_sql.py`, `extract_fund_sql.py`, `veresk_statement_categories.py` and `legacy_cleanup.py` to `data-migrations/` outside the package. *(Corrected: `rial_precision.py` moves to step 9, `acceptance.py` to step 12, and `convert.py` stays as the importers' rule builder.)* | L | no | yes (H-14) |
| **3. Critical/High correctness fixes**, each with a regression test | C-1 (financial position exclusion), H-1 (date parser), H-2 (separators), H-4 (picker shim), M-3 (`obj_to_user`), H-11 (Trial Balance fiscal year), M-24 (Tafsili-level double count, TB year-end option). | M | no | bug fixes, behaviour as intended |
| **4. Security fixes** | H-10 (match conditions), H-12 (cheque `allow_on_submit`), M-6 (File permission), M-7 (settings permissions), M-8 (`get_list` for PII), whitelisted method checks, M-9 (restrict the closing types). | L–M | no (DocType JSON changes sync on migrate) | — |
| **5. Report layer robustness** | H-3 (lazy adapter map with fallback), M-2 (single patch installer, one sentinel, upstream-signature tests), M-17 (use ERPNext `FORMULA_FUNCTIONS`, stop overwriting templates). Drop the non-accounting adapters if Q8 says so. | M | no | Q8 |
| **6. Register** | H-5 (guard scope plus exemptions for internal flows; refuse postings into Final years; set an Accounting Period on Final), H-6 (counter redesign per Q5), M-10 (number memorandum-only JEs; PCV check), M-7 (`number_existing_vouchers` permissions and lock). | **H** | possibly (if the numbering model changes) | **yes** (Q5) |
| **7. Tafsili fixes** | H-8 (after-submit recompute for SI/PI/PE), H-9 (row-keyed corrections), M-11 (enqueue the refusal log), M-12 (layer DDL as a job), M-13 (generic master lifecycle handler; one master list built from the server), M-16 (foreign-currency guards). | M | maybe (correction line keys) | — |
| **8. Cheque and year-end** | M-15 (locks, currency, linked-voucher cancel guard); H-7 per Q4 (redesign or restrict). | M–H | maybe | **yes** (Q4) |
| **9. Schema as code** | One `setup/` module with every custom field and property setter, `module="Rah Parvaz"`; `after_install` parity; H-13 rial capacity for every ledger amount column through property setters (no raw ALTER); import fields created by the importer; L-5 (report interactivity via JSON). A patch sets `module` on the existing 107 + 30 rows. | M | **yes** (idempotent: update `module` where `fieldname in (…)`) | yes (data) |
| **10. Database cleanup** (done 2027-01-01) | Drop the 5 orphan tables; delete the 4 orphan Property Setters; delete the "Detail Account" Translation and move «Accounts Setup» into `fa.csv`/`fa.po`; ~~remove `source_amount_scale`~~ (kept, see §6); remove the `tafsili_rules_section` anchor (re-anchor the layer tables first); remove the "Accounting" Module Def; per Q3/§6, the private Number Cards. | M | **yes** (idempotent, `exists`-guarded) | **yes** (data) |
| **11. Dead code removal** | The list in §9. Executed patch modules stay (the Patch Log references them), but their helper modules shrink to what the patch needs. | L | no | yes (deletions) |
| **12. Real tests** | Convert the `run_all` scripts into IntegrationTestCase classes (synthetic companies, no live-company assumptions, no commits). Keep the live reconciliation checks as an explicit, read-only `bench execute` acceptance tool. Add tests for every Critical/High fix. Decide the persistent test companies (Q3). | M | no | Q3 |
| **13. Assets and digits** | One hashed desk bundle (and an optional themes bundle); report-only JS moved into the reports; per Q7, font-only digit display (drop the value rewriting); check RTL CSS flipping. | M | no | Q6, Q7 |
| **14. Performance** | SQL openings for the Kol/Tafsili books; Trial Balance using Account Closing Balance where possible; enqueue imports, corrections, year-end and renumbering; fix the N+1 queries; reconsider `_skip_merge`. | M | no | — |
| **15. i18n** | `_()` everywhere; migrate `fa.csv` to `locale/fa.po`; fix row 323 and the duplicates. | L | no | — |
| **16. Config for production** | Per Q10/Q14: `allow_error_traceback=0`, MCP, session expiry, `developer_mode=0` in production; fiscal-year cleanup and the auto-create decision; a production deployment profile. | L–M | data fix for fiscal years (manual or patch) | **yes** |
| **17. Verify and report** | A fresh site with `rahparvaz` reproduces every approved customization (diff of Custom Field / Property Setter / Report / Print Format against `rahparvaz.localhost`); final `AUDIT.md` update and README. | L | no | — |

**Already applied in the working tree today, to be committed in step 0:** the upgrade fixes for P&L Margin, Report View export and account-balance-timeline permissions.

---

## 13. Questions for you

These are only the questions the code and data can't answer.

1. **Base and concurrency.** The running code is `codex/iranian-ledger-reports` plus 66 uncommitted changes, and another session was editing it today. Shall I branch from `183f7ea` and first commit the uncommitted work as it is? Which of those changes are yours versus other sessions' work-in-progress (the financial reporting package, desk themes, today's upgrade fixes)? Can the other sessions pause on this checkout during the refactor?
2. **Unused site and app.** May I (after a backup) drop `sandogh.localhost`, uninstall and remove `iranian_erpnext`, and delete `archived/`?
3. **Test companies.** شرکت آزمایشی صندوق and شرکت آزمایشی بین‌شرکتی صندوق (with their vouchers, now register-numbered) live in the development database. Should tests move to a separate test site and these companies be deleted, or are they kept as demo data?
4. **Year-end close.** Should اختتامیه/افتتاحیه be real posted vouchers (which conflict with ERPNext's stock, AR/AP and PCV logic and need restrictions), generated presentation documents, or ERPNext's Period Closing Voucher plus an Iranian print?
5. **Voucher numbering.** Is it acceptable that the official number appears a moment after posting (an asynchronous, gapless job)? The alternative is that all posting in a company is serialised. And should fresh installs have the register **on** by default?
6. **Desk themes.** Keep them (≈66 KB of CSS on every page; they need upkeep on each Frappe release; the sidebar is already broken by 16.53) or drop them?
7. **Persian digits.** May I switch to font-only display, so inputs and screens show Persian digits while stored and copied values stay Latin, removing the JS value rewriting behind H-2 and M-4?
8. **Non-accounting Jalali adapters** (sales/purchase/stock analytics, production, manufacturing summaries, issue analytics, fixed asset register, forecasting): keep them, or drop them until those modules are actually used?
9. **Nosa XML importer.** Is it a product tool for onboarding more companies (then it gets generalised), or a finished one-off for Veresk (then it moves out with the other migration scripts)?
10. **Fiscal years and production settings.** May I delete or relink the auto-created "2025-2026" and "2026-2027" and stop ERPNext's auto-creation? Are the company-less years 1398–1403 meant for Veresk only? For production: turn off `allow_error_traceback` and MCP, and shorten the 170-hour session?
11. **Research and reconciliation files.** `reports/`, `research_notes/` and `docs/sandogh_statement_reconciliation_1404.docx` contain real company figures. Keep them in the repo, move them elsewhere, or delete them?
12. **Economic code.** Should `ir_economic_code` replace or mirror ERPNext's `tax_id` on Customer and Supplier, so there is one source?
13. **Account display.** With the abbreviation hidden, links show only the account name, which is ambiguous across companies. Should the title be "number – name"?
14. **Official-app checkouts.** May I set `git config core.fileMode false` in frappe, erpnext and hrms to silence the 37 false "modified" files?
15. **Fiscal years (H-18, added in step 3).** May I correct the four Jalali-misaligned fiscal years (as short years) and re-file the affected GL rows and voucher-register entries with a patch? Should ERPNext's automatic creation of Gregorian-length fiscal years be switched off in favour of creating Jalali years?
16. **Mode of Payment (M-25, added in step 3).** May I remove the three Mode of Payment Account rows that name deleted companies or accounts?

---

## Appendix A — finding index

| ID | Rank | Area | One line |
|---|---|---|---|
| C-1 | Critical | Statements | The Iranian Statement of Financial Position double-counts history when closing docs are excluded (default) |
| C-2 | Critical | Process | Running code uncommitted and unpushed; concurrent editors |
| H-1 | High | Jalali | ISO Gregorian dates parsed as Jalali |
| H-2 | High | Digits | `٬` `٫` truncate pasted amounts |
| H-3 | High | Reports | The Report extension imports all adapters for every report; adapters copy upstream internals |
| H-4 | High | Jalali | `make_picker` replacement breaks HRMS dialogs |
| H-5 | High | Register | "*" after-submit guard blocks ERPNext internal saves; Final doesn't block postings |
| H-6 | High | Register | Gapless counter fails or serialises under snapshot isolation |
| H-7 | High | Year-end | Real closing vouchers conflict with stock, AR/AP and PCV |
| H-8 | High | Tafsili | Stale Tafsili after after-submit edit and repost (SI/PI/PE) |
| H-9 | High | Tafsili | Correction cancel corrupts rows; irreversible after repost |
| H-10 | High | Security | Trial Balance and classification queries skip GL user permissions |
| H-11 | High | Trial Balance | Accepts another company's fiscal year |
| H-12 | High | Cheque | Status and history editable after submit |
| H-13 | High | Schema | `rial_capacity`: partial widening, DDL in migrate, can block migrate |
| H-14 | High | Import | Company-specific destructive scripts in the package |
| H-15 | High | Tests | Live-DB scripts instead of tests; persistent test data; Error Log noise |
| H-16 | High | Infra | Backups not running (no cron) |
| H-17 | High | Classification | Company creation with ERPNext's Standard chart refused by the category check (found and fixed in step 3) |
| H-18 | High | Data | Four fiscal years a day off the Jalali calendar; two years' opening documents filed under the previous year (found in step 3) |
| M-25 | Medium | Data | Stale Mode of Payment rows (deleted companies or accounts) block creating companies (found in step 3) |
| M-1 | Medium | Schema | No fixtures or module on custom fields; setup scattered; fresh ≠ upgraded |
| M-2 | Medium | Reports | Uncoordinated monkeypatches of ERPNext/Frappe |
| M-3 | Medium | Jalali | `obj_to_user` override breaks CRM activities and cheque print preview |
| M-4 | Medium | Digits | Value rewriting: Link mismatch, Persian digits in clipboard, observer cost |
| M-5 | Medium | Assets | 18 unbundled global files; stale cache busters; themes partly broken |
| M-6 | Medium | Security | Any private xlsx readable through import endpoints |
| M-7 | Medium | Register | Settings writable by Accounts Manager; `number_existing_vouchers` unchecked |
| M-8 | Medium | Security | PII reads ignore record permissions |
| M-9 | Medium | Kinds | Closing types usable by anyone and hidden from flow statements |
| M-10 | Medium | Memorandum | Memorandum-only JEs: no number, no PCV check, no reversal, 4-layer cap |
| M-11 | Medium | Tafsili | Refusal log commits inside a rollback callback |
| M-12 | Medium | Tafsili | DDL from the settings form |
| M-13 | Medium | Tafsili | Master lifecycle hooks only on 12 doctypes; list duplicated |
| M-14 | Medium | Perf | Heavy synchronous work in requests |
| M-15 | Medium | Cheque | No lock, wrong in foreign currency, linked vouchers cancellable |
| M-16 | Medium | Tafsili | Foreign-currency opening; allocation mirror; PCV |
| M-17 | Medium | Statements | Private engine API; formula functions; template overwrite |
| M-18 | Medium | Perf | Full-history scans; N+1; GL merge disabled |
| M-19 | Medium | EPS | Share counts are int(11) |
| M-20 | Medium | Config | Production-unsafe System Settings / developer mode |
| M-21 | Medium | Data | Fiscal-year sprawl from ERPNext auto-create and overlapping global years |
| M-22 | Medium | UX | Account title shows name only (ambiguous) |
| M-23 | Medium | UX | No workspace or navigation to any rahparvaz report or DocType (`/app/rah-parvaz` 404) |
| M-24 | Medium | Trial Balance | No year-end exclusion; Tafsili-level double count |
| L-1 | Low | Quality | Dead code (§9) |
| L-2 | Low | Quality | Empty and `.pyc`-only folders, stale `__pycache__` of probe scripts |
| L-3 | Low | DB | Orphan tables, orphan Property Setters, stale Translation, Number Cards, leftover fields |
| L-4 | Low | i18n | Missing `_()`; `fa.csv` defects; CSV vs `.po` |
| L-5 | Low | Reports | `keep_reports_interactive` overrides admin settings on standard reports |
| L-6 | Low | Patches | Patch edited after run; patches import company mappings |
| L-7 | Low | Hooks | `validate =` overwrite; duplicate commented blocks |
| L-8 | Low | Misc | Year End Step amount is Long Int; `float()` in amount-in-words; digit stripping in registration number; hardcoded "Rial" |
| L-9 | Low | Tooling | pre-commit not installed; no `.gitattributes`; CRLF/mode noise; npm lock |
| L-10 | Low | Quality | Duplication (9 digit converters, savepoints, Kol ×5, master list ×4, …) |
| L-11 | Low | Portability | MariaDB-only FULLTEXT and `information_schema` checks |
| L-12 | Low | Ops | Error Log noise (74 maintenance-mode scheduler errors from the failed update, 36 deadlocks on tabUser, 58 test-user errors) |
| L-13 | Low | Identity | `ir_economic_code` duplicates `tax_id` |
| L-14 | Low | Reports | A single-period adapted statement draws a one-point line chart; Frappe Charts logs SVG errors (step 5) |
| L-15 | Low | Register | The print of a cancelled voucher showed an empty table (step 6, fixed) |
| L-16 | Low | Register | The backfill stamped entries with the database's UTC clock, not the site's time (step 6, fixed for later runs) |
| L-17 | Low | Year end | An earlier open year stops the closing at its second step with an unclear message; the preview doesn't warn (fixed in step 8) |
| L-18 | Low | Year end | A ledger row without a cost center could not be closed: ERPNext gives the closing row the default (fixed in step 8) |
| L-19 | Low | Chart of accounts | HRMS adds an unnumbered «Expense Claims» ledger to every company's chart on save (found after step 9; fixed in the data of the four companies on 2026-11-24) |
| L-20 | Low | Schema | On a fresh site the Tafsili layer tables on Account are placed after a field that doesn't exist (hidden, for step 10) |
| L-21 | Medium | Operations | Every backup deleted those older than 23 hours, and the automatic backups stopped with each container restart (fixed on 2026-12-08 in the local setup) |
| L-22 | Low | Operations | The Accounts dashboard's bank balance chart logs its "choose a bank account" message to the Error Log on each load for a company without a default bank account (the Fund) |
| L-23 | Low | Operations | Person Card logs its "choose a person" message to the Error Log each time it runs without a person, since Frappe logs every exception a report raises (fixed on 2026-12-15 in `3d643f6`) |
| L-24 | Low | Operations | HR app: the pay-item search of a Personnel Order logs an error each time when the company has no submitted Payroll Policy (fixed on 2026-12-26 in `iranian_erpnext_hr` `8fb9efd`) |
| L-25 | Low | Operations | HR app: a loan request that has gone over the limit, or whose type was disabled, can't be rejected with the «رد» button (fixed on 2026-12-26 in `iranian_erpnext_hr` `7adcfbd`) |

---

## Appendix B — evidence queries

All queries were read-only SELECTs, run through `frappe.connect()` from scripts piped into the container; nothing was written. The scripts are `inv.py`, `usage.py`, `tb.py`, `orph.py`, `var.py` and `dbl.py` in the session scratchpad.

- **Inventory:**
  - Custom Field, Property Setter, Client/Server Script, DocType `custom=1`, DocTypes of non-official modules, Module Def, Custom DocPerm, Custom Role, Role, Workflow*, Print Format, Letter Head, Report, Notification, Webhook, Assignment Rule, Auto Repeat, Workspace (+ Sidebar, Desktop Icon), Dashboard, Dashboard Chart, Number Card, Web Form, Web Page, Translation, Custom HTML Block, Document Naming Rule, Scheduled Job Type, Form Tour, User Type, Kanban Board, List View Settings, User Permission, Email Account (no secrets), Social Login Key, OAuth Client, Data Import.
  - Settings singles: System, Accounts, Stock, Selling, Buying, Global Defaults, HR, Payroll, Website, Print, Navbar, Manufacturing, Projects, CRM, Support, Delivery, Tafsili, Voucher Register, Cheque, Domain, Portal, Log.
- **Usage:**
  - counts and dates per custom DocType and per customized standard DocType;
  - GL and JE by company, voucher type and docstatus;
  - fill counts for every non-layout Custom Field;
  - Route History by route (2,693 rows, 2026-08-24 → today, 1 user);
  - Error Log by method and by last traceback line (320 rows since 2026-10-13);
  - Scheduled Job Log by job and status (all Complete apart from the maintenance-mode period);
  - Version by doctype and owner;
  - Activity and Access Log;
  - Deleted Document by doctype (with the names of deleted DocTypes, Reports and Print Formats);
  - Prepared Report; Patch Log; Installed Application;
  - orphan `tab*` tables; Property Setters and Custom Fields on missing DocTypes;
  - report roles and DocPerms of custom DocTypes;
  - Tafsili, register, memorandum, cheque, year-end and financial-reporting records by company;
  - `@@innodb_snapshot_isolation`;
  - balance-sheet totals with and without closing documents (C-1).
- **Git:**
  - `git status`, `git diff --summary` and `--ignore-cr-at-eol` in each official app;
  - `git log --all`, branch ahead/behind counts, and path history for removed models in rahparvaz.
