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
