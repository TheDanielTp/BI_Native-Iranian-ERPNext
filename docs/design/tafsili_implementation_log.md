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


---

# Phase B — Masters and correction

## B1 — The connection engine (2026-10-20)

### Built

`tafsili/connection.py`, answering explicit choices only (nothing is created or connected by itself):

* **Master to leaf**: `targets` (one block per company that has an enabled group connecting the master's doctype; a
  global master such as a customer gets a block in every such company, a per-company master only in its own; an
  ineligible record such as a group cost center gets none; the default group first), `similar_leaves` (the leaves of
  the groups that connect the doctype ranked by normalised-title similarity, an identical title first, each saying which
  masters of the same doctype it already belongs to), `apply_connection` (None records a skip for that user; New creates
  a leaf in a chosen enabled group with the master's title and the group's numbering; Existing links a leaf, and a leaf
  that already belongs to another master of the same doctype answers with the question "the same person?" and changes
  nothing until it is confirmed), `disconnect`.
* **Leaf to master**: `master_options` (the doctypes the leaf's group connects, "Off" rows excluded), `create_master`
  (the master is made at once when only a title and the company are needed — a customer or supplier with its type;
  whatever the master refuses, a missing mandatory field or a parent to choose, answers `needs_form` with the values to
  prefill, and nothing is left behind), `link_master` (refused when the master already has another leaf in the group).
* **Lifecycle hooks on the eleven registry masters**: a changed title is followed by a leaf that belongs to exactly one
  master in a group whose "title follows" row is on (a refused retitle never stops the master's own save); a rename
  updates the title; a **merge** of two masters is refused when both have different leaves in one group, drops the
  duplicate when they share the leaf and moves the connection when only one has one; deleting a master removes its
  connections and recorded "None" (the leaf stays; `ignore_links_on_delete` lets the delete through).
* API wrappers for the screens (`connection_targets`, `_similar`, `_apply`, `_remove`, `leaf_master_options`,
  `leaf_create_master`, `leaf_link_master`, `connection_connected_names`, `type_masters`).

### Tested

* `test_connection.run_all` (7 checks): the blocks per company and their order, disabled groups, global and per-company
  masters, ineligible records; every choice of the dialog and every refusal (another company, a group not set up for
  the doctype, a disabled group, a second leaf in one group, the confirmation round trip); similar leaves with Arabic
  and Persian letters, the owner of a taken leaf, no suggestion of a leaf already connected; the leaf side (a customer
  and a supplier made at once and connected, an employee and a cost center asking for their own form, a link refused
  and an idempotent one); the title following (alone, shared, switched off, a master saved unchanged, a retitle that
  cannot happen); merges (refused, shared leaf, moved connection) and deletion (the connection goes, the leaf stays);
  the hooks on every registry doctype; a user without the right to create accounts.
* The whole suite (with the hooks now on every customer, supplier and cost center save) stays green.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| A person is entered once in "اشخاص" and then chosen in vouchers; the same person may be buyer and seller. | One leaf may belong to a customer and a supplier; asked as "the same person?" when a second master points to it. |
| The accountant, not the system, decides which group a new person goes to. | The default group is offered, never forced; None is remembered; nothing is created behind the user's back. |
| Merging two duplicate persons is a delicate correction. | A merge of masters is refused unless it cannot leave two different accounts for one person; merging the accounts is B4. |

## B2 — Screens (2026-10-20)

### Built

* `public/js/tafsili_masters.js` (all registry masters): the dialog after a new master (full form `after_save`, and
  Frappe's quick-entry dialog, which skips the form's after-save), one block per company with None / New / Existing,
  the default group preselected, similar accounts as one-click suggestions, the confirmation for a leaf that belongs
  to another master; a "Tafsili account" action on every saved master; a list menu item "Without a Tafsili account".
* The Tafsili Leaf form: the mirror dialog after a new account (None / Link an existing master / Create a master, with
  the customer type and "open the form afterwards", remembered per browser) and an action for later; a master that
  needs its own form opens prefilled and is linked when saved. Quick entry is on for Tafsili Leaf, and "Create a new
  Tafsili account" from a voucher cell starts with the company, the first group the layer accepts whole and the typed
  text as the title; it ends in the same mirror dialog.
* The Tafsili Group form: a new group starts with the connectable masters of its type (default box ticked by the
  server's own rule) and a "Connect masters" action (B3).

### Tested

In the built-in browser on the dev site (test company): a new customer saved → the dialog with New preselected in the
default group and the title filled → Save created the account 9501/1007 and connected it; Existing listed the similar
account with "belongs to customer ..." and asked "the same person?" before changing anything; a new Tafsili account →
the mirror dialog → Create a master → a customer of type Individual made and linked (checked in the database);
Employee answered `needs_form` with the real missing fields (gender, date of birth, date of joining) and its prefilled
values; deleting a connected customer through the form worked. All test records were deleted again.
Unfinished here: the browser's hidden-pane timers delayed one dialog's closing during automation (no effect on data).

## B3 — Bulk and adoption (2026-10-20)

### Built

`tafsili/bulk.py`, `Tafsili Bulk Run` and its failure rows: **connect many** (a leaf for every master with no account
in the chosen group and no recorded None, titles from the masters, numbering by the group), **disconnect many**,
**create masters from accounts** (a master at once where only a title is needed; the others listed with the reason),
**link by title** (pairs with the same normalised title, a title that two accounts share left out, nothing linked
without the person ticking it). They run in the background in batches of 200 with a commit per batch, a progress
counter, cancellation between batches and a failure list capped at 5,000; a run can be retried over its failures.
The group form's "Connect masters" action previews the count and a sample before anything starts; the run form shows
progress live.

### Tested

* `test_bulk.run_all` (5 checks): a three-batch run with a skipped master and an already connected one; a run whose
  every creation fails (the group needs typed codes), nothing left behind, then fixed and retried to completion;
  disconnect (accounts stay, a never-connected master counted as skipped); masters created from accounts and the ones
  needing a form listed; pairs (yeh/kaf, case, an ambiguous title left out, linked pairs not offered twice).
* A real background job on the worker: 30 customers connected to 30 new accounts by the queue, then everything
  removed again.
* Browser: the group form's dialog previews "3 customers have no Tafsili account in this group" with the same three
  the health check lists, and the link tool answers "No pairs found".
* Not done in this slice: the Party Link proposal (a customer and a supplier that ERPNext records as one party share
  the leaf) and identity-field pairing (tax id); they need the T2 party-identity track and are on its list.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| Adopting a package means importing thousands of persons with codes. | A group can connect every master in one background run, codes continuing the group's numbering, with a log. |
| Duplicates are common after imports; accountants match them by name. | Pairs by normalised name are proposed for confirmation, never linked silently. |

## B4 — The Tafsili Correction document (2026-10-20)

### Built

`Tafsili Correction` (submittable; `TCOR-` series), `tafsili/correction.py`:

* **Types**: *Replace* (one account instead of another in the postings you select), *Merge* (every posting of the first
  account moves to the second, same group; the first account's connections join the second, any account setup that
  named the first — an "Only Selected" list, a default leaf — names the second, and the first is disabled), *Move* (a
  wrongly grouped account's postings go to an account of the right group, which the accounts must accept).
* **Scope**: from and to account, a layer (0 = every layer), dates, a voucher type, a set of accounts. The preview lists
  one line per ledger row (the general ledger and the memorandum ledger), at most 5,000 per document.
* **Checks per line** (shown in the Problem column, a blocked line cannot be submitted but can be unticked): the new
  account belongs to the company and is enabled with its group, the account has the layer and the layer accepts the new
  account (for a merge, an "Only Selected" list that names the old account is brought along), the posting date is not
  frozen or in a closed period (ERPNext's own checks); a posting whose party is connected to a different account of the
  group carries a note. A role (`Tafsili Settings.correction_role`, Accounts Manager by default) submits and reverses.
* **Effect on submit, in one transaction**: the Tafsili cell of every included ledger row changes (amounts never
  touched), and so do the voucher's own rows — Journal Entry rows and memorandum rows, a Sales Invoice's items, tax rows
  and receivable header, a Purchase Invoice's payable header — with the automatic bit cleared (a manual correction is
  typed, so a repost keeps it). Voucher rows are changed only when no ledger row of that account in the voucher keeps the
  old account, so voucher and ledger cannot disagree. Each voucher gets a comment naming the correction. The tie-out
  (account, layer, account: debit and credit, before and after) is computed from the ledger itself and the document stops
  if the amounts moved or the figures differ from what the correction promised.
* **Cancel** reverses every line (and a merge's connections, lists, defaults and the disabled flag), and refuses when a
  ledger row has been changed again since.
* The Tafsili Leaf form gets "Merge into another account", "Move to another group" and "Replace in vouchers".
* Not supported yet: ERPNext's immutable-ledger mode (it needs reversing rows; the document says so and stops).

### Tested

`test_correction.run_all` (8 checks): replace over two journal entries and an invoice (ledger, voucher rows, receivable
header, other postings untouched, amounts identical, tie-out, comments, then a full reversal); blocked lines (an account
that lists only some accounts, a frozen period) with the unticked rest going through; merge across three accounts with
connections, an "Only Selected" list and a default leaf, then the complete reversal; move across groups; every header rule;
the approval role (a user without it is refused; the setting) and a reversal refused after a later change; a voucher
corrected in part keeps its typed rows while a full correction survives a Repost Accounting Ledger unchanged; memorandum
rows. In the browser: the correction form opens from a leaf, saves, previews (no postings for the sample accounts) and
was deleted again. The memorandum isolation test lists the correction module as an allowed reader of the table (it
writes Tafsili cells, it reports nothing).

### Compared with Iranian practice

| Practice | This system |
|---|---|
| The accountant corrects the تفصیلی of a posted voucher by an "ویرایش تفصیلی" tool that leaves the amounts alone and logs the change. | The same, as a document: preview, approval role, comment on each voucher, tie-out, reversible. |
| Duplicate persons are merged ("ادغام تفصیلی") and the old code is closed, never reused. | Merge moves the postings and connections and disables the old account; its code is not reused (numbering continues). |
| Closed periods are untouchable. | A frozen or closed date blocks the line, whoever asks. |

## B5 — Excel import and export by code (2026-10-20)

### Built

`tafsili/excel.py` and the group form's "Export accounts (Excel)" / "Import accounts (Excel)": one row per account —
group code, the account's own code **as text** (leading zeros survive), title, disabled flag, connected masters
(`Customer:CUST-001; Supplier:SUP-9`). Import creates what does not exist (an empty code takes the group's next number),
updates the title, the flag and the connections of what does, never deletes; headers may be English or Persian; Persian
digits are accepted; a code Excel turned into a number gets the group's width back (`8` in a width-4 group is `0008`).
**A dry run** (the dialog's first step) executes every row inside a savepoint, shows the status and the code each row
would get, and rolls back; "Apply" runs the same rows for real. A failing row never stops the others.

### Tested

`test_excel.run_all`: the export (text codes, connections, disabled), a 14-row sheet covering every status and every
refusal (unknown group, non-digit code, missing title, unknown master, a master that belongs to another account of the
group, a manual group without a code), the dry run changing nothing and the real run giving the same totals, a second
run changing nothing it had done, and a real `.xlsx` written and read back through Frappe's own writer and reader.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| Chart and person lists move between packages as Excel with codes; leading zeros are routinely lost. | Codes are text in and out; a numeric cell is padded to the group's width. |
| An import that half-works is worse than none. | A dry run shows every row's outcome first; the apply does exactly that. |

## B6 — Account tools (2026-10-20)

### Built

`tafsili/account_tools.py` and the Account form: **copy the layers of an account to others** (a multi-select of ledger
accounts), **apply them below a group account** (only to accounts without layers, or to all), and an opt-in setting
**New Accounts Inherit the Layers of Their Siblings** (off by default; a new ledger account starts with the setup that all
the other ledger accounts under the same group share, and with nothing when they differ). The layer editor gains "Add
every group of a type". Every target is validated as if edited by hand — a layer that postings use cannot be removed, a
group of another company is refused — and one failing target never stops the others.

### Tested

`test_account_tools.run_all`: a copy (every setting arrives: mandatory, selected leaves, default leaf and its setting),
the refusals (a group account, another company, a layer in use) while the rest is done and the refused account is left as
it was; apply below a group (only the empty ones, then all); inheritance off by default, on with identical siblings, none
when they differ or there are none.

## Phase B as a whole

Connection engine, screens, bulk tools, the correction document, Excel by code and the account tools are delivered and
tested (the whole suite, 20+ checks, stays green with the master hooks on every customer, supplier and cost center save).
Left of the roadmap's Phase B: the Party Link and identity-field proposals (they wait for the T2 party-identity track) and
automatic creation of a leaf when a master is created (B7, opt-in, later by decision).


---

# Phase D — Payment Entry

## D1 — Payment Entry columns (2026-10-20)

### Built

Before this slice a Payment Entry already posted correctly on layered accounts — the ledger stage derived the party's
person from the party row — but nothing could be **typed** (a bank leaf, a cheque), and a repost could not reproduce a typed
value. Now a Payment Entry stores the Tafsili of **both sides** in header fields `paid_from_tafsili_<n>` and
`paid_to_tafsili_<n>` (with automatic markers), of every **deduction** row and every **advance tax** row in their own
columns; one posting extension copies the side a ledger row belongs to by its account (`tafsili/payment_entry.py`).
Stage A completes each side exactly as the ledger would: the party's side from the party (and cost center and project), the
other side from the entry's company bank account (strong) or the account's single Bank Account (weak), deductions and taxes
from their own cost center; the messages name the side ("Paid To: ... nothing can fill it"). The header-column table in
`tafsili/settings.py` now allows several headers per document type. The Tafsili Correction updates a payment's two sides and
its rows. The form (`public/js/tafsili_payment_entry.js`) shows both sides and derives them as the party, accounts, cost
center, project or bank account change; a typed cell is the person's.

### Tested

`test_payment_entry.run_all` (5 checks): a receipt whose bank side is mandatory (refused naming the side; typed value kept
and not automatic; party side derived; ledger; cancellation nets to zero; a copy for another customer recomputes the party
side and keeps the typed bank); the bank side derived from the company Bank Account (weak from the account, strong from the
entry, a different bank typed against the strong source refused); an internal transfer with both sides typed or one missing;
a receipt with a deduction row derived from its cost center; a repost keeping a typed bank side, and a correction replacing it
(ledger and header) that a repost also keeps. In the browser: a new receipt for a customer filled the person on the paid-from
side as soon as the account was chosen, and hid the paid-to side (a cash account with no layers). The earlier matrix cases for
Payment Entry still pass.
Left for D2/D3 and later: the Payment Request and Payment Reconciliation screens (they post through the same entry and ledger,
so they need no code of their own until a user finds a gap), Mode of Payment defaults (a default leaf on the account's layer
already does the job), and the stale `tafsili_account` column the old model left on three tables (harmless, to be dropped by a
cleanup patch).

### Compared with Iranian practice

| Practice | This system |
|---|---|
| A treasury receipt names the person and the bank (or the cheque) as تفصیلی; the accountant must be able to choose them. | Both sides are on the entry, derived where a master identifies them and typed where it does not. |
| A receipt can be corrected later (the wrong bank was chosen). | The correction document changes the ledger and the entry together; a repost keeps it. |


---

# Phase C — Onboarding

## C4 — Opening balances from Excel (2026-10-20)

### Built

`tafsili/opening.py`, opened from the Company form (Tafsili → "Opening balances from Excel"): a sheet with the columns
account (code or name), Tafsili 1…N (a code such as `9501/1001`, Persian digits accepted), party type, party (name or title),
cost center, debit, credit, remarks; a downloadable header-only template. Every row is checked before anything is written and
every problem is reported with its row number: unknown, group, disabled, memorandum or profit-and-loss account (ERPNext refuses
those in an opening entry), both or neither of debit and credit, a number that is not a number, a Tafsili code the layer does not
take (or that is ambiguous), a layer the account does not have, a party account without a party, a mandatory layer nothing can
fill (the same message a voucher would give). The whole sheet must balance. Posting makes Journal Entries of the type Opening
Entry in chunks of 90 rows (ERPNext queues a voucher above 100 rows); a chunk that does not balance by itself is closed against
the company's temporary opening account, and the chunks together net it to zero. The result is tied out against the sheet: each
account's total and its balance on every Tafsili account the sheet named must be reproduced by the ledger, the temporary
account must net to zero; what the company's rules added on their own (a cost center's Tafsili account) is counted, not
refused. Everything is in one savepoint: a failure leaves nothing behind. A dry run (the default) shows rows, totals, the number
of vouchers and the errors.

### Tested

`test_opening.run_all` (4 checks): dry run writes nothing and accepts Persian digits and the account by its number; eight
different row errors each at its own row plus the unbalanced sheet, and nothing is posted when there is any problem; a posting
that derives the person from the party, takes two bank accounts by code, leaves nothing in the temporary account, and is a
submitted Opening Entry; chunks of two rows making two vouchers that together net the temporary account to zero. The API was
exercised with a real generated .xlsx through `opening_import` (dry run) and the Company form dialog opened in the browser.
Found on the way: the first tie-out compared complete Tafsili tuples and failed when ERPNext's own cost center filled a layer
the sheet did not name; it now compares per account and per Tafsili account.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| The opening document (سند افتتاحیه) opens every balance-sheet account with its تفصیلی detail (each customer, bank, cheque) on the first day of the year. | One sheet, any number of rows, the Tafsili accounts by code; dated at the opening date the user chooses. |
| It is checked against the closing trial balance of the old system, account by account and تفصیلی by تفصیلی. | The tie-out compares the sheet to the ledger per account and per Tafsili account, and the trial balance at the Tafsili level shows the same figures. |
| Profit and loss accounts have no opening balance (they are closed to retained earnings). | Refused with a message; a company starting mid-year uses the closing/opening tools of phase H. |
| Receivable and payable accounts carry the person. | A party account row needs its party; the person is derived as for any voucher. |


---

# Phase I-core — Cheques

Design: `docs/design/cheque_design.md`.

## I1 + I2 — The cheque, its first voucher and every step (2026-10-20)

### Built

* **Cheque** (submittable, `CHQ-.#####`): company, type (Received / Issued), cheque number, Sayad ID (sixteen digits, Persian
  digits read), amount, issue date, due date, registered-on date, bank/branch/drawer account, party (Customer, Supplier,
  Employee, Shareholder), the company bank account, the invoices it settles (table), status and history. Refusals: a Sayad ID
  that is not sixteen digits or is already on another cheque, the same number on the same bank and drawer account, an amount
  that is not positive, a due date before the issue date, a party of the wrong kind, invoices of another party or company, more
  allocated than the cheque's amount.
* **Cheque Settings** (single): the ledger account of each role per company — Notes Receivable, Notes In Collection, Returned
  Cheques (optional), Notes Payable — checked to be ledger accounts of the right root type of that company. A company that
  leaves a role out is told which one when it needs it.
* **Submitting** posts the first voucher: a **Payment Entry** (so ERPNext's own allocation settles the invoices): receive =
  Dr notes receivable / Cr the customer's receivable; issue = Dr the supplier's payable / Cr notes payable. Later steps are
  Journal Entries, each one voucher and one history row: hand to bank, collected, bounced (back to the returned account or the
  notes account), endorse to a supplier, give back to the drawer; issued: cleared by the bank, returned unpaid. "Undo last step"
  cancels the latest voucher and restores the status; a cheque is cancelled only while it has no live step. Every transition is
  a table (`cheque/__init__.py`) checked on the server and mirrored by the form's buttons.
* **Tafsili.** Cheque is a registry master (a shipped type «چک» offers its group); a new context key `cheque` resolves to the
  cheque's Tafsili account, and a `cheque` field on Journal Entry rows and on Payment Entry carries it, so the ordinary engine
  derives it, checks it and keeps it through repost. A row that names a cheque also gives its person to the layers that follow
  the party (notes accounts take no party row). The bank on rows of the in-collection account comes from the cheque's company
  bank account. Whether person, cheque and bank are layers of the notes accounts is the company's choice; a company with none is
  unaffected. Nothing creates a Tafsili account: a cheque without one is refused with the usual "create or connect" message.

### Tested

`cheque.test_cheque.run_all` (8 checks): the instrument's refusals; settings and cheque-account refusals (rolled back as a
request would be); a received cheque settling an invoice, person × cheque on the notes account, bank × cheque on the in-collection
account, collected into the bank leaf, every notes account netting to zero for the cheque and the history in order; bounce and
deposit again through the returned account, endorsement debiting the supplier's payable, giving back reinstating the
receivable; step refusals (before submission, from the wrong status, wrong type, no supplier, twice), undo of the endorsement
(voucher cancelled, back in hand) and cancellation of the cheque; an issued cheque settling a purchase invoice, cleared into the
bank and a second one returned unpaid; accounts with no layers (no cheque account needed); a repost of the payment and of a
step reproducing person, bank and cheque.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| Received cheques sit in اسناد دریافتنی with the person and the cheque as تفصیلی; handing to the bank moves them to اسناد در جریان وصول with the bank; collection debits the bank. | The same three accounts and entries, layers decided by the company; the bank and cheque travel with each step. |
| A bounced cheque goes to اسناد برگشتی (or back to the receivable) and can be deposited again or endorsed. | The returned account is optional; a returned cheque can be deposited again, endorsed or given back. |
| Endorsing (خرج چک) debits the supplier and credits the notes account. | One Journal Entry; the supplier's row carries the person and cheque. |
| An issued cheque credits اسناد پرداختنی and debits the supplier; passing debits the notes account and credits the bank. | Payment Entry for the issue (settles the invoice), Journal Entry to clear or to return. |
| Each cheque's balance must be zero in the notes accounts once it has passed or returned. | Tested per cheque leaf across the whole cycle. |

### Left for I3/I4

Reports (statement by status, due-date list and Jalali calendar, cash forecast, aging including cheques, person card), list
indicators, the cheque print (Persian words, Jalali date), opening open cheques from Excel (extends C4), partial settlement and
a cheque covering several parties, bank reconciliation matching of cheque vouchers.


## I3 + I4 — Cheque reports, calendar, list indicators and the print (2026-10-20)

### Built

* **Cheque Statement** (script report): the submitted cheques of a company by type, status, party, bank and due-date window,
  oldest due date first; days to due and an overdue mark (an open cheque — in hand, issued, returned — past its due date) as of a
  chosen date; headline totals by status.
* **Cheque Cash Forecast**: expected receipts (received cheques in hand or in collection) and payments due (issued cheques not
  yet cleared) grouped by day, week (starting Saturday, the Iranian week) or month, with net and running balance; open cheques
  already past due form the first "Overdue" row; a returned cheque is not expected money. Filters: window and the company bank
  account.
* **Calendar view** of cheques on their due dates, coloured by status; **list indicators** (status colour, red "Overdue").
* **Print** "Cheque Voucher": the cheque with the Jalali issue and due dates, the amount in digits and in Persian words
  (`localization/number_words.py`, "یک" written before every scale including thousand, as cheque-writing practice asks), Sayad
  ID, bank and drawer account, signature lines. Persian digits throughout. `amount_in_words` and `to_persian` are available to
  every print format through the jinja hook.

### Tested

`cheque.test_reports.run_all` (4 checks): the Saturday-based week and month buckets on known dates; the statement over a world
of seven cheques in every status (no draft or cancelled one, order, overdue only for open cheques, filters by status / type /
window / party, totals by status); the forecast (overdue row, collected and returned excluded, issued owed, running balance,
month and day buckets, horizon, bank filter); the calendar's events and colours. `localization.test_number_words` (23 cases:
teens, hundreds, thousands, millions, billions, a twelve-billion number, negative, rounding, too large). The print format was
rendered for a real cheque (Jalali dates and the words checked).

### Compared with Iranian practice

| Practice | This system |
|---|---|
| The treasurer's daily question is "what falls due this week, and is the money there?" | Cash forecast by Saturday-based week with the running balance; the statement lists the cheques behind each number. |
| Cheque amounts are written in words, with a digit before every scale so nothing can be added. | `یک هزار`, `یک میلیون`…; tested on twenty-three amounts. |
| Dates on cheques are Jalali. | The print and every date column go through the existing Jalali display. |
| A returned cheque is no longer expected cash. | Left out of the forecast until it is deposited again. |

### Left

Aging by person including cheques and the person card (J2), cheque-book sheets, bank-specific cheque-leaf print positions
(each bank's paper differs: the print is a voucher, not a pre-printed-paper overlay), opening open cheques from Excel (extends
C4), bank reconciliation matching of cheque vouchers, partial settlement.

## C4 (continued) — Open cheques from Excel (2026-10-20)

### Built

`cheque/opening.py`, from the Company form (Tafsili → "Open cheques from Excel", and "Check open cheques against the ledger"):
one sheet row is one cheque the company already holds when its books open, with the status it has that day — in hand, in
collection, returned (received) or issued. The columns: type, number, Sayad ID, amount, issue and due dates (Excel dates, ISO
text or Jalali text, Persian digits), bank, branch, drawer account, party type and party (name or title), the company bank
account, status, and the cheque's Tafsili account by code (`group/code`). Rows are checked one by one with their row number
(type, party, due date, status, a group that takes no cheques, an account that does not exist or already belongs to a cheque or is
on two rows, a cheque in collection without its bank). The cheques are registered as **opening cheques**: submitted, but posting
nothing, because their balance comes with the opening entry of C4 (the notes accounts with the person and the cheque's Tafsili
account). Nothing is created for the Tafsili account: the sheet names an existing one and it is connected to the cheque. A wrong
row registers nothing. `reconcile` ties the sheet to the ledger: each open opening cheque must have its amount on the account that
holds it, for its Tafsili account; differences and cheques without a Tafsili account are listed.
After the opening the cheque lives like any other: deposit, collect, endorse, give back, clear; cancelling an opening cheque
reminds that its balance is still in the opening entry.

### Tested

`cheque.test_opening.run_all` (3 checks): nine kinds of row error each at its row (type, party, missing date, status, group that
takes no cheques, collecting bank missing, impossible date, the same account twice, a code that does not exist) and a dry run
that writes nothing; the import of four cheques with Jalali and Persian-digit cells, connected to their Tafsili accounts, no
vouchers; the reconciliation before the opening entry (four missing), after it (none), and with a wrong amount (one difference
of 100,000), and nothing registered when a row is wrong; the steps after the opening — every notes account released to zero for
its cheque, the bank collecting the money — and the cancellation of an opening cheque.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| The open cheques (اسناد دریافتنی و پرداختنی) are listed with their due dates and carried into the new books with the person and the cheque as تفصیلی. | Sheet → opening cheques → the opening entry carries their balance; the tie-out lists any cheque the ledger does not hold in full. |
| Cheques deposited but not yet collected stay in اسناد در جریان وصول with the bank. | Status "In Collection" with the company bank account; the next step is the collection. |
| Returned cheques wait in اسناد برگشتی. | Status "Returned": deposit again, endorse or give back. |

---

# Phase E — Sales and purchase documents

## E1 — Purchase Invoice item and tax rows (2026-10-20)

### Built

Before this slice a Purchase Invoice stored only the payable's layers (`payable_tafsili_<n>`); its item and tax rows posted
with whatever the ledger could derive from the row's cost center, and nothing could be typed on them. Now each **item row**
(the expense account) and each **tax row** (including withholding) has its own `tafsili_<n>` columns and automatic marker, like
the Sales Invoice: stage A completes them as the ledger would (cost center and project of the row), a typed cell is kept, the
posting extension copies a row's values into the GL row posted to its own account (an item's stock and cost-of-sales rows are
not touched), the Tafsili Correction updates the rows with the ledger, and the form shows the columns and derives them when the
account, cost center or project changes. Refusals name the row ("Item row 1: … nothing can fill it").

### Tested

`test_purchase_invoice.run_all` (4 checks): an item row derives its cost center's Tafsili account and is marked automatic, the
payable carries the supplier, cancellation nets to zero; a manual-group expense account refused without a typed value (naming the
item row), accepted with one that stays typed, a typed leaf of another group refused, a copy keeping the typed cell and
recomputing the derived one; a tax row typed and a tax row refused without a value; a repost keeping the typed row value, a
correction replacing it (row and ledger) that a repost keeps, and a debit note netting the invoice to zero.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| A purchase document charges an expense (or inventory) account with its تفصیلی — the project or cost center it belongs to — line by line, and the VAT/withholding lines with theirs. | Each row has its own columns, derived where a master identifies them and typed where it does not. |
| Correcting the project of a posted purchase changes the document and the books together. | The correction document changes the row and the ledger; a repost keeps it. |

### Left in phase E

E1 for the purchase advance rows, E2 (Sales Invoice discount, write-off, round-off, POS payments, loyalty; returns copying the
original), E3 (POS closing, subscriptions, Opening Invoice tool, Invoice Discounting, Dunning, Journal Entry Template), E4
(deferred release), and the stock-account rows of a purchase invoice that updates stock.

## D2/E2 — More native flows on layered accounts, tests only (2026-10-20)

No code was needed: the ledger stage already completes these postings. `test_native_flows2.run_all` (3 checks) records it:
a POS Sales Invoice with a write-off (the write-off account's row derives its cost center's Tafsili account, the invoice
settles to zero, cancellation nets to zero per Tafsili account); **Payment Reconciliation** of an unallocated receipt against an
invoice (the invoice is settled and the ledger of both vouchers is identical before and after, then the receipt cancels to
zero); a **credit note for a partly paid invoice** (person and cost center on every row). The Payment Request screen needs a
payment gateway and posts through the same Payment Entry, so it adds nothing beyond D1; Mode of Payment defaults are already
covered by an account's default leaf (D3 is therefore closed without code). Found on the way: the site's Cash mode of payment
has account rows pointing at other companies' accounts, so the parent document cannot be saved (the test inserts its row
directly); a company-setup cleanup is worth offering in C2.

---

# Track T1 — Voucher register

Design: `docs/design/voucher_register_design.md`.

## T1a — The register, the numbers, the backfill, the report and the check (2026-10-20)

### Built

* **Voucher Register Entry** (one per posting voucher): company, fiscal year, **document number** (gapless per company and
  fiscal year, across every voucher type), **daily number**, posting date, voucher, status (Temporary / Permanent / Final), state
  (Live / Cancelled), reference number and voucher, numbered-on and the trail fields. Unique in the database: one entry per
  voucher, one number per company and fiscal year. **Voucher Register Counter**: the last number of each company and fiscal
  year, read with `FOR UPDATE` inside the posting transaction, so a voucher that is rolled back gives its number back and a
  failure cannot leave a gap. **Voucher Register Settings**: the switch (off until the existing vouchers are numbered), the role
  that may change a non-temporary voucher and the source-number option (both for T1b).
* **Numbering.** The entry is made when a voucher's first GL Entry is inserted (a `GL Entry` `after_insert` hook): the one place
  every posting voucher passes, whoever wrote it. Later rows, the mirror rows of a cancellation and a repost find the entry and
  change nothing. The fiscal year is ERPNext's own lookup for the company on the posting date, so the fund company's July year
  works unchanged. A cancelled voucher keeps its number and is marked cancelled (a `*` `on_cancel` hook); an amendment gets a new
  number and the **reference number** of the voucher it amends; a credit note or a reversal refers to its original.
* **Backfill** (`register/backfill.py`, run by the patch `backfill_voucher_register` and by a button on the settings): numbers
  every posting voucher that has no entry, per company and fiscal year, in (posting date, creation, name) order, continuing
  from the counters so it can be repeated; fiscal years that have a closing document (a Period Closing Voucher or the
  account-closing entry) are Permanent, the others Temporary; the patch then turns the register on. Nothing is written to the
  vouchers.
* **Voucher Register** report (numbered documents with daily number, Jalali-ready date, voucher, total, status, state, reference;
  filters: fiscal year, number range, date range, voucher type, status, state; cancelled ones struck through) and **Voucher
  Register Check** (gaps, vouchers without a number, numbers without a voucher, counters that drifted).

### Tested

`register.test_register.run_all` (7 checks): one sequence 1-2-3 across a Sales Invoice, a Purchase Invoice and a Payment Entry,
daily numbers, the counter, no number for a draft, one entry for the many GL rows of a voucher, nothing numbered while the
register is off; a voucher rolled back gives its number back (the next one gets it); cancellation keeps the number and marks it
cancelled without a new entry, an amendment gets a new number referring to the old one, a credit note refers to its invoice; a
repost does not renumber; the sequence restarts on the first day of the next fiscal year with separate counters; the backfill
numbers in posting-date order, marks a cancelled voucher, repeats to zero, and new vouchers continue from the counter; the check
finds a gap, an unnumbered voucher, an orphan and a drifted counter, and the report honours its filters. **Rehearsal on the real
data** (inside a rolled-back savepoint, 14 seconds): the three companies were numbered 1..n without a gap and in date order in
every fiscal year — the Veresk company 782 vouchers in eight years (400 cancelled, 713 in years with a closing document), the
fund company 7,088 vouchers in its two July fiscal years (3,837 and 3,251) — and the check found nothing.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| The accounting document number runs 1, 2, 3 … through the fiscal year for the whole company, whatever the kind of document. | One sequence per company and fiscal year over every voucher type; the fund's July year has its own. |
| The daily number orders the documents of one day. | Counted per company and posting date. |
| A cancelled document stays in the book, marked باطل, and its correction refers to it (عطف). | State Cancelled keeps the number; the amendment, credit note and reversal carry the reference number. |
| Documents of a closed year are permanent. | Years with a closing document are Permanent from the backfill; the status gate itself is T1b. |

### Left in T1

T1b status actions and the guards on cancel, update after submit and the Tafsili Correction, with the changer role and reason;
T1c renumbering with a preview; T1d the journal and ledger columns, the «سند حسابداری» print, and a settings option for the
source voucher number as the reference.

## T1b + T1c — Status, the guards, renumbering (2026-10-20)

### Built

* **Status** (`register/status.py`): *Make permanent* over a fiscal year up to a date — a preview (documents, first and last
  number, whether the company's books balance up to that date) and a refusal when they do not; *close the fiscal year* makes
  every Permanent document Final (refused while any is temporary); *reopen* moves a range back, System Manager only, with a
  reason written to each entry's trail. Forward moves need the changer role (Accounts Manager unless the settings name another;
  System Manager always).
* **Guards.** `before_cancel` and `before_update_after_submit` on every document refuse a voucher that is no longer Temporary,
  naming its document number, fiscal year and status: a Final one always ("the fiscal year is closed: a System Manager must reopen
  it"), a Permanent one unless the user holds the changer role **and** gives a reason — the voucher form's "Cancel with a
  Reason" button (the register's trail records it; the entry keeps its number, marked cancelled). Imports, patches and
  migrations are not blocked. The **Tafsili Correction** checks the same rule per line (a changer for permanent, nobody for
  final) and writes a trail line on each permanent voucher it changes.
* **Renumbering** (`register/renumber.py`, مرتب‌سازی): the temporary documents above the last permanent number are given the *same
  set of numbers* in (posting date, creation, voucher) order — so no gap can appear — after a preview of how many change; permanent
  and final documents, and temporary ones below them, keep their numbers; the daily numbers of the affected dates follow; each
  change is in the trail with its reason. Two phases inside one transaction so a number is never held twice.
* **UI**: every submitted voucher shows "Document number N of <year> · status" on its form; the settings form has Period actions
  (make permanent, close the year, reopen, renumber with preview).

### Tested

`register.test_status.run_all` (5 checks): a period made permanent with its preview, a permanent voucher refused with its number
and the "reasoned change" hint, a manager who is not the changer refused naming the role, the reasoned cancel writing the reason to
the trail and keeping the number, a missing reason refused; the fiscal year closed (refused while temporary), a final voucher
refused even with a reason, only a System Manager reopens and only the chosen range; renumbering four back-dated vouchers into
posting-date order with the same numbers, daily numbers, trail, a second preview of zero, the gap check clean, permanent numbers
untouched and the changer role required; the Tafsili Correction free over a temporary voucher, allowed for a System Manager over a
permanent one, blocked for a non-changer, blocked for a final one even for the System Manager until reopened, and trailed; an
allowed-on-submit field edit free while temporary, refused once permanent and accepted with a reason.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| Documents are temporary (موقت) until the accountant makes them permanent (دائم); a permanent document is changed only by a supervising accountant, with a trace. | Same states; the changer role and the reason are enforced and kept in the trail. |
| After the year-end close the year is final (قطعی). | Final: nothing changes, not even by the changer, until a System Manager reopens with a reason. |
| Document numbers follow the dates (مرتب‌سازی اسناد) before they are made permanent. | Renumbering of the temporary tail in date order with no gap, preview and trail. |

### Left in T1

T1d: the journal and ledger columns for the register number, the «سند حسابداری» print, and the source-number-as-reference option.

## T1d — The accounting document print and the source number (2026-10-20)

### Built

* **Accounting Document print** («سند حسابداری»), a print format of the Voucher Register Entry, so it works for **every** voucher
  type: the document number, daily number, Jalali date, the voucher, the reference number and status; every live ledger row
  with the account number and name, the party, the Tafsili accounts as code and title, remarks, debit and credit; the totals,
  the amount in Persian words and three signature lines; a cancelled voucher is stamped. The voucher form has "Register → Print
  Accounting Document".
* **Source number as the reference number**: with the setting on, a voucher imported with an old-system number
  (`accounting_import_voucher_number`) carries it as its *reference* number, never as its document number, both when it is
  numbered and in the backfill.
* The backfill now also rebuilds reference numbers from the documents (amended-from, return-against, reversal-of).

### Tested

`test_register` gained a check (8 in all): the references of an amendment and a credit note rebuilt by the backfill, and an imported
journal's old number 4711 as the reference number while its document number stays its own. The print was rendered for a real
invoice (number, Jalali date, Tafsili codes and titles, totals, words).

### Left over from the design

The register number as a column of the journal and ledger reports: those reports are being changed in the working tree by the
owner, so the column waits for that work to land; the Voucher Register report and the print already show it.

---

# Track T2 — Party identity

## T2 — National code, legal entity ID, economic code, registration and postal code (2026-10-21)

### Built

`rahparvaz/party_identity/`: an "Iranian Identity" section on **Customer, Supplier, Employee and Shareholder** (an employee has no
legal fields) with the identity type (Iranian individual / legal entity / foreign national), the **national code** (کد ملی),
the **legal entity ID** (شناسه ملی), the **economic code** (کد اقتصادی), the **registration number** (شماره ثبت) and the **postal
code** (کد پستی). Each is validated on save by its own rule — the national code by its check digit (and never ten equal digits),
the legal entity ID by its check digit, the economic code by length (12 or 14, there is no public check digit), the postal code by
the format rules, the registration number as digits — and Persian digits and separators are read as plain digits. The type decides
what belongs to the party (an individual has no legal entity ID, a legal entity no national code, a foreign national nothing is
checked). The **Party Identity Check** report lists what is missing (information), invalid (error: a value that arrived without
the check), duplicated within a type (warning) and shared across types — a person who is both a customer and a supplier
(information, the hint for connecting the same Tafsili person).

### Tested

`test_checks` (pure, no database): known valid national codes (0084575948, 1234567891, 0499370899) in Latin and Persian digits and
with separators, invalid and all-equal codes, generated codes that validate and a changed digit that does not, generated legal
entity IDs, economic, postal and registration rules. `test_identity` (3 checks): the fields on all four doctypes, the
validation (valid, Persian digits, bad check digit, bad postal and economic codes, the type rules, foreign national, a supplier with
the same code as a customer), and the report (duplicates, missing, invalid, same person across doctypes, narrowing by type).

### Compared with Iranian practice

| Practice | This system |
|---|---|
| Tax filings need the buyer's national code or legal entity ID, and a wrong one is rejected by the tax system. | The check digit is verified when the party is saved. |
| The same person is often a customer, supplier and employee. | The report shows the shared national code, the hint the Tafsili connection dialog will use. |
| Foreign nationals and passports have other identifiers. | The type switches the national rules off. |

### Left

The Party Link between the person's customer, supplier and employee records and their one Tafsili account (B3's proposal) can now
use the shared national code; completeness gates on invoices above a threshold; the address postal code.


---

# Phase H — Year end

Design: `docs/design/year_end_design.md`.

## H2 — The year-end close: temporary accounts, اختتامیه and افتتاحیه (2026-10-21)

### Built

**Year End Closing** (company, fiscal year, next fiscal year, the profit-and-loss summary account, the retained-earnings
account, the closing/opening account, per-layer "carry to the next year" choices) with a preview and three steps that post
ordinary Journal Entries of at most 90 rows, each balanced against the step's account, tuple by tuple:

1. **Temporary accounts** (بستن حساب‌های موقت, Journal Entry type *Account Closing Entry*): every income and expense account,
   per party, cost center, project and Tafsili tuple, closed to the profit-and-loss summary; then the summary closed to
   retained earnings.
2. **Permanent accounts** (اختتامیه, type *Closing Entry*): every balance-sheet balance — account, party, dimensions and the whole
   Tafsili tuple, foreign-currency accounts in their own currency at the ledger's exact rate — reversed against the
   closing/opening account.
3. **Opening** (افتتاحیه, type *Opening Entry*, `is_opening`): the closing reversed on the first day of the next year, without
   the layers the company chose not to carry (rows that become equal are merged).

Each step ties itself out and rolls back on a failure: the income and expense accounts and the summary are zero after step 1,
the balance-sheet accounts and the closing/opening account after step 2, and the opening reproduces the closing per account,
party and carried tuple. **Reverse** cancels the vouchers last first; once the voucher register has made the year final the
reversal is refused (the guard of T1b). The closing rows repeat the tuples of the ledger rows they close exactly, whatever
today's Tafsili rules say (the ledger check is skipped for them; the preview lists the rows the current rules would refuse, so
the company can correct them first). The document kinds the reports already know (account closing, closing, opening) are what
the vouchers are, so every statement can include or exclude each.

### Tested

`year_end.test_year_end` (4 checks) on a test year with income 1,000, a purchase of 400 and a receipt of 600: the preview, step 1
leaving income, expense and summary at zero and the profit of 600 in retained earnings with each cost center's Tafsili account
closed separately and the vouchers of subtype Account Closing Entry; step 2 leaving the receivable, payable and retained
earnings at zero and Closing Entry vouchers; step 3 reproducing the receivable 400 (with its person), the payable and the profit
on the first day of the next year as Opening Entry vouchers, and the closing/opening account at zero over the whole run; the order
of the steps enforced; chunks of two rows with a layer not carried (two customers' rows on the same receivable merge per person)
and the closing/opening account netting to zero across every chunk; the reversal restoring the ledger exactly, and a final year
refusing it; refusals (the same account twice, a fiscal year of another company, a step out of order). **Rehearsal on the real
companies** (in rolled-back savepoints, the next year created for the occasion): the fund company's open year 1404-1405 — 354
income and expense rows (net −5.17 trillion rial) closed in 5 vouchers in 8 s, 825 balance-sheet rows (41 trillion debit)
closed in 10 vouchers in 8 s and opened in 10 vouchers in 5 s; the Veresk company's year 1405-1406 — 21 and 46 rows, a few
seconds; every tie-out passed. The years that were imported already closed report "nothing to close". Found on the way: the
step's amount column was a currency column too small for tens of trillions of rials (now a long integer), and ERPNext
refuses to create accounts in a child company (the Veresk company is a child of the fund company).

### Compared with Iranian practice

| Practice | This system |
|---|---|
| The temporary accounts are closed to خلاصه سود و زیان and that to سود و زیان انباشته by a closing document. | The same two documents, dated the last day, with the cost-center and project detail kept row by row. |
| The اختتامیه closes every permanent account to zero; the افتتاحیه opens them on the first day, تفصیلی by تفصیلی. | Steps 2 and 3, per account, party and Tafsili tuple, with a per-layer choice of what the new year carries. |
| The opening is checked against the closing. | The tie-out per account, party and carried tuple; a failed check posts nothing. |
| A closed year is not touched. | The register's Final status refuses the reversal. |

### Left in H

H3: the foreign-currency revaluation step before step 1 (ERPNext's Exchange Rate Revaluation), the memorandum balances carried by
their own opening, and the option of ERPNext's Period Closing Voucher as an alternative.


---

# Phase J — Reports

## J2a — The person card (2026-10-21)

### Built

**Person Card** (script report, `person_card/card.py`): choose a Tafsili account (a leaf of a person group) or a party and a date,
and the card shows everything the books know about that person across their roles — **Tafsili accounts** (every leaf connected to
the person), **Roles** (the customer, supplier, employee and shareholder records connected to the leaf, plus any other party that
carries the same national code or legal entity ID, so a customer who is also a supplier appears once), **Identity** (the
national code, legal entity ID, economic, registration and postal codes of each role), **Balances by Account** (the person's
ledger postings by account — the Moein level — with a total), **Open Invoices** (outstanding sales and purchase invoices with the days
overdue) and **Open Cheques** (received and issued, in hand, in collection, returned or issued). From either side the card
finds the other: the party masters of a leaf, the leaves of a party, the roles sharing an identity number.

### Tested

`person_card.test_card` (1 check with many assertions): a customer and a supplier with the same national code, a sales invoice, a
purchase invoice and a received cheque — from the customer's Tafsili account the card shows both roles and the national code, the
receivable (1,000 less the 300 cheque), the payable and the notes account for the person, the totals consistent, both open
invoices and the open cheque; from the supplier the same person; a person with no identity number is just their own party; the
date leaves later postings out; a missing person is refused; the report wrapper adds the section headers and columns.

The slice adds a read-only report and changes no existing code, so the full suite was not repeated; the new check and the report
wrapper were run.

### Compared with Iranian practice

| Practice | This system |
|---|---|
| The accountant opens a person's «کارت حساب» to see what is owed, what is due and which cheques are out. | One card per person across receivable, payable, employee and shareholder roles, with the cheques. |
| A person who is both customer and supplier is netted in the settlement. | The roles share one national code and one card; the net is the sum of the account balances. |

### Left in J2

Aging by person including cheques, the Tafsili trial balance by level and the layer × layer pivots, cost-center and project
results, bank balances per bank leaf, balance-confirmation letters and the Iranian cash-flow statement.
