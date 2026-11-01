# Tafsili design v2.2 (consolidated, reviewed)

Status: **design reviewed twice, implementation not started** (2026-10-20). This is the single source of
truth for what is built and what will be built. It supersedes decisions 13 to 15 of `archive/tafsili_design.md` and
section 4.3 of `tafsili_roadmap.md` (the roadmap keeps the phase plan). What exists today stays valid; what
changes is marked **new** or **changed**. The completion rules of section 4 are also written as an
executable model, `tafsili_completion_model.py` (68 cases, all passing), which becomes the unit-test seed.

How it was reviewed: my own first pass (code probes, benchmarks, a hand-walk of every flow), a second pass by
three independent reviewers who had not seen the reasoning (an ERPNext/Frappe red team that also queried the
live database, an Iranian accounting-practice reviewer, a logic-and-consistency reviewer), and an executable
model of the central algorithm. Section 12 lists what they found and what changed; 2.2 incorporates the
technical review (an automatic marker on stored values, numbering without locks, a durable refusal log,
safer constraints, post-submit edits, immutable-ledger reversals).

## 0. Mind map

```
TAFSILI
│
├─ A. CONFIGURATION — owned by the company; nothing forced, nothing created without an act of the company
│   ├─ Type (global vocabulary; a TEMPLATE, new): General · Person · Employee · Cost Center · Project ·
│   │     Bank Account · Item · Warehouse · Asset · Department · …user-made types
│   │     └─ a type = a name + a list of connectable master doctypes; copied into a group when it is made
│   ├─ Group (per company): code, title, type (a label), disabled; code numbering
│   │     └─ one row per connectable master (changed): default group for this master? · title follows ·
│   │          voucher behavior (Fill and check | Fill only | Off)
│   ├─ Leaf (per group): code, title, disabled, references (many masters → one leaf; one leaf per master
│   │     per group)
│   ├─ Account: layer 1..N → mandatory · default leaf (new) · "if the row's master has no Tafsili account"
│   │     (refuse | use the default | leave empty) (new) · fill the only possible leaf (new, manual groups
│   │     only) · targets in an order (group + scope + listed leaves)
│   └─ Settings: maximum layers
│
├─ B. CONNECTING MASTERS AND LEAVES — always an explicit choice (automatic creation is a later option)
│   ├─ master → leaf: a dialog after the first save: None | New in the default group | Existing
│   ├─ leaf → master: the mirror dialog after a new leaf: None | Link existing master | Create a master
│   │     (created at once when a name is enough, otherwise the master's own form, prefilled and linked)
│   ├─ bulk: connect many · create masters from leaves · link by title / identity · disconnect many
│   ├─ lifecycle: rename · title · delete · merge · company change · re-hire · relink
│   └─ guards: unique in the database · one leaf per master per group · moves and merges
│
├─ C. POSTING
│   ├─ rule engine (built): leaf_allowed · check_values
│   ├─ completion (new): typed value kept (contradiction checked) → derived from the row's master (an
│   │     automatic marker lets copies, amendments and splits recompute) → per-layer rule for a master with
│   │     no account → default leaf → refuse with an action
│   ├─ sources: party · cost center · project · bank account (strong from the voucher, weak from the account)
│   ├─ where: A voucher validate (store) → B get_gl_dict (copy) → C GL Entry before_validate (system rows,
│   │     also on repost) → validate (check; skipped for reversals and reposts)
│   └─ special rows: merge key · cost-center allocation · period closing · stock pairs · memorandum
│
├─ D. SCREENS
│   ├─ voucher cells: code typing (with or without the slash) · derived fill · lock · mandatory mark ·
│   │     quick create · saved layouts · copy the row above
│   ├─ account layer editor · type / group / leaf forms · the two dialogs
│   └─ fast keyboard entry (its own track)
│
├─ E. INTEGRITY AND CORRECTION
│   ├─ unique constraints · optimistic code numbering with retry · savepoints around side effects
│   ├─ guards: account merge, master merge, used leaf, layer in use, default leaf, group company
│   ├─ Tafsili Correction document (new, early): replace · merge · move on posted vouchers, audited
│   └─ health checks (advisory)
│
├─ F. REPORTS: Iranian books read GL only · every level ties to the Moein (remainder row)
├─ G. ADMIN: permissions · audit · import/export by code · performance · upgrade contract tests
└─ H. TRACKS AROUND TAFSILI (own designs, needed to go live): voucher register (numbers, status, print) ·
       party identity · fast entry · cheques · legal books · year-end   → tafsili_roadmap.md
```

## 1. Principles

0. **The company decides, the system forces nothing.** Layers, groups, scopes, mandatory flags, default
   leaves, which masters a group connects to, and every setting below are company configuration. There are no
   system-wide rules that prevent or require a Tafsili for a type of account. Nothing that is the company's
   structure (group, layer, leaf, connection) is created without an explicit act of that company. The
   vocabulary shipped with the app (the types, like the roles and units of measure) is not structure: it does
   nothing until a group is made from it. Templates and tools are offers.
1. **Explicit over automatic.** A master and a leaf are connected by someone's choice. Automatic creation is a
   later opt-in setting, never the default.
2. **One rule engine.** Screens, hooks, reports and tools call the same functions.
3. **Stored values are what posts.** A voucher that has Tafsili columns stores the derived values when it is
   saved, so the screen shows them and a repost reproduces them. Rows the system builds itself (round-off,
   exchange, closing, vouchers without columns) are derived from their keys when posted and again when
   reposted. Already posted history never changes by itself.
4. **Refuse only what the company's own configuration implies**, and say what to do (a message that names
   the missing piece, with a button where one step fixes it and the user may take it).
5. **Posted history does not change by itself.** Cancellation copies rows; tightening a rule never
   invalidates postings; stored values stay. The one way a repost can change a leaf is a row that was
   derived rather than stored, after its master was relinked, so relinking warns.
6. **Integrity lives in the database as well as in code**: unique constraints, optimistic numbering with a
   retry, savepoints around side effects.
7. **Never block unrelated work.** A failure to create or update a leaf never fails the save of a customer,
   an employee or a voucher that does not need it (validation-type failures only: a deadlock or a lock timeout
   still fails the save, because the database has already rolled the transaction back).
8. **Failures are visible where they can be and prevented where they cannot.** An interactive refusal reaches
   the screen with an action. ERPNext's scheduled and batch jobs (deferred accounting, depreciation, POS closing,
   subscriptions, payment reconciliation, payroll) catch errors, roll back and log, and our hook cannot change
   that: for system documents the answer is prevention (derivation, default leaves, a pre-flight check when a
   layer becomes mandatory) plus a durable `Tafsili Refusal Log` written after the rollback and listed by the
   health check.
9. **Stay on documented hooks**, and pin every ERPNext internal we rely on with a contract test.

## 2. Data model

### 2.1 Existing (built)

* `Tafsili Settings.max_layers` (default 4, hard maximum 8); the columns `tafsili_1..N` on GL Entry, Journal
  Entry Account, Sales Invoice Item, Sales Taxes and Charges, the memorandum rows and ledger; header columns
  `receivable_tafsili_n` (Sales Invoice) and `payable_tafsili_n` (Purchase Invoice).
* `Account Tafsili Layer / Target / Leaf` (three flat tables on Account): layer number and `mandatory`; group,
  scope (All Leaves, Only Selected, All Except Selected) and listed leaves. One rule function `leaf_allowed`;
  `check_values`; `layer_in_use`; `leaf_in_use`.
* `Tafsili Group` (company, code, title, disabled; `TFG-` series; the company cannot change) and `Tafsili
  Leaf` (company, group, code, title, disabled, `references`; `TFL-` series; a leaf that anything uses cannot
  change group or company), codes digits only, displayed `group/leaf`.
* The GL Entry validate hook (authoritative), Journal Entry validate, Sales/Purchase Invoice header rows, the
  posting extension with the row-account match.

### 2.2 New and changed

**`Tafsili Type`** (new, global, a template)

| Field | Meaning |
|---|---|
| `type_name` | the name (shown in the user's language for shipped types) |
| `type_key` | stable internal key of a shipped type (person, employee, cost_center, …); empty for user types |
| `description`, `disabled` | |
| `masters` | table `Tafsili Type Master`: `master_doctype`, and for a doctype the app does not know: `company_field`, `title_field` (all optional) |

Shipped types (vocabulary only): **General** (no master), **Person** (Customer, Supplier, Employee,
Shareholder), **Employee** (Employee), **Cost Center**, **Project**, **Bank Account**, **Item**, **Warehouse**,
**Asset**, **Department**. The company can edit them and create more; a shipped type cannot be deleted. **A
type is a template**: making a group copies the type's master list into the group's rows; editing a type
afterwards changes nothing that exists. The type stays on the group as a label (filters, "add every group of
type X").

**`Tafsili Group`** (changed)

| Field | Meaning |
|---|---|
| `tafsili_type` | link; default General |
| `masters` | table `Tafsili Group Master`, one row per connectable master doctype; a row cannot be removed while a leaf of the group references that doctype; any doctype in the registry (2.4) or a custom one can be added |
| `code_mode` | Auto number (default) or Manual |
| `code_start`, `code_width` | first number for Auto number; zero padding (0 = none) |
| `master_doctype` | removed (never used) |

A **manual group** is one with no master rows, or whose rows are all Off.

`Tafsili Group Master` row:

| Field | Meaning | Default |
|---|---|---|
| `master_doctype` | | from the type |
| `default_for_company` | this group is where **New** goes for masters of the doctype; at most one group per company and doctype (hidden `default_key` (the company and the doctype joined with a slash) when ticked, NULL otherwise, unique; a test asserts that Frappe stores NULL and not an empty string for an unset Data field, otherwise a small `Tafsili Master Default` table with a plain unique key takes its place); the box is ticked on a new group for each doctype of its type that has no default group in the company yet, and can be unticked | see left |
| `title_follows` | the leaf title follows the master's title when that changes, if the leaf has exactly one reference | on |
| `voucher_behavior` | **Fill and check** (fill an empty cell, refuse a contradiction), **Fill only** (fill an empty cell, accept what is typed), **Off** (this connection is ignored: the group behaves as a manual one); shown only for doctypes that have a resolver | Fill and check |

Disabling a group clears its default boxes (with a notice), takes it out of the dialogs, and makes its leaves
unusable for new postings (what a "disabled" flag is expected to mean; today only the leaf's own flag is
checked); history stays.

**`Tafsili Leaf`** (changed)

* `leaf_code` is not mandatory on the form: in Auto number mode it is allocated on insert (the next number
  after the group's highest `code_number`, read without a lock, inserted under a savepoint and retried with the
  next number when the unique index refuses it; the legacy groups on this site go up to 1,100,428 and simply
  continue from their highest); a code the user types is
  kept. Codes stay text (leading zeros are real: 3 leaves and 4 groups on this site have them).
* A code (leaf or group) can be changed after use: reports read it live, printed vouchers keep the text they
  were printed with, the change asks for confirmation and is audited (`track_changes`).
* New hidden `code_number` (the code as an integer; at most 15 digits) with index `(tafsili_group,
  code_number)`: ordering and prefix search without casting every code.
* `references` rows carry a hidden `tafsili_group` (maintained from the leaf) so that uniqueness and the
  derivation lookup are one index.
* The stale `full_code` and `group_code` columns and their indexes (left from the old model) are dropped.
* New leaves are **named at random**, not by the `TFL-` series: the series row is read for update and held to
  the end of the transaction, which serialises every master save and every bulk batch that creates a leaf
  (and fails under MariaDB's snapshot isolation when another user committed the series after our read). Names
  that exist stay. Codes are what people read.
* The `tafsili_group` of a reference is mandatory and normalised (an empty string becomes NULL).

**`Account Tafsili Layer`** (changed): `default_leaf`; `if_master_has_no_leaf` (Refuse, Use the default
leaf, Leave empty; blank = Refuse for a mandatory layer, Leave empty for an optional one); `auto_fill_single`
(on by default: fill the only possible leaf, only for a layer whose groups are all manual). A default leaf is
validated (allowed by the layer, enabled, of the account's company) and is counted by `leaf_in_use`: it
cannot be disabled or moved while some layer names it.

**The automatic marker** (new): the posting rows of vouchers that carry Tafsili (Journal Entry Account, Sales
Invoice Item, Sales Taxes and Charges, later the others) and the invoice headers get a hidden integer
`tafsili_auto` (bit n set = layer n was filled by completion). It is **not** `no_copy`: a copy or an amendment
carries it, and completion then recomputes the automatic cells instead of mistaking them for typed ones.
Typing in a cell clears its bit. GL Entry gets no column: the bits and a snapshot of the keys travel in the
GL dict only (4.3).

**`Tafsili Connection Skip`** (new): (company, master doctype, master name, user) written when someone
chooses **None** in the dialog, so "connect many" and the health check do not list that master again. Esc
writes nothing ("later").

**`Tafsili Sync Log`** (later, with automatic creation).

**`Tafsili Refusal Log`** (new, system-written): one row per Tafsili refusal at the GL (company, voucher type
and name, account, layer, message, user, time, the job if any), written **after the rollback** by a callback
(`frappe.db.after_rollback`) or a separate connection, so that a refusal inside a scheduled or batch job leaves
a record the health check lists.

### 2.3 Database constraints and indexes (new)

| Constraint | Reason |
|---|---|
| unique `Tafsili Group (company, group_code)` | today only validated; a race can duplicate |
| unique `Tafsili Leaf (tafsili_group, code_number)` | the same, and "01" and "1" are the same code |
| unique `Tafsili Leaf Reference (tafsili_group, reference_doctype, reference_name)` | one master has at most one leaf per group; many masters may share a leaf |
| index `Tafsili Leaf Reference (reference_doctype, reference_name)` | the derivation lookup |
| unique `Tafsili Group Master (default_key)` | one default group per company and doctype (NULLs allowed) |

Checked on the live data: no duplicate group or leaf code, also numerically, so they can be added safely.
The constraints are created in the doctype modules' `on_doctype_update` (the way ERPNext creates the unique
key of `tabBin`; composite indexes survive `bench migrate`), after a duplicate scan in a `pre_model_sync`
patch that fails the migration with a list instead of half-applying (`add_unique` commits first and stops on a
duplicate); `after_migrate` is not used for them, because an exception there skips the later hooks. A NULL
part bypasses a unique key and an empty string collides, so the columns involved are mandatory or normalised.
Frappe's own duplicate message names only the first column of a composite index, so our code throws its own
message and clears the last one.

### 2.4 Registry of masters the app knows

A table in code, extended by a hook for other apps and by the type form for custom doctypes. Eligibility
mirrors ERPNext's own rules for what can be posted to.

| Master | Company field | Title field | Eligible | Identity fields | Resolver (derives from) |
|---|---|---|---|---|---|
| Customer | none (global) | customer_name | all | tax_id | party |
| Supplier | none | supplier_name | all | tax_id | party |
| Shareholder | `company` (mandatory) | title | all | — | party |
| Employee | `company` | employee_name | all | — (the payroll design adds national id) | party |
| Cost Center | `company` | cost_center_name | `is_group` = 0 | — | `cost_center` |
| Project | `company` (mandatory) | project_name | all | — | `project` |
| Bank Account | `company` | account_name | `is_company_account` = 1 | — | `bank_account`; the account's Bank Account (weak) |
| Item, Warehouse, Asset, Department | per ERPNext (Item global, the others per company) | item_name, warehouse_name, asset_name, department_name | non-group, non-template | — | none yet (connectable; derive in the stock/asset phases) |

Hooks: explicit `doc_events` for the registry doctypes; custom doctypes in types go through one cached lookup
per request, and any `"*"` handler returns before any I/O (ERPNext's own `"*"` handler already costs a Redis
read per validate).

A global master is connectable in every company that has a connectable group; a per-company master only in
its own company. Resolvers look for the master's leaf in the **posting company's** groups whatever the
master's own company is (a settlement posted in the old company after a transfer still finds its leaf).

## 3. Connecting masters and leaves

### 3.1 Master to leaf: the dialog

After a new master is saved for the first time (the full form, where `frm.is_new()` is remembered in `before_save`; the quick-entry dialog through
`process_after_insert`, because the branch for a master created from a link field skips the after-insert
callback and Customer and Supplier share one quick-entry class; and when a per-company master's company
changes, for the new company) the user sees one dialog with
one block per company that has an enabled group connecting the master's doctype (a customer is global, so
two companies give two blocks). A company without such a group gets no block.

* **None**: nothing is created; a `Tafsili Connection Skip` records the decision.
* **New** in the company's default group (a drop-down offers the other enabled groups connecting the doctype):
  the code is allocated when the dialog is saved, the title is the master's title. For a customer or supplier
  the dialog also shows the one choice that matters, the type (Company, Individual, Partnership).
* **Existing**: a picker over the leaves of the enabled groups that connect the doctype, **similar titles
  first** (compared after Persian normalization: ی/ي, ک/ك, digit forms, ZWNJ, spaces). A leaf already
  connected to a master of the same doctype is shown as such and needs a confirmation ("belongs to Employee
  E1: the same person?"): a re-hired employee is a new record for the same person and may share the leaf.

The preselection is New when the company has a default group, otherwise None. **Esc means later**. A user
without create permission on Tafsili Leaf sees None and Existing only. A button "Tafsili account" on the
master form opens the same dialog later, shows the current connection, and changes it (3.3). A master started
from a leaf (3.2) is connected when first saved and does not show this dialog.

### 3.2 Leaf to master: the mirror dialog

After a new leaf is saved in a group that has master rows (the leaf form, and the quick create of a leaf from a
voucher cell) a dialog offers: **None**, **Link an existing master** (the doctype among the group's rows, then the
record; a master already linked to another leaf of the group is refused with a pointer to that leaf), or
**Create a master** (the doctype among the group's rows):

* if all the master's mandatory fields are satisfied by its own defaults plus the leaf title (a customer or
  supplier: name and type; group and territory are optional and come from the global defaults of the selling and
  buying settings, which may be empty), it is **created
  at once**, with the checkbox "open the form afterwards" (off; the user's choice is remembered);
* otherwise (an employee needs gender, birth and joining dates; a cost center a parent; a bank account a bank;
  an item a group and a unit; …) the master's **own form opens** (Frappe's quick entry when the doctype has
  one, the full form otherwise), prefilled with the leaf's title and already linked; the link is made when
  the form is saved.

A leaf in a manual group, or without a master, is normal. A similar existing master is shown **before**
anything is created, never matched silently. The same actions are available later on the leaf form.

### 3.3 Lifecycle

| Event | Behavior |
|---|---|
| Linking a master to a leaf | changes no title and no state; "follow" acts on later changes |
| Master renamed (document name) | Frappe updates the dynamic link in the references (`rename_dynamic_links`, which uses a doctype list cached for 12 hours: the first reference of a new doctype clears that cache); an `after_rename` hook re-titles the leaf when the master is named by its title (a customer named by Customer Name: every rename is a title change). Changes ERPNext writes with `db_set` fire no hook; the health check lists leaves whose title is stale |
| Master's title changes | the leaf title follows if `title_follows` and the leaf has exactly one reference; a title edited by hand is overwritten at the next master change |
| Master disabled or enabled | nothing (ERPNext itself refuses postings to a disabled customer or supplier); the health check lists leaf/master mismatches |
| Master deleted | its reference goes; the leaf stays (listed as a leaf with no master) |
| Master **merged** into another (ERPNext `rename_doc(merge=1)`) | refused with a clear message if both have a leaf in the same group and the leaves differ (the unique index would otherwise reject it); if both reference the same leaf the duplicate reference is removed and the merge proceeds; if only one has a leaf its reference moves to the survivor |
| Per-company master changes company | the dialog for the new company; the old leaf keeps its history |
| Re-hired employee | **Existing** with the confirmation of 3.1 |
| Connection changed or removed while postings use the leaf | allowed with a warning: stored values keep their leaf; rows derived at posting (system rows, vouchers without columns) will follow the new connection at a repost |
| A leaf moves group or company | refused when anything uses it (built); an unused leaf may move and its references follow |
| A wrongly grouped used leaf | the Tafsili Correction document (section 7) |
| Group disabled | 2.2 |

### 3.4 Bulk tools

* **Connect many**: from a master list (a filter "no Tafsili account", skipping recorded None) or "all not
  connected" → choose the group (and for customers or suppliers the type to create) → preview → background
  job in batches with a log and retry. A different group per run (individuals, legal entities).
* **Disconnect many**; **Create masters from leaves** (customers and suppliers, the doctypes that need only a
  name; others are listed for one-at-a-time); **Link by title or identity**: proposes pairs (normalized title;
  the doctype's identity fields) for confirmation, nothing linked without a click. **Party Link**: where
  ERPNext records that a customer and a supplier are one party, the dialog proposes the existing leaf.
* **Excel import and export by code** (`group/leaf`, codes as text) for leaves and their connections.

### 3.5 Later: automatic creation

An opt-in `when_created` setting per default group row (Ask by default; Automatically creates the leaf in the
default group when a master is created without a dialog, for imports, POS, API), with a background queue, the
sync log and an optional match filter on a master attribute (customer type). Not in the first delivery: the
dialogs, "connect many" and the refusal with its button cover the cases.

### 3.6 What a connection means for postings

Only a connected leaf can be derived. A leaf typed by hand is accepted when the layer allows it and it does
not contradict the row (4.2 step 2). A connection never changes what an account accepts.

## 4. Posting

### 4.1 The rule engine (built)

`leaf_allowed` and `check_values`: no value in a layer the account lacks; mandatory layers filled; the leaf
exists, is enabled, belongs to the voucher's company, its group is enabled and the layer allows it.
Tightening a rule never invalidates postings.

### 4.2 Completion (new)

`complete(company, account, explicit, context, stage)`; `context` is what the row knows: `party_type`, `party`,
`cost_center`, `project`, `bank_account`, and later `item`, `warehouse`, `asset`. A cell is **typed** (entered
by a person or a program) or **automatic** (filled by an earlier completion: its bit in `tafsili_auto`). Per
layer, in order:

0. **Automatic values are recomputed.** An automatic cell is treated as empty (a copy, an amendment, a relink
   or a split changed what it was derived from) and the steps below run; if nothing fills it, it is emptied.
   A value in a layer the row's own account lacks is **refused at stage A** (a user error) and **dropped at
   stage C** (a copy made by ERPNext, for example an offsetting row).

1. **Candidates.** For each target group of the layer, in the account's target order, and each master doctype
   the group connects (behavior not Off): the doctype's **resolver** reads the context. A **strong** source is
   a field of the row (party, cost center, project, the voucher's bank account); a **weak** one is looked up
   from the account (the account's single company Bank Account: `Bank Account.account` is unique in ERPNext).
   The candidate is the master's leaf in that group, or none. At stage A a cost center that has an active
   allocation is skipped (the allocation splits the row later), and stage C derives each part.
2. **Typed value** (a cell without the automatic bit): kept, unless it contradicts the row, for a group whose behavior is Fill and check and a
   **strong** candidate: (a) the typed leaf is connected to a master of the candidate's doctype and none of
   those references is the row's master, or (b) the typed leaf is in the candidate's group and the candidate
   has a different leaf. A weak source never contradicts.
3. **Otherwise the first candidate with a leaf that the layer allows** (Fill and check or Fill only) fills
   the cell. A candidate whose leaf the layer does not allow is skipped, so a later group is tried.
4. **Otherwise, if a master resolved but has no usable leaf** (a weak source without a leaf is no source), the
   layer's **`if_master_has_no_leaf`** decides: Refuse ("Ali has no usable Tafsili account in اشخاص: create
   or connect it", with the button where the user may take it), Use the default leaf, or Leave empty (an
   optional layer only).
5. **Otherwise (no master resolved)**: the layer's default leaf if set; else the only possible leaf, if
   `auto_fill_single` and every group of the layer is manual (possible = enabled, same company, group enabled,
   allowed by the layer); else a mandatory layer is refused ("layer 2 of account X is mandatory and nothing can
   fill it"), an optional one stays empty.
6. The values go through `check_values`.

The server **fills empty and automatic cells** and sets their automatic bit; it never overwrites a typed value
(typing in a cell clears its bit; the browser also re-derives an automatic cell at once when the party, cost
center or project changes). Reverse help (the user picks a person leaf on a Receivable row and the grid
proposes the party) is a browser convenience, not a server rule; if a server-side fill is ever added it must run
in `before_validate`, because ERPNext's Journal Entry validates the party first.

### 4.3 Where it runs

| Step | Where | What |
|---|---|---|
| A. Voucher | `validate`, after the controller's own validation, for every voucher with Tafsili columns (the reverse party fill, the only reason to run before ERPNext's party check, is browser-only): Journal Entry rows and memorandum rows, invoice headers, item and tax rows, later Payment Entry sides and deductions, expense claims, … | `complete` at stage A for each row, values **stored on the voucher** with their automatic bits; a friendly row-level message. Memorandum rows (no party, cost center or project): typed or default only |
| B. `get_gl_dict` | every posting doctype through `extend_doctype_class` | copies the stored values to the GL row only where that row's account **has the layer and accepts the leaf** (an invoice item's inventory and cost-of-sales rows, the two rows of a deferral release), with the automatic bits and a snapshot of the keys they were derived from (party, cost center, project, account) in the GL dict, not persisted; later, row-context derivation (stock ledger entry, asset) |
| C. GL Entry `before_validate` | every GL row (also on submit and repost) | `complete` at stage C with the keys on the GL row: fills what is still empty (round-off, offsetting, exchange, closing rows, vouchers without columns), **recomputes the automatic cells only when the GL row's keys differ from the snapshot** (a cost-center allocation part, an offsetting row), and drops a value in a layer the row's account lacks. At a repost it fills and **never refuses** (a stock repost has no per-voucher error handling, so an exception would abort the whole repost). Skipped for a cancellation reversal |
| check | GL Entry `validate` | `check_values` (built); a refusal writes the Tafsili Refusal Log after the rollback. Skipped for reversals (`is_cancelled`, and in the immutable-ledger mode the ordinary rows whose remarks start "On cancellation of", which the ledger report already recognises) and for the three flags ERPNext's reposts set (`through_repost_accounting_ledger`, `through_repost_item_valuation`, `gle.flags.from_repost`); **not** skipped by an import (Data Import does not set our flag): only our own importers may set `skip_tafsili_validation` |

A Journal Entry of more than 100 rows is submitted by ERPNext in a background job (`queue_submission`), so a
refusal found only at the GL would appear as a failed job: step A therefore runs the same `complete` as step C
on every row at validate time.

### 4.4 Special cases

* **Merge key**: Tafsili is not part of it. A row that carries a layer is kept apart (`_skip_merge`).
  Derivation from party, cost center and project (all in the key) can be completed on the final GL row; item,
  asset and warehouse cannot, so they are derived while the row is built.
* **Cost-center allocation** deep-copies the voucher's rows after it built them: stage A skips an allocated
  cost center (the layer stays for stage C); the copies carry the automatic bit and the key snapshot, so stage C
  recomputes each part from its own cost center. A leaf typed for the pooled center reaches every part and is
  refused at C as a contradiction.
* **Offsetting rows** (an Accounting Dimension that posts balancing entries copies the row and swaps the
  account): stage C drops values in layers the new account lacks and recomputes the automatic ones.
* **Repost**: stage C runs again and fills what is empty; a stored value stays while the keys are unchanged;
  the check is skipped and never refuses. Rows derived at posting follow the current connections (3.3).
* **Post-submit edits**: cost center and project are editable on a submitted Journal Entry and trigger a
  repost, but `validate` does not run. A `before_update_after_submit` hook runs stage A on the rows (recomputes
  automatic cells, refuses a contradiction) before ERPNext reposts; a typed Tafsili is changed through the
  correction document (section 7), because ERPNext does not repost on a change to those columns.
* **Deferred revenue and expense** release builds both its rows from the item row: step B carries the item's
  leaf only to the row whose account has the layer and accepts the leaf, and stage C completes the other.
* **Payment Ledger / outstanding**: keyed by party; the person leaf is derived from the party and the party
  is never changed after the ledger map is built.
* **Period Closing Voucher**: groups by cost center, project and dimensions. Until it is made Tafsili-aware
  (phase H) the derivable layers are filled at C and typed layers are not carried.
* **Stock vouchers**: both sides of a pair share one child row and a Stock Entry row has two warehouses, so
  warehouse and item come from the Stock Ledger Entry, never from the row.
* **Memorandum ledger**: not part of the GL; completion at step A, the posting code writes the stored values,
  no GL authority applies.

## 5. Screens

### 5.1 Voucher grids (built, plus new)

Built: inline columns filtered by the row's account; read-only where the account lacks the layer; mandatory
marked; typed code, Persian digits, a title or code-and-title resolve; a value the layer does not allow is
refused and cleared; saved column layouts show the layers the company uses.

New: derived fill when party, cost center, project or account changes; the single-leaf fill with the same
rule as the server (`auto_fill_single`, manual groups only); **codes typed with or without the slash**
(`1015` finds group 10, leaf 15, and every other split of the digits, listed); **quick create of a leaf from a
cell** for a group the layer accepts (not under Only Selected), which ends in the dialog of 3.2; "copy the
Tafsili of the row above"; the refusal message carries its button. Keyboard-speed entry is its own track.

### 5.2 Forms

* **Tafsili Type**, **Tafsili Group** (type, master rows prefilled from the type, code numbering, a button
  "Connect all unconnected masters…"), **Tafsili Leaf** (code, title, references, the two actions).
* **Account**: the layer editor gains the default leaf, the "if the row's master has no Tafsili account"
  choice, the single-leaf option, an ordering handle for the targets, and a button "add every group of type X".
* **Masters**: the "Tafsili account" button and the dialog; the list filter "no Tafsili account".

### 5.3 Wireframes

The dialog after saving a new customer:

```
 Tafsili account for «Ali Rezaei»                                   ×
 ─────────────────────────────────────────────────────────────────
  Company: شرکت الف
     ○ None
     ● New in  [ اشخاص ▾ ]     code 1015 (assigned on save)   title Ali Rezaei
                Type [ Individual ▾ ]
     ○ Existing [ search by code or title…            ▾ ]
          similar: 01/15 – Ali Rezaei  (not connected to a customer)
  Company: شرکت ب          no group connects customers — nothing to choose
 ─────────────────────────────────────────────────────────────────
                                                   [ Later ]  [ Save ]
```

The leaf dialog after a new leaf in a connected group:

```
 Master for «Mohammad» (01/20)                                      ×
 ─────────────────────────────────────────────────────────────────
     ○ None
     ○ Link an existing master    [ Customer ▾ ] [ search…          ▾ ]
     ● Create a master            [ Supplier ▾ ]      ☐ open the form afterwards
          similar: Supplier «Mohamad» exists — link it instead?
 ─────────────────────────────────────────────────────────────────
                                                   [ Later ]  [ Save ]
```

The group form:

```
 Tafsili group   01 – اشخاص          Company شرکت الف      Type [ اشخاص ▾ ]   ☐ disabled
   Code numbering  ● Auto number  start 1001  width 0     ○ Manual
   Connectable masters                    default?   title follows   behavior
      Customer                              ☑         ☑              Fill and check
      Supplier                              ☑         ☑              Fill and check
      Employee                              ☐         ☑              Fill and check
                                                  [ Connect all unconnected masters… ]
```

### 5.4 Correcting a submitted voucher's Tafsili

See section 7: a Tafsili Correction document, not an edit of the voucher.

## 6. Integrity, concurrency, failures

* **Numbering** is optimistic and holds no lock: the next number after the group's highest `code_number` (a
  plain read), inserted under a savepoint, retried with the next number when the unique index refuses it. The
  server runs MariaDB with repeatable read and snapshot isolation, where a locking read of a row another user
  committed after our read fails (error 1020) and a retry in the same transaction cannot succeed, which is why
  the design avoids locking reads and the `TFL-` series (random names for new leaves).
* **Savepoints**: leaf creation inside another document's save is wrapped. Only validation-type errors
  (`ValidationError`, `UniqueValidationError`) are caught; a deadlock or a lock timeout propagates (the database
  has already rolled the whole transaction back, so a later `ROLLBACK TO SAVEPOINT` would fail). After a caught
  failure the code clears the last message (`frappe.clear_last_message`, so no red dialog follows a successful
  save and no `message_log.pop()` consumer such as POS or payroll shows our text), purges the request caches (a
  rolled-back leaf must not stay valid in them) and relies on idempotent jobs (an `enqueue_after_commit` job
  survives the rollback of what it was queued for).
* **Guards (new)**: **account merge** (`merge_account` is `rename_doc(merge=1)`; it passed with a posting left
  outside the survivor's rules, **fixed in 7472649**): refused when a leaf used by the merged-away account's postings
  is not allowed by the same layer number of the surviving account; **master merge** (3.3); **default leaf**
  (2.2); leaf moves, group company, layer in use (built).
* **Large documents**: see 4.3.
* **Migrations** (the schema of 2.2 and 2.3 on companies that already hold years of postings): every patch is
  idempotent, is rehearsed on a restored copy of a populated site, checks counts before and after (groups,
  leaves, references, GL rows, amounts per account and leaf) and is followed by the reconciliation suite; the
  unique constraints are added only after a duplicate scan; a backup is taken first. The live data here: 23
groups, 1,446 leaves, 4 companies, no reference rows yet, leaf names of the legacy `company::code` form, one
group whose codes reach 1,100,428, three codes with a leading zero, and the stale `full_code` and `group_code`
columns (no index on the group column): the patch sets the numbering to continue from each group's highest
code, checks numeric duplicates, drops both stale columns and adds the leading-column index.
* **Permissions**: the dialogs and tools check the user's rights on Tafsili Leaf; where a user cannot create
  leaves the refusal says whom to ask and "connect many" is the remedy.

## 7. Correcting, replacing, merging, moving (new, early)

Iranian offices correct the Tafsili of posted vouchers weekly and merge duplicate persons; ERPNext offers only
cancel-and-amend. A **Tafsili Correction** document (submittable, with a role-based approval):

* **Lines**: single (a voucher row and layer, old leaf → new leaf) or a rule ("replace leaf A by B in layer L
  for these accounts and dates, in these vouchers"); a **merge** (every posting of A moves to B, then A's
  references join B and A is disabled); a **move** (a wrongly grouped used leaf: a new leaf in the right group
  takes its postings).
* **Checks** before it applies: the new leaf is allowed by the account's layer and belongs to the same
  company; the posting date is not in a closed period or beyond a frozen date; the voucher's status allows
  it (the voucher register track); a mismatch with the voucher's party is shown.
* **Effect**: GL rows, voucher rows and header columns, and memorandum rows are updated together in one
  transaction; amounts are never touched; each voucher gets a version entry and a comment naming the
  correction; the Tafsili Correction keeps the before and after of every row, so it can be reversed by a
  second one. A tie-out (per account, layer and leaf, before and after) is part of the document.
* The leaf merge, the move of a wrongly grouped leaf, and the duplicate person tools all use it.
* If the company has turned on ERPNext's **immutable ledger** (GL rows must not be edited), the document
  posts a reversing and a new row for each changed posting instead of updating it; the audit and tie-out are
  the same.

## 8. Reports, invariants, health checks

Iranian reports read GL Entry only. **Invariant**: for every account with layers, the sum of the leaves of a
layer plus the postings with no value in that layer equals the account balance; every report with a Tafsili
level shows the remainder row (today the Tafsili level of the trial balance does not). The health check
re-proves the invariant on live data.

**Health checks** (advisory, a report and a dashboard card; none blocks): postings outside the current rules;
party vs leaf mismatches; masters with a connectable default group but no leaf (not counting recorded None);
leaves of a connected group with no master; duplicate normalized titles inside a group; leaves enabled while
their master is disabled and the reverse; the company's system accounts (the Company default accounts:
round-off, exchange gain/loss, write-off, stock adjustment, and so on) that have a mandatory layer with no
default leaf, which would refuse the rows ERPNext builds for them; balances contrary to the account's nature;
dormant leaves with a balance; accounts whose layers list a group of another company.

## 9. Security, audit, performance, upgrades

* **Roles** (all editable in the Role Permission Manager): Accounts Manager: everything; Accounts User: read,
  create and edit leaves (no delete), read groups and types; System Manager: all. Who may approve a Tafsili
  Correction is a role setting.
* **Audit**: `track_changes` on Account, Type, Group and Leaf (references included), the Skip records, the
  Tafsili Correction.
* **Performance** (benchmarks in the suite). Measured on this site: the authoritative check costs 0.005 ms
  per GL row with warm rules and 2.5 ms for the first row of a request per account; a 100-row Journal Entry on
  layered accounts inserts in 0.7 s and submits in 0.4 s (almost all ERPNext's own work); the leaf search takes
  2 ms on 1,395 leaves but **70 to 120 ms on 100,000 leaves in one group** (the `%text%` scans and the numeric
  sort of every code), per keystroke. Targets: posting overhead below 1 ms per GL row; search below 30 ms at
  100,000 leaves by ordering on the indexed `code_number`, matching codes by indexed prefix first, matching
  titles through a full-text index with a minimum length, and paging; a bulk connect of 50,000 masters in
  background batches; a Tafsili ledger of a leaf with 100,000 postings within the report's current limits.
  Raising the maximum layers adds columns and indexes to GL Entry: an admin job with a progress note.
* **Upgrade safety**: one contract test per ERPNext internal we rely on, so an upgrade fails loudly where
  behavior moved: the `get_gl_dict` signature and the header-only `update_gl_dict_with_app_based_fields`; the
  merge-key list and `_skip_merge`; `make_entry` going through `submit` (`before_validate` runs for save and
  submit); controller `validate` running before `doc_events`; `merge_account` and `rename_dynamic_links`;
  Bank Account uniqueness; the Journal Entry background-submit threshold; the cost-center allocation deep
  copy and its position in `process_gl_map`; the offsetting-row copy; the Period Closing grouping; the three
  repost flags and the repost's missing per-voucher error handling; reversal rows in the immutable-ledger
  mode; `update_after_submit` skipping `validate`; `frappe.throw` with `primary_action`; `frappe.db.add_unique`
  and composite indexes surviving a migrate; the Customer and Supplier `db_set` paths. The ERPNext minor version is pinned per release.

## 10. Walkthroughs (the design's tests; the phase that delivers each is named)

| # | Scenario | Expected | Phase |
|---|---|---|---|
| 1 | Onboard a company: chart, layers, groups, opening balances from Excel by code | company-chosen layers only; the opening entry carries each leaf and ties to the old trial balance | C |
| 2 | Create customer Ali, choose **New** in اشخاص; invoice; receipt; reconcile; cancel; amend; repost | leaf `01/15` created; the invoice stores Ali's leaf; the receipt's party side is stored in its header columns; reversals copy; the repost reproduces the stored values | A, B, D |
| 3 | Create leaf Mohammad in اشخاص, **Create a master → Supplier** | a supplier is created at once with its defaults and linked; purchase invoice and payment derive the same leaf | B, D |
| 4 | New employee; payroll in per-employee mode; leave; final settlement; re-hire; transfer to another company | leaf per company; payable rows derive; the re-hire picks the old leaf with the confirmation; a transfer shows the dialog for the new company | B, F |
| 5 | A mandatory person layer, an invoice for a customer with no leaf | refused naming the customer; the button creates the leaf where the user may; never posted to a default | A |
| 6 | Round-off row on an account whose layer is mandatory | with `if_master_has_no_leaf` = Use the default and a default leaf: filled; otherwise the document is refused naming the account | A |
| 7 | Two groups for customers (individuals, legal entities), one default | the dialog preselects the default and offers the other; a customer is in both only by adding the second leaf | B |
| 8 | Duplicate customers merged in ERPNext | refused if both have different leaves in a group; proceeds if they share the leaf | A |
| 9 | A customer shared by two companies | two blocks; skipping one means the first invoice there is refused with the button | B |
| 10 | Import 50,000 items | masters are created; "connect many" connects them in background batches with a log | B (automatic creation later) |
| 11 | Merge accounts A into B where A's postings carry a layer B lacks | refused naming the layer; the same layer number with other groups also refused | A |
| 12 | A cost-center layer on expense accounts, a cost-center allocation | stage A defers; each part derives its own leaf at C | A |
| 13 | Year end: close and reopen | every Moein × tuple of leaves carries over (a layer may be set not to carry) and ties; the انتظامی balances carry over | H |
| 14 | ERPNext minor upgrade | the contract tests name what changed | A |
| 15 | A wrong person on a posted voucher; merge two duplicate persons with three years of history | a Tafsili Correction: preview, approval, tie-out, reversible | B |

## 11. Verified in the code for this design (2026-10-20)

* ERPNext's Bank Account requires a **unique GL account**: a Moein with many bank accounts told apart by Tafsili
  cannot have an ERPNext Bank Account per leaf. Such leaves are manual (typed); the account lookup is a weak
  source; bank reconciliation by leaf is own work.
* `rename_doc` updates Dynamic Link values by SQL (so the unique index is reached without our hooks);
  `merge_account` is `rename_doc(merge=1)` and our Account hooks have no guard: run against a layered posting it
  **merged without any check and left a posting outside the survivor's rules** (rolled back).
* `frappe.throw` accepts `primary_action`; `frappe.db.add_unique` exists; `doc_events` supports `"*"`;
  `before_validate` runs for save **and submit**, even when validation is ignored; controller `validate` runs
  before `doc_events`.
* A Journal Entry of more than 100 rows is submitted in a background job (`queue_submission`).
* Frappe saves a parent's child rows by deleting the rows that are gone first and then inserting or updating
  the rest, so a unique index on the references is safe inside one parent's save; moving a reference from one
  leaf to another must save the losing leaf first (our code controls the order).
* The quick-entry dialog has an after-insert callback we can wrap; on a form `after_save` cannot tell a first
  save from a later one, but `frm.is_new()` stashed in `before_save` can (tried in the browser on a throwaway
  customer, deleted again).
* Frappe's quick entry is on for Customer, Supplier, Item and Project and off for Employee, Cost Center, Bank
  Account, Department, Warehouse, Asset and Shareholder (the full form opens for those).
* The technical review ran read-only queries on the live database: MariaDB 11.8 with repeatable read and
  snapshot isolation; customers are named by Customer Name here; automatic deferred accounting and
  depreciation are on; the immutable ledger is off; the data is small (23 groups, 1,446 leaves) and only
  Journal Entries have posted, so no native flow has run on it.
* ERPNext refuses a posting to a disabled customer or supplier, only alerts for an inactive employee, and
  refuses profit and loss accounts in an opening entry (`check_pl_account`).
* A customer needs a name and a type (default Company); a supplier the same; the group and territory come from
  the selling and buying settings. An employee needs six fields; a cost center a parent; a bank account a
  bank; an item a group and a unit. Project, Shareholder, Asset and Department require a company.
* A group that had leaves could be moved to another company (fixed: the company of a group is fixed).
* Live data: no duplicate group or leaf codes (also numerically); 3 leaf codes and 4 group codes start with
  a zero; 109,298 live GL rows satisfy today's account rules.

## 12. Review log

### 12.1 Defects of what is built (found in this review)

| # | Defect | State |
|---|---|---|
| 1 | Saved grid layouts hid the Tafsili columns | fixed (983757c) |
| 2 | A used leaf could move to another group | fixed (983757c) |
| 3 | An item row's Tafsili leaked onto system rows (stock-moving Sales Invoice refused) | fixed (26bc25a) |
| 4 | A group could change company while it had leaves | fixed (b8d456b) |
| 5 | Account merge bypasses the "layer in use" invariant | fixed (7472649), test `run_merge_check` |
| 6 | Code and reference uniqueness is validation only; no index for the reference lookup; a stale column | designed (2.3) |
| 7 | Accounts User cannot create a leaf | designed (9) |
| 8 | The Tafsili level of the trial balance has no remainder row | designed (8) |
| 9 | Hooks do not recognise every repost flag; Period Closing is not exempt | designed (4.3) |
| 10 | Leaf search is 70 to 120 ms per keystroke at 100,000 leaves; a code typed without the slash finds nothing | designed (9, 5.1) |
| 11 | The Tafsili of a posted voucher can only be fixed by cancel and amend | designed (7) |

### 12.2 What the logic review changed

Contradictions removed: repost (stage C now also runs on repost; only the check is skipped; stored values stay),
re-hire (the picker shows connected leaves with a confirmation), whose policy applies (no automatic policy in the
first delivery), cost-center allocation (stage A defers), bank (weak source never contradicts), typed leaves
(accepted unless contradicting), default leaf (a per-layer rule instead of a fixed exclusion), the default
tick, hook order (the reverse party fill became browser-only, so no hook has to run before ERPNext's party check), memorandum rows (step A only), automatic deletion of
leaves (removed), shared leaves and follow rules (title only with one reference; disable-follow dropped),
type coupling (a type is now a template), registry company fields. Rules that forced a choice the company
should make became settings or were dropped: the default-leaf exclusion, the only-possible-leaf fill, the reverse
party fill (browser only), the delete-with-master. Cases found by the model: filling "the only possible leaf"
could post the wrong person on a row whose master the layer's group does not connect (now manual groups only);
a candidate the layer hides no longer ends in a dead end (the next group is tried).

### 12.3 What the domain review changed or flagged

Taken into the design: Persian normalization in matching and duplicate hints; codes typed with or without the
slash; identity fields in the registry; the Tafsili Correction document moved from "later" to early; the carry
of the full tuple of leaves at year end with a per-layer choice; the quick-win list for reports. Taken into the
roadmap as tracks needed to go live: voucher register (numbers, status, print), party identity, fast keyboard
entry, cheques earlier, the onboarding kit (opening balances by tuple with tie-out and a mid-year vehicle), legal
books, extended person-centred reports and auditor checks, a Moein is currency-homogeneous (ERPNext's currency is
per account), classification tags for notes, templates and summary vouchers, holding-group copy tools. The Persian
term for a layer is «سطح» (the app says «لایه»): changed with the first UI slice.

### 12.4 Technical review (an ERPNext/Frappe red team that also queried the live database)

No critical finding. The three high ones and the main medium ones, and what changed:

| Finding | Change |
|---|---|
| Persisted derived values plus the typed-vs-candidate rule break a cost-center allocation (the deep copy keeps the leaf) and offsetting rows | the automatic marker, the key snapshot and the recompute rule at stage C; values in layers the row's account lacks are dropped at C (2.2, 4.2, 4.3, 4.4) |
| Lock-based numbering and the shared `TFL-` series row are unsafe under snapshot isolation; savepoint-swallow misbehaves on deadlocks | optimistic numbering without locks, random names for new leaves, only validation errors are caught (6) |
| Principle 8 cannot be enforced inside ERPNext's own jobs | principle 8 restated as prevention plus a durable refusal log written after the rollback (1, 2.2) |
| The reverse party fill in `validate` is too late | it is browser-only; a server fill would need `before_validate` (4.2) |
| Typed-vs-automatic recomputed from the previous version breaks amend, duplicate and relink | the marker travels with the row; no previous-version memory (2.2, 4.2) |
| Immutable ledger: reversals are ordinary rows | reversals recognised by their remarks; a contract test covers both modes (4.3, 9) |
| Three repost signals, not one; a stock repost has no per-voucher error handling | one predicate for all three; stage C never refuses at a repost (4.3, 4.4) |
| Update-after-submit never runs `validate` | `before_update_after_submit` runs stage A; typed edits go through the correction document (4.4) |
| Title sync misses `db_set` and rename (12-hour dynamic-link cache) | `after_rename`, cache clearing, a stale-title health check (3.3) |
| The unique-index plan: `add_unique` commits and fails on duplicates, `after_migrate` aborts later hooks, NULL and empty strings | `on_doctype_update` plus a `pre_model_sync` scan, mandatory or normalised columns, our own message (2.3) |
| Migration defaults: legacy numbering would restart, stale `group_code`, no leading-column index | numbering continues from each group's highest code; both stale columns dropped; index added (6) |
| Deferred release copies the item's leaf to both rows | step B carries a leaf only where the row's account has the layer and accepts it (4.3, 4.4) |
| Quick entry: the link-created branch skips the callback; `is_new()` is false in `after_save` | patch `process_after_insert`; remember `is_new()` in `before_save` (3.1) |
| Smaller: a `"*"` handler must not do I/O; Data Import commits per row; the selling defaults may be empty | 2.4, 4.3 and 3.2 say so |

Verified correct by the reviewer: Bank Account uniqueness; `before_validate` reaching every GL row (the only
`new_doc("GL Entry")` is `make_entry`); extension stacking over HRMS's Payment Entry override; account merge
being `rename_doc(merge=1)` with no guard of ours and a feasible `before_rename`; `primary_action`, `add_unique`
and `"*"` events; the header-only app hook; ERPNext refusing disabled customers and suppliers; `on_trash`
running before link checks; composite indexes surviving a migrate; child rows deleted before they are
inserted; the required-field lists; no duplicate or non-digit codes. Not exercised by the reviewer: Payment
Entry, payroll and stock builders, two-session races, a dry-run migration, the browser code.

## 13. Open points

* Order of the phases: the domain review argues that cheques and the voucher register come before sales and
  purchase documents; the roadmap proposes it and asks the owner to confirm.
* The first delivery has no automatic creation of leaves (3.5); confirm that this is acceptable until a
  company needs it.

## 14. Acceptance questions (a chief accountant's ten) and where the plan answers them

The domain review phrased what a seasoned Iranian chief accountant would ask. They are the acceptance
checklist for going live.

| # | Question | Answer in the plan |
|---|---|---|
| 1 | Where do I correct Ali's national code, and what stops a second Ali? | One person record per role with validated identity fields (track T2); the dialogs show similar and identically identified persons before anything is created; the unique constraints stop a second leaf for the same master in a group |
| 2 | One code like `100123` or `01/15`? Can I change a code after use? | Both typed forms work (5.1); a code can change after use with a confirmation and an audit (2.2) |
| 3 | A posted voucher has the wrong person: clicks, approver, what the auditor sees, what if it is قطعی; merging duplicates with three years of history | The Tafsili Correction document (7): preview, approval role, version entry on each voucher, tie-out, reversible; the voucher register's status decides what needs special permission (T1) |
| 4 | Where is my سند register, numbering, موقت/دائم, renumbering; do temporary vouchers show in Tafsili balances? | Track T1 (its own design, started now); the Tafsili books read GL like the other books |
| 5 | Five cheques: endorse two, deposit two, one bounces: statement, statuses, due calendar | Phase I-core (cheque documents, lifecycle, due calendar), proposed right after the Payment Entry |
| 6 | An error after closing: delete the اختتامیه, fix, close again, refresh the next افتتاحیه | H2: re-runnable and reversible, carrying the full tuple of leaves with a per-layer choice |
| 7 | Loading coding, persons, trial balance by Tafsili, open cheques, a mid-year start | C4 (the onboarding kit) and adapters for other packages' exports |
| 8 | 400 Moein: how fast can I set the rules; what happens to system rows on a mandatory layer | B6 (copy, apply to a subtree, inherit on create) and the per-layer default leaf / "if the row's master has no Tafsili account" setting |
| 9 | What does the tax office get; who validates the IDs | Adjacent tracks (tax lists); the identity fields and their validation come from T2 |
| 10 | Who sees employee and shareholder balances; branch accountants limited to their cost centers; the auditor's lists | K (permissions), A6 and J1 (auditor checks, contrary-nature balances, dormant leaves) |
