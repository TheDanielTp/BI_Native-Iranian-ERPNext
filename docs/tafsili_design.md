# Tafsili (تفصیلی) design

Status: **implemented** (see "As built" at the end). This replaced the Tafsili Allocation architecture.

What is still missing for a fully native Iranian system, and the plan for it, is in `tafsili_roadmap.md`.

**Sequencing (done): the انتظامی (memorandum) revision came first.** Memorandum accounts and
lines use Tafsili today (3 layer rules, 74 allocated lines, 2 allocations). Rather than
migrating them twice, the انتظامی model is redesigned before the Tafsili work starts,
and the new Tafsili tables and columns are built to serve whatever account model
results. See `memorandum_design.md` (to be written).

## Why the allocation goes

ERPNext allows one Accounting Dimension per document type, so several Tafsili layers
could not be registered as dimensions on the same leaf doctype. The allocation (one
composite record per account and selection, with copied titles) was a workaround. It
left stale copies, orphan records, a hash name, report joins and a hidden
`tafsili_allocation` field on 52 doctypes, and made every report special-case it.

## The Iranian model this follows

* A Tafsili account is defined once, outside the account tree, and is attached to any
  Moein that has Tafsili layers. Debit or credit comes from the Moein of the voucher row.
* Each Moein has an ordered list of layers. A layer is mandatory or optional.
* A voucher row stores the leaf of every layer directly.

## Decisions

1. **No allocation, no Accounting Dimension.** Each layer is a plain Link field
   `tafsili_1 … tafsili_N` (to Tafsili Leaf, indexed) on GL Entry and on every voucher
   posting row. `N` is the Tafsili Settings value `max_layers`, default **4**; raising it
   is a migration that adds the columns.
2. **Layers belong to the account.** Layer numbers are stored, assigned automatically
   and immutable (never the row order, because the postings' columns depend on them).
   A layer in use cannot be removed or have a target group removed.
3. **A layer has one or more targets; a value comes from exactly one of them.** For
   example, layer 1 may take a leaf of group x *or* of group y. Each target is a group
   plus its scope:
   * **All leaves** of the group;
   * **Only selected** leaves;
   * **All except selected** leaves.

   A group appears **at most once per account** (not in two layers, not twice in one
   layer), so a leaf in a posting is never ambiguous. New leaves are allowed under *All*
   and *All except*, not under *Only selected*. *Only selected* needs at least one leaf.
4. **Storage of the layer setup** — three flat tables on Account (Frappe has no nested
   tables), edited through one custom editor (layer → targets → leaf checklist with
   search, select-all-matching and a count):
   * `Account Tafsili Layer`: `layer_number`, `mandatory`
   * `Account Tafsili Target`: `layer_number`, `tafsili_group`, `leaf_scope`
   * `Account Tafsili Leaf`: `layer_number`, `tafsili_group`, `tafsili_leaf` (selective scopes only)
5. **One rule function** (`leaf_allowed(account, layer, leaf)`) used by validation, the
   Link search and the editor, so they cannot disagree.
6. **Validation.**
   * Authoritative: GL Entry insert (`doc_events`), for every voucher type.
   * Friendly: the voucher's own validate, with row-level messages (Journal Entry first).
   * Rules checked: leaf allowed by a target of that layer; mandatory layers filled; no
     leaf in a layer the account does not have; leaf enabled and of the same company.
   * Skipped for cancellation reversals and accounting-ledger reposts: tightening a
     rule never invalidates history. A report lists postings outside the current rules.
7. **Masters.** Tafsili Group and Tafsili Leaf stay, named by series (`TFG-00001`,
   `TFL-00001`). The leaf code is unique **within its group**; the group code is unique
   per company. Group and leaf codes are stored separately; there is no stored
   concatenated `full_code`.
8. **Code display.** `group/leaf` (for example `01/1`), display only. Search matches
   group code, leaf code, title and the displayed form. A layer with alternative groups
   shows leaves of each group, and the prefix says which.
9. **Entry.** Inline Tafsili columns in the voucher grid, filtered by the row's account;
   layers the account does not have are read-only; a layer with exactly one allowed leaf
   is filled automatically; entry by typing a code. The account-to-layers map is fetched
   once and cached on the client.
10. **Carrying the value into the GL.** A small shared `get_gl_dict` extension reads the
    row's `tafsili_k` (Journal Entry passes its row as `item`), registered per posting
    doctype through `extend_doctype_class`, replacing the hand-written Sales Invoice
    class. ERPNext's GL merge key does not include these columns: header-level rows must
    derive their values deterministically, and a test guards it.
11. **Reports** read leaf codes and titles live, never copies. Tafsili ledger filters on
    `tafsili_1 = x OR … tafsili_N = x`; a group filter goes through the leaf's group.
12. **Migration.** Allocations become the columns on Journal Entry rows and GL rows;
    old layer rules become layers, targets and scopes without loss (alternative groups
    and mixed *entire group / specific leaves* layers included). Then the allocation
    doctype, the Accounting Dimension and its 52 custom fields are removed. The
    importers write leaves per layer directly.

13. **(Superseded by `tafsili_roadmap.md` section 4.3: a group is connected to masters through source rows, with routing, filters and per-master choice, instead of one master type.)** **Tafsili type links a group to a native ERPNext master.** A group has a
    `tafsili_type`: *Manual*, or a master doctype (Customer, Supplier, Employee,
    Cost Center, Project, Item, Bank Account, Asset, …). The type cannot change once
    the group has leaves. The fields exist from the first slice.
14. **A leaf may reference several masters** (the same entity as Customer and Supplier),
    through a small reference table `(reference_doctype, reference_name)`, unique per
    company and group. Leaves of a typed group are created when the master is created
    (hooks) and by a bulk sync action; title, disabling and renames follow the master.
    Tree masters (Cost Center, Project) map their non-group nodes only. Customers and
    suppliers are global while Tafsili is per company, so the sync creates one leaf per
    company that has such a group.
15. **Derivation at posting** (a later slice): when a layer's target group has a type and
    the GL row carries the matching value, the layer fills itself. GL Entry already has
    `party_type`/`party`, `cost_center` and `project`, so those need no per-voucher code;
    item, bank account and asset need voucher context and come after. A leaf entered by
    hand that disagrees with the master is rejected, so AR/AP and Tafsili cannot drift.
    Choosing a party's leaf on a Journal Entry row can set the party.

## Deferred

* Copying a layer setup between accounts and applying it to many accounts.
* Other voucher types (Payment Entry, invoices, stock, payroll): the generic GL-level
  check already applies to them; their rows gain the columns when they get a UI.
* Folding the memorandum (انتظامی) system into the normal chart and GL.

## Implementation slices

1. Schema: settings, group/leaf changes, account layer tables, GL and Journal Entry
   Account columns, the rule function.
2. Validation (GL level and Journal Entry level) and the `get_gl_dict` extension.
3. Account editor and Journal Entry entry UI.
4. Reports: ledgers, Tafsili book, removal of every allocation special case.
5. Data migration, importer changes, removal of the allocation, and the sample-data
   and test rewrite.

Each slice ends with its own checks against direct SQL and the existing reconciliation
suites.

## As built

* **Schema:** `Tafsili Settings.max_layers` (4); `tafsili_1..N` Link columns on GL Entry,
  Journal Entry Account, the memorandum section and ledger, Sales Invoice Item and Sales Taxes
  and Charges; header columns `receivable_tafsili_n` (Sales Invoice) and `payable_tafsili_n`
  (Purchase Invoice) for the row the header posts. The three Account tables
  (`Account Tafsili Layer / Target / Leaf`) hold the setup; `tafsili/layers.py` is the single
  rule (`leaf_allowed`) behind validation, the link search and the editor.
* **Masters:** Tafsili Group and Leaf are named by series for new records (`TFG-`, `TFL-`;
  existing names kept). `full_code` and the copied `group_code` are gone; the code shown is
  `group/leaf`, computed. A group has `master_doctype` and a leaf `references`
  (unique per group, only the group's master type); creating leaves from masters and posting
  derivation (decisions 13 to 15) are **not** built, only the fields and their rules.
* **Validation:** the Journal Entry (rows and memorandum section), Sales Invoice and Purchase
  Invoice headers give row-level messages; the GL Entry hook is authoritative for every voucher
  type and skips cancellation reversals and accounting-ledger reposts. **Consequence:** a
  voucher type without a Tafsili screen (Payment Entry, invoice item rows of other types,
  stock, payroll) is refused when it posts to an account with a mandatory layer, instead of
  posting without Tafsili as before. Rows that carry a layer are never merged by ERPNext.
* **Screens:** one shared script (`tafsili_entry.js`): inline layer columns filtered by the
  row's account, read-only for layers the account lacks, mandatory marked, a layer with one
  possible value fills itself, only the layers the voucher uses are shown. The Account form has
  a layer editor dialog (layers, groups with their scope, a searchable checklist with
  "select all matching" and a count). A user's own grid column setup is respected, so a user who
  configured columns adds the layer columns through "Configure columns".
* **Reports:** the ledgers, the Tafsili book and the trial balance read the columns (a layer
  filter tests one column, a group filter goes through the leaf's group).
* **Migration (`patches/v1_0/migrate_tafsili_to_layers`):** rules became layers and targets
  without loss (checked per account), 73 258 GL and 71 552 journal rows got their columns
  (amounts per account and leaf checked before and after), then the allocation doctypes, the
  Accounting Dimension, its 52 custom fields and their columns were removed. Importers write
  leaves per layer; the sample data and its scenarios (`tafsili/sample_data.py`) and
  `tafsili/test_layers.py` replaced the old smoke test.
