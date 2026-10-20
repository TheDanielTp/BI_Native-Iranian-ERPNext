# Tafsili implementation log

One section per delivered slice of `tafsili_roadmap.md`: what was built, how it was tested (with the
test data in the test company «شرکت آزمایشی صندوق»), and how the result compares with standard Iranian
practice (how the widely used Iranian accounting packages behave, from the accountants' point of view,
and the standard vocabulary: کل، معین، تفصیلی، گروه تفصیلی). The comparison is from domain knowledge, not
from a vendor manual. Findings that change the design go back into
`tafsili_design_v2.md`.

How to run everything: `scratchpad/run_suite.sh` lists the 13 checks; each is a
`bench --site rahparvaz.localhost execute <dotted.function>`; run them one after the other, never in
parallel with another database probe.

---

## A1 — Schema v2 and migration (2026-10-20)

### Built

* **Tafsili Type** (global template, shipped types in the site language: عمومی، اشخاص، پرسنل، مرکز هزینه،
  پروژه، حساب بانکی، کالا، انبار، دارایی، دپارتمان; a shipped type cannot be deleted, its key cannot change).
* **Tafsili Group**: `tafsili_type`, `masters` (rows `Tafsili Group Master`), `code_mode`, `code_start`,
  `code_width`; the old `master_doctype` is gone (a value it held becomes a master row). A new group copies
  its type's masters; the default box is ticked for a doctype that has no default group in the company yet;
  a second default is refused with the name of the group that holds it; disabling a group clears its
  default boxes.
* **Tafsili Leaf**: code optional (Auto number groups allocate the next number after the group's highest,
  Manual groups require it), hidden `code_number`, random names for new leaves, retry with the next number
  when the unique key refuses the allocated one (no locks, no messages), references carry their group and
  must be of a master type the group is set up for (and of the leaf's company, and eligible: a group cost
  center cannot be connected). Accounts User may create and edit leaves (no delete).
* **Account Tafsili Layer**: `default_leaf`, `if_master_has_no_leaf`, `auto_fill_single`; the default leaf is
  validated and counted as "in use" (it cannot be disabled underneath the setup).
* **A disabled group** makes its leaves unusable for new postings and drops them from the search.
* **Constraints in `on_doctype_update`** (unique group code per company; unique `(group, code_number)`;
  unique reference per group; the derivation index; unique default key), guarded by a `pre_model_sync` patch
  that scans for duplicates (including "01" against "1") and stops the migration with the list.
* **The automatic marker** `tafsili_auto` (JE rows, invoice item rows, tax rows, memorandum rows, and
  `receivable_/payable_tafsili_auto` on the invoices); copyable on rows, not on headers.
* `post_model_sync` patch `upgrade_tafsili_schema` (idempotent): shipped types, every existing group becomes
  General with Auto number, `code_number` for the 1,446 existing leaves, reference groups, both stale columns
  dropped.

### Tested

* `test_schema_v2.run_all` (new, 7 checks): types, groups and defaults, auto-numbering
  (start, width, continuation after a typed code, leading zeros, 15 digits, the collision retry), the
  database refusing duplicates itself (raw inserts), references, default-leaf rules, the migration facts and
  the patch run twice.
* The earlier 12 suites stay green (see the run at the end of the slice).
* `sample_v2.verify` builds persistent groups in the test company (persons from 1001, cost centers 0001…,
  banks 001…, a manual group with typed codes 0100/0200/30) and a legacy group of the imported data continues
  from its highest code.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| A Tafsili account is quoted by group code and its own code (e.g. 1001/0005). | Displayed `group/leaf`; codes are text, so leading zeros survive. |
| New accounts get the next free code in their group; the user may type another. | Same; the next number follows the group's highest, never reuses a gap. |
| Codes in a group are unique, and `01` and `1` are not two accounts. | Unique key on the numeric code; message names the rule. |
| Common types: اشخاص، مراکز هزینه، پروژه، بانک. | Shipped as templates; the company edits or ignores them. Nothing is forced on an account. |
| A deactivated group or account takes no new vouchers but keeps its history. | Same. |
| Some systems let a Tafsili group have sub-groups (گروه‌بندی چندسطحی). | Not modelled: one level. Noted as an open observation, not needed for the standard. |
| Systems cap code length per group. | `code_width` pads; 15 digits maximum. |


---

## A2 — The completion engine (2026-10-20)

### Built

* `tafsili/completion.py`: the algorithm of design 4.2 as one pure function over a `Directory` (groups,
  leaves, connections, the account's bank account). `DbDirectory` answers from the database with a per-request
  cache that the leaf, group and layer saves clear; the model's in-memory world answers the unit tests. Resolvers:
  the four party doctypes (by `party_type`), Cost Center, Project, and Bank Account (strong from the voucher,
  weak from the account's single company Bank Account). Any other connectable doctype is never derived (yet).
* Per layer: typed value kept unless it contradicts a strong source of a "Fill and check" group (the typed leaf
  belongs to another master of the same doctype, or the group already has another leaf for this master); the
  first candidate the layer allows; when a master resolved but has no usable leaf the layer setting decides
  (refuse by default for a mandatory layer / use the default leaf / leave empty); with no master, the default
  leaf, then the only possible leaf of a mandatory layer whose groups are all manual (`auto_fill_single`).
* Stage handling: a value in a layer the account lacks is refused at stage A and dropped at stage C; an
  allocated cost center defers the layer at stage A; a repost with unchanged keys keeps a stored automatic leaf;
  `carry` for stage B; the `tafsili_auto` bit helpers.
* `Layer` now carries `default_leaf`, `if_no_leaf`, `auto_single`; `describe()` (what the entry screens are told)
  uses the same fill rule as the server (a connected group is never auto-filled by the screen).
* The account layer editor: default Tafsili account per layer, "if the master has no Tafsili account", "fill the
  only possible account" (only for all-manual mandatory layers), and up/down ordering of the groups of a layer
  (the order decides which group is tried first for a master that is in several).

### Tested

* `test_completion.run_all`: the 68 cases of `docs/tafsili_completion_model.py` run through the real engine
  (the model file is the contract; the test loads it), then the same questions against real groups, leaves,
  connections and layers of the test company (derive, shared leaf, master without a leaf under each setting,
  contradictions (a) and (b), automatic-bit recompute, repost keep, default and single-leaf fill, disabled leaf
  and group, other company, stage A/C for a missing layer, `carry`, cache invalidation within one request, the
  weak bank source with a real Bank Account), and the editor's data (`describe`, `get_editor_groups`,
  `get_leaf_labels`).
* Not covered here (A3 builds the hooks): the engine is not yet called by any voucher; nothing in posting changes.
* Found while testing: the A1 checks assumed no default group existed in the test company; the persistent sample
  groups (`sample_v2`) hold the defaults, so the checks now start from none inside their savepoint.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| A receivable/payable Moein row for a person gets that person's Tafsili from the invoice or the voucher's party; the accountant does not retype it. | Derived from the party through the connection; a typed other person is refused for a "Fill and check" group (the company may choose "Fill only" or "Off"). |
| A cost-center Tafsili follows the row's cost center. | Same, per connected group; an allocation is split first and each part derived. |
| Bank Tafsili comes from the bank account selected in a receipt/payment. | Strong from the voucher's bank account; weak (never contradicts) from the Moein's single Bank Account. |
| When a Tafsili is required and nothing identifies it, the system stops with "تفصیلی الزامی است". | Same, with the reason ("nothing can fill it") and the person's way out (create/connect). |
| Many offices keep a "سایر / متفرقه" default Tafsili for stray postings. | The optional default leaf of a layer, used only when the layer's setting says so. |
| Packages usually do not link a Tafsili to a master record at all; it is typed. | Connection is optional per group; a manual group behaves as in those packages (typed or the only possible leaf). |


---

## A3 — Hooks: completion at the voucher, the GL dict and the GL Entry (2026-10-20)

### Built

* `tafsili/stages.py`. **Stage C** (GL Entry `before_validate`): fills what is empty from the GL row's own party,
  cost center and project; recomputes an automatic cell only when the row's keys differ from the snapshot stage B
  stored; drops a value in a layer the account lacks; at a repost it fills and never refuses. **The check**
  (GL Entry `validate`, unchanged authority) now skips cancellation mirrors (also the immutable-ledger ones, found
  by their remark) and all three repost flags. **Stage A** (`validate`): Journal Entry rows and memorandum rows,
  the receivable header, item rows and tax rows of a Sales Invoice, the payable header of a Purchase Invoice;
  values are stored on the row with their automatic bit; an allocated cost center defers its layer to stage C.
  **Update after submit**: a changed cost center or project recomputes the automatic cells of a submitted
  Journal Entry (written straight to the database so Frappe's update-after-submit check, which compares with the
  database, still guards typed edits) and refuses a typed cell that now contradicts the row.
* **Stage B** (`posting.py`): a stored value goes to the GL row only where that row's account has the layer and
  accepts the leaf, with its automatic bits and a snapshot of the keys; rows carrying a layer are never merged.
* **Edited means typed**: a cell whose value differs from the last saved one is treated as typed whatever its bit
  says (an API or the browser may not have cleared it).
* `tafsili/refusals.py` and the doctype **Tafsili Refusal Log**: every refusal is queued and written after the
  failed transaction rolled back (Frappe's `after_rollback`), committed on its own, so a refusal inside a job that
  catches the error leaves a row. A refusal in a transaction that is later committed leaves none.
* **Browser**: the journal entry and the invoices derive the cells when the account, party, cost center, project
  or bank account changes (`api.complete_row`, the same function the server runs); typed cells are kept and a
  reason is shown as an alert, nothing is cleared; typing in a cell makes it the person's.

### Defect found and fixed while testing

A Payment Entry (and any voucher that rebuilds its ledger from the document when it is cancelled) produced
cancellation rows **without** the Tafsili its original rows carried, because the document holds nothing the person
typed: the reversal would not cancel the original per Tafsili account. Cancellation rows now copy the Tafsili of
the row they mirror (`mirror_original`). The invariant is asserted in `sample_v2` for a manual voucher and a receipt:
after cancellation every Tafsili account nets to zero.

### Tested

* `test_stages.run_all` (7 checks): GL Entry stage C (fill, typed kept, both contradictions, refused with the way
  out and queued for the log, repost fills without refusing, mirror rows untouched, immutable-ledger mirror
  recognised, automatic bit with unchanged and changed keys, a layer the account lacks dropped); Journal Entry
  (derive, store, carry, copy recomputes, typed vs automatic, row-level messages, mandatory with nothing to fill
  it, default leaf); Sales and Purchase Invoice (header derived, GL, cancellation, copy, refusals); submitted
  Journal Entry edited (recomputed and reposted, typed cell refused both ways); cost-center allocation (stage A
  defers, each part derived from its own cost center, a leaf typed for the pool refused); Payment Entry with no
  Tafsili columns; the durable log with a real rollback.
* The 14 earlier checks all pass with the hooks active (including the 6 sample-data scenario suites and the ledger
  reconciliation), so no existing behaviour changed.
* Browser (the built-in browser on the dev site): the account's layer editor shows the new settings and the group
  order arrows; in a new Journal Entry the person and cost-center cells fill from the party and cost center, a typed
  cell is kept with a Persian explanation, and typing clears the automatic bit.
* `sample_v2.verify` now also builds a layered receivable account (110291) in the test company with connected
  customers, suppliers and cost center, and checks a voucher and a receipt.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| The sales module and the treasury module generate their vouchers with the customer's/payer's Tafsili already filled. | Invoices and receipts derive it from the party (or typed value on the voucher); no retyping. |
| A deleted/cancelled voucher leaves no balance on any Tafsili account. | Mirror rows carry the original's Tafsili; asserted per account for a manual voucher and a receipt. |
| Posted ("قطعی") vouchers are not edited; a correction is a controlled operation. | A typed Tafsili on a submitted voucher cannot be edited; the cost center and project may be, and automatic Tafsili follow them; the correction document is slice B4. |
| Systems stop a voucher whose mandatory Tafsili is empty and say which row. | Same, with the reason and the way out, row by row; the refusal is also logged durably (scheduled and batch jobs). |
| Cost allocation between centers is a separate step; the Tafsili follows the center that receives the amount. | Each allocated part is derived from its own center; a Tafsili typed for the pooled center is refused. |

### Notes for the design (to fold into design 4.3 at the next revision)

* "Edited means typed" replaces relying on the browser to clear the bit; the browser still does it.
* The update-after-submit hook writes the recomputed cells to the database because those columns are not allowed
  on submit; the check that blocks a typed edit stays Frappe's own.
* The mirror copy is a stage-C duty for every reversal row without values, not only a Payment Entry concern.


---

## A4 — Guards and contract tests (2026-10-20)

### Built

* `tafsili/preflight.py` and a notice on saving an account's layers: when the account is one of the company's
  default system accounts (round-off, exchange gain/loss, write-off, stock adjustment ... but not the receivable,
  payable, cash, bank, income and expense defaults, where a party or cost center is normally present) and a layer is
  mandatory with neither a default leaf nor the "use the default leaf" setting, the person is told that the rows
  ERPNext builds for that account would refuse the document. Advisory only; `system_account_risks(company)` serves
  the health check of A6.
* `tafsili/safety.py` (`run_in_savepoint`): creating a leaf inside another document's save under a savepoint that
  catches validation-type errors only (a deadlock must propagate: the database has already rolled the transaction
  back), clears the message it left, and purges the request caches. Used by the connection engine (B1).
* Already built earlier and covered again here: the account merge guard (A-phase 7472649), default-leaf validation
  and a disabled group being unusable (A1).

### Tested

* `test_contract.run_all`: 8 tripwires, one per internal of ERPNext/Frappe the design relies on, so an upgrade fails
  where behaviour moved: the `get_gl_dict` signature, the app hook that cannot see the account, the merge key and
  `_skip_merge`, every posting doctype extended by our class, `make_entry` going through `submit`, allocation before
  merge and working on deep copies, the offsetting copy, the cancellation remark and the immutable-ledger branch,
  mirror rows being copies of stored rows, the repost flags and the per-voucher failure record, the 100-row
  background submit, cost center and project being editable after submit, a Payment Entry rebuilding its ledger at
  cancel, `primary_action`, `after_rollback`, update-after-submit comparing with the database, account merge as
  `rename_doc`, Bank Account uniqueness, the job context, and the composite keys still present after a migrate.
* The savepoint helper (undone writes, no message left, work before the savepoint kept, a non-validation error
  propagates) and the pre-flight advice (recognition, wording, the save message, the two ways to remove the risk).
* Walkthrough 6 (a system-built row with a cost center the company has no Tafsili account for): refused naming the
  cost center under the default setting, filled with the default leaf under "use the default leaf", derived as usual
  where the cost center has a leaf. (ERPNext's round-off row itself could not be produced here: the currency has no
  fraction.)

### Compared with Iranian practice

| Practice | This system |
|---|---|
| Rounding/difference accounts are usually Tafsili-free. | Nothing is forced; if a company layers them, it is told before the first document fails. |
| A system voucher must never half-post. | A refusal rolls the whole document back and is logged; a repost never refuses. |

---

## A5 — Search and code typing (2026-10-20)

### Built

* `tafsili/text.py`: one Persian normalisation (digit sets, ي/ی, ك/ک, ئ/ی, أ/إ/ا, the zero-width non-joiner as a space,
  diacritics and tatweel, single spaces, lower case), shared with the party-identity track later. The leaf keeps its
  normalised title in a hidden indexed `title_key`, maintained on save and backfilled by a patch.
* The link search runs in best-match phases, each on its own index and asked for only while the page is not full:
  the exact name, the code, the start of a title, a word inside a title. Codes: `9801/15`, `۹۸۰۱/۱۵`, and `980115`
  (group 9801, leaf 15, and every other split of the digits that is a real group code); the numeric code is an
  integer range lookup on `(group, code_number)`; a leading zero uses the text code; ordering is numeric
  (`2 < 10 < 100`) from the index, not a cast of every code. A word inside a title uses an InnoDB full-text index
  (words of three letters or more, matching the start of a word) above 20,000 leaves and a plain scan below it.
* Cleaned up: the trial balance's leaf ordering and the editor checklist order by `code_number` too.

### Tested

* `test_search.run_all`: normalisation; ordering; every way of typing a code; Arabic and Persian letters; the
  non-joiner; Persian digits in titles; the exact name (the link control validates a pick by searching its name);
  paging across groups; a disabled group and leaf; Only Selected and All Except Selected; `resolve_leaf` for the
  slashless, Persian-digit and label forms.
* **Benchmark at 100,000 leaves in one group** (best of five): before, 160-175 ms for every query; now **1.3-6 ms**
  (code and slash forms about 2.5 ms, a word inside a title about 2 ms). The test fails above 30 ms.
* Found while measuring: rows deleted from an InnoDB full-text index linger until it is optimised, and queries slow
  down as they pile up (3 ms to 45 ms over three runs of the benchmark, which inserts and deletes 100,000 rows each
  time). The benchmark optimises the table around itself; the health check (A6) and the bulk tools (B3) should
  recommend `OPTIMIZE TABLE` after a large deletion.
* A full-text index does not see rows inserted in the same transaction: the search finds a leaf by its exact name
  at once (primary key), and by title after the transaction commits, which is what the link control needs.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| Accountants key a Tafsili by its code, mostly without the group, and expect a unique hit to be taken. | Code typing with or without the slash; a single match is taken, several are listed. |
| Yeh and kaf typed on an Arabic or old keyboard find the same names. | One normalisation for typing and for the stored title. |
| Persian digits are typed as often as Latin ones. | Both match, in codes and in titles. |
| Searching a customer by family name only. | A word inside a title is found (start of a word) without scanning. |


---

## A6 — Health checks and the remainder row (2026-10-20)

### Built

* `tafsili/health.py` and the report **Tafsili Health Check** (advisory; filters: company, dates, one check):
  postings outside the current rules (a mandatory layer left empty — "the remainder" — and a leaf the layer no longer
  allows); party and Tafsili account disagreeing (the posting carries another leaf of the group than the one the party
  is connected to); masters of a default group with no leaf (a recorded "None" is not a gap); leaves of a connected
  group with no master; duplicate titles after normalisation (Arabic and Persian yeh are one name); an enabled leaf
  with a disabled master and the reverse; system accounts whose mandatory layer would refuse ERPNext's own rows
  (the A4 advice); balances against the account's nature; disabled leaves that still have a balance; a layer that
  lists a group of another company; a fully cancelled voucher that does not cancel on a Tafsili account (the defect
  A3 fixed, now detectable in old data); recent refusals from the log. Every check is capped at 100 rows with a line
  saying how many are left out; differences below one unit of the ledger's precision (a rial here) are not reported.
* **The remainder row** in the Tafsili level of the Iranian Trial Balance: for the accounts that list the chosen group,
  what they carry outside the group's accounts (postings with no value in that layer). The Tafsili level now adds up
  to the accounts' own level, so a posting can no longer silently drop out of it; a zero remainder is hidden like
  any zero row.

### Tested

* `test_health.run_all`: every check finds the anomaly built for it and the clean data stays quiet; the report runs
  and orders errors first; the remainder row against the Moein level (leaves plus remainder equal the account);
  `run_live_check` runs every check read-only on the four real companies (0.1 to 7 s each at 109,000 postings).
* The existing trial balance smoke test (user's file) is adjusted for the remainder row and passes on the imported
  company.
* Real findings on the imported data (not changed): the Veresk company has one duplicate Tafsili title and two
  contrary balances; the fund company has nine duplicate titles and 38 Tafsili accounts with a balance against their
  account's nature — for the accountants to review. The first run also flagged 100 cancelled vouchers: they were
  sub-rial rounding of imported fractional amounts (the reversal rounds, the original did not), which the check now
  ignores when the voucher itself does not balance to the rial; the real finding it was built for, a reversal that
  lost a Tafsili value, is asserted in the test.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| The accountant reconciles the Tafsili listing to the Moein balance and chases the difference. | The remainder row is that difference, shown in the report itself. |
| Auditors look for debtors with a credit balance, unusual or dormant accounts, and duplicate persons. | The same lists, on demand, per company. |
| Cheque, loan and party codes drift from the master records over the years. | The party/leaf and master/leaf checks list where they have. |


---

## A7 — The native-flow matrix (2026-10-20)

### Built

`tafsili/test_matrix.py`: ERPNext's own documents, built the way an accountant would, on accounts that carry layers
(a receivable with a mandatory person layer and an optional cost-center layer, a payable, an income and an expense
account with a mandatory cost-center layer), taken through their lifecycle. Every case asserts the same invariants:
a live row never lacks a mandatory layer; the person and the cost center a row carries are the ones its party and cost
center are connected to; a cancelled or reversed voucher nets to zero on every Tafsili account; a repost rebuilds the
same rows. New document types add a case here as their phase delivers them.

| Case | Covers |
|---|---|
| sales_invoice_lifecycle | submit, cancel, amend (person and cost center on the receivable, cost center on income) |
| sales_return | credit note against an invoice nets to zero with it |
| purchase_invoice_lifecycle | invoice, debit note, cancellation (item rows have no Tafsili columns yet: derived at the ledger) |
| receipt_against_invoice | a receipt allocated to an invoice, outstanding amounts, cancel and unreconcile |
| payment_to_supplier_and_advance | a payment against a purchase invoice, an advance with nothing allocated |
| journal_entries | party rows, the reversal ERPNext builds, a copy for another party |
| repost_reproduces_the_ledger | Repost Accounting Ledger over an invoice, a receipt and a voucher: identical rows afterwards |
| invoice_with_taxes_and_two_cost_centers | item rows on two cost centers, a tax row with its own cost center |
| payment_with_deduction_and_transfer | a deduction row on a layered account, an internal transfer touching no layer |
| invoice_on_an_allocated_cost_center | an allocation splits the invoice; each part derives its leaf and cancels per leaf |
| large_journal_entry | 120 rows (ERPNext submits it in a background job): completed at validate, posted by the job's own call |

### Result

All eleven pass on the first run of the finished code, including the repost and the tax and deduction rows. The
defects the matrix would have found were met earlier by their own tests (the Payment Entry mirror rows in A3). Left
for the phases that build the screens: Payment Entry header columns for each side (D1), advances through the
Payment Reconciliation tool (D2), Purchase Invoice item and tax columns (E1), stock, asset and payroll documents
(F, G).

### Compared with Iranian practice

| Practice | This system |
|---|---|
| The standard test of any Iranian accounting package: register, reverse, and show that the تفصیلی trial balance still ties. | The matrix does exactly that for every document type it covers, on every run. |
| A document deleted or reversed must leave every Tafsili account at zero. | Asserted per Tafsili account, per case. |
