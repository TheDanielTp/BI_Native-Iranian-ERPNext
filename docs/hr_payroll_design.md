# Iranian HR and payroll — design

Status: 2026-12-15. Slices 0 to 6 and 5b are built in the app `iranian_erpnext_hr` and tried on a separate test site with made-up
people (3.3, 5.7, 8.5, 9.5, 10.4, 11.4, 12.1, 15.1). Salary slips can be made, approved, recalculated, posted, paid and remitted; the
lists, settlements, provisions, leave and attendance are built; of slice 7 (HR processes) parts 7a and 7b are built (15.7, 15.8), the rest is not. 15.4 lists additions from the
comparison with Rahkaran, approved by the owner on 2026-12-15; slice 5b built I1–I3 and P1–P4 of them (15.5), the rest is scheduled there. No parameter set with real values has been entered, and the app is installed on no site with real books. The document replaces the two
reviews of 2026-10-18 and 2026-10-20, which were only given in chat. Checked against frappe 16.56.0, erpnext 16.55.0 and hrms 16.53.2.

How it is written:

* It follows the standing rules of this app. The design follows the Iranian standard, not one company's data; what differs
  between companies is configuration they own. The company decides its accounts and its Tafsili (تفصیلی) structure.
* **Open legal questions stay open.** Where the law has two credible readings, the design has a named switch with no default, and
  payroll cannot be enabled until the company has chosen. The questions are D1–D8, D13–D16, D19 and D20 in section 14.
* Legal evidence is marked **O** (official text read), **OM** (official document read from a mirror), **S** (secondary source only)
  or **U** (unresolved). An S value must be checked against the official circular before it goes into a parameter set.

Contents: 1 Scope · 2 Requirements and coverage · 3 Architecture · 4 Masters · 5 Personnel · 6 Monthly inputs · 7 Calculation ·
8 The monthly run · 9 Accounting and payment · 10 Statutory lists · 11 Settlement, provisions, year end · 12 Leave, attendance and
other HR processes · 13 Permissions, reports, prints · 14 Decisions · 15 Delivery · 16 Risks · Annex A legal values · Annex B HRMS
facts · Annex C sources

---

## 1. Scope

**In scope:** personnel file, contracts, personnel orders (حکم), headcount approval, monthly work summary (کارکرد), payroll for a
Jalali month, social security (SSO) and salary-tax lists, deductions paid on to third parties, posting and payment, provisions,
settlement, year end, leave, and the HR processes of section 12.

**Out of scope**

* The savings fund's own member accounting (members' balances, profit, loans granted). Payroll deducts, pays and lists; the fund's
  books are another system.
* Contractor accounting other than wages: progress billing, retention, and the 5% insurance deposit that clients hold. Payroll keeps
  the contract row and its clearance (مفاصاحساب) status, because the insurance list needs them.
* Service companies and consultants who send an invoice. They are suppliers and go through Purchase Invoice.
* Civil-service pay (قانون مدیریت خدمات کشوری). This design is for employees under the Labour Code.

## 2. Requirements and coverage

Every row has a place in the design, a delivery slice (section 15) and an acceptance test.

| # | Requirement | Designed in | Slice | Accepted when |
|---|---|---|---|---|
| R1 | Daily-wage payroll for a Jalali month of 29, 30 or 31 days | 7 | 1, 3 | Golden cases match to the rial |
| R2 | Raises, hires, exits, family and site changes inside a month | 5.3, 7.2 | 1, 2 | A month split on any day equals the hand calculation |
| R3 | Legal values that change yearly, mid-year or retroactively | 4.2, 8.4 | 1, 3 | A retroactive allowance is recalculated in both directions |
| R4 | Several work sites, projects and insurance workshops; people who move between them | 4.4, 6.1 | 2, 3 | One person on two sites in a month: one slip, two cost splits, two insurance rows |
| R5 | Wages posted to a different account per project or site, including work in progress | 4.5, 9.1 | 4 | Two sites post the same pay item to two accounts |
| R6 | SSO list per workshop and contract row (ردیف پیمان); clearance status | 4.4, 10.1 | 5 | One list per workshop and row; totals equal the calculation records |
| R7 | Savings-fund membership: employee share and employer share | 6.3 | 3, 4 | Both shares are deducted or accrued, remitted and listed |
| R8 | Loan instalments, to the employer or to an outside lender | 6.3 | 3, 4 | The last instalment stops by itself; an unpaid instalment is carried and reported |
| R9 | Supplementary, life and accident insurance: employee and employer share, covered family members | 6.3 | 3, 4 | The premium follows the number of people covered on the date |
| R10 | Advances (مساعده), on-account pay, wages paid in parts, unpaid wages | 9.3 | 4 | The unpaid balance per person and month is right after three partial payments |
| R11 | Benefits given outside the payroll list: purchase cards, clothing, gifts | 6.2 | 3 | An already-paid benefit changes tax and insurance, not net pay twice |
| R12 | Full-time, part-time, hourly and consultant contracts; labour-supplied workers | 5.2 | 2, 3 | Each kind follows its pay path in 5.2 |
| R13 | Monthly **or** yearly provisions for Eid bonus, severance and leave | 11.2 | 5 | The provision balance equals the recomputed liability |
| R14 | Termination settlement, annual settlement, and claims for past years, also by people who already left | 11.1 | 5 | One document type settles all three |
| R15 | Hard and harmful jobs: shorter hours, longer leave, the 4% premium on request | 5.1, 11.1 | 2, 5 | The 4% is a settlement item, not a monthly cost |
| R16 | Overtime, night, shift, Friday, holiday and mission pay | 6.1, 7.3 | 1, 3 | Golden cases for each premium |
| R17 | Salary tax with capped exemptions, a second employer, exempt persons, monthly or year-to-date method | 7.5 | 1 | Every bracket edge and cap is a golden case |
| R18 | Closed months cannot change; later changes are separate, visible differences | 8.3, 8.4 | 3 | Every cell of the lock table in 8.3 is tested: refused, or accepted with a recalculation |
| R19 | Every amount on a payslip can be explained | 7.7 | 1, 3 | Each line shows its rule, inputs and parameter version |
| R20 | Salary data is confidential; duties are separated | 13.1 | 0, 2 | The permission tests of 13.1 |
| R21 | Headcount increases need the parent's approval | 5.5 | 2 | A contract above the approved number is refused or warned about, as the company chose |
| R22 | Group HR reporting: headcount by education, contract kind, site and staff category; cost per person; training time | 13.2 | 5, 7 | The report equals the personnel file and the calculation records |
| R23 | Start from another system in the middle of a year | 15.2 | 3 | Opening balances give the same tax and leave as a full-year run |
| R24 | Leave, attendance, recruitment, training, appraisal, discipline, self-service | 12 | 6, 7 | Section 12 |
| R25 | Fees and bonuses of board members (هیئت مدیره) | 5.2 | 2, 3 | A member who is not an employee is paid a fee without a wage or leave |

## 3. Architecture

### 3.1 Shape

```mermaid
flowchart TB
  subgraph REC[Dated records]
    PAR[Payroll Parameter Set]
    POL[Payroll Policy]
    ORD["Personnel Order: wage, items, site"]
    DEP[Dependants with dates]
    SITE["Payroll Site: project, workshop, contract row, accounts"]
  end
  subgraph IN[Monthly inputs]
    WORK[Monthly Work Summary]
    BATCH[Payroll Item Batch]
    PLAN[Payroll Deduction Plan]
    ADV["Advances, recalculation differences"]
  end
  subgraph CORE[Calculation]
    SNAP["Snapshot builder, reads the database"]
    ENG["Engine, pure Python"]
    REC2[Payroll Calculation Record]
  end
  subgraph HR[HRMS documents, extended]
    PE[Payroll Entry]
    SS[Salary Slip]
  end
  subgraph OUT[Results]
    POST[Payroll Posting]
    PAY[Payroll Payment]
    REM[Payroll Remittance]
    INS[Insurance List]
    TAX[Tax List]
    PROV[Payroll Provision]
    SETT[Employee Settlement]
  end
  REC --> SNAP
  IN --> SNAP
  SNAP --> ENG --> REC2
  PE --> SS
  REC2 --> SS
  SETT --> SNAP
  SS --> POST --> PAY
  POST --> REM
  REC2 --> INS
  REC2 --> TAX
  REC2 --> PROV
  MONTH["Payroll Month: status and locks"] -.-> HR
  MONTH -.-> IN
  MONTH -.-> OUT
```

### 3.2 Rules

1. **The engine is pure.** It takes a snapshot and returns lines. It reads no database, no clock and no settings, so it is tested to
   the rial without a site and gives the same answer again years later.
2. **The engine decides amounts; HRMS stores and shows them.** Payroll Entry and Salary Slip stay HRMS's own documents, so lists,
   permissions and links keep working.
3. **Everything that can change pay has a date.** Orders, dependants, sites, policies and parameters are read as of each day.
4. **A document that a calculation used cannot be edited**, only followed by a new version or a recalculation.
5. **Posting is a separate accounting step.** A refused accounting entry never undoes a payroll calculation.
6. **No change to HRMS, ERPNext or Frappe code.**

### 3.3 Where it plugs into HRMS

Two classes are extended through `extend_doctype_class`. The extensions act only when the company has an enabled Payroll Company
Settings; any other company keeps the HRMS behaviour.

| HRMS class | Method replaced | What ours does | Why |
|---|---|---|---|
| Salary Slip | `calculate_net_pay` | Builds the snapshot, runs the engine, writes `earnings`, `deductions` and `employer_contributions`, sets gross, calls HRMS `set_net_pay` | HRMS's tax, assignment formulas, additional-salary and period code are never reached |
| Salary Slip | `get_working_days_details` | Takes the days from the approved work summary | HRMS recomputes them from Leave or Attendance on every save |
| Salary Slip | `get_year_to_date_period`, `compute_month_to_date` | The Jalali tax year and month | The originals use the fiscal year and the Gregorian month |
| Salary Slip | `create_benefits_ledger_entry` | Does nothing | HRMS calls it on submit and reads values that only its own calculation sets, so every slip would fail |
| Salary Slip | `validate`; events `before_submit`, `before_cancel` | Whole Jalali month; month status (slice 3); a slip is submitted and cancelled only through its Payroll Entry, and submitting is refused if the amounts differ from the saved draft | Cancelling a slip leaves its accounting entry in place; HRMS calculates again on submit |
| Payroll Entry | `make_accrual_jv_entry` | Creates the draft Payroll Posting (9.1). It posts nothing and does not raise | HRMS calls it after submitting the slips; an error there rolls all of them back |
| Payroll Entry | `make_bank_entry` | Refuses, and points to Payroll Payment | It can only pay everything at once |
| Payroll Entry | `validate_payroll_payable_account` | Checks the company's account sets instead | HRMS requires one account of type Payable |
| Payroll Entry | `validate`, `fill_employee_details`; event `before_cancel` | Whole Jalali month; the employees with an order in force in the month and a contract kind that payroll pays; refused once posted | — |
| Payroll Entry | `submit_salary_slips` | Checks first that the user may submit slips | HRMS finds out slip by slip and marks the entry as failed |
| Payroll Entry | `delete_linked_salary_slips` | Deletes the draft posting, then lets HRMS cancel and delete the slips | The draft would keep a link to a cancelled payroll |

Consequences:

* Each company has one Salary Structure, "Iranian Payroll", **without components**, and one Salary Structure Assignment per
  employment, with base 0, created by the first personnel order. HRMS needs both documents to exist; with base 0 it evaluates
  nothing.
* HRMS's Arrear, Payroll Correction, Gratuity, Overtime Slip, Salary Withholding, Income Tax Slab, Employee Benefit and earned-leave
  accrual are not used. Creating one for a company with Iranian payroll is refused, with a message that names our document instead.
* HRMS's Employee Promotion and Employee Transfer are refused in the same way: both are personnel orders (5.3).
* A submitted **Additional Salary** is read as an input, because other HRMS documents create it. It is never silently ignored: one
  whose component has no classification in the policy stops the calculation.
* The browser must not overwrite dates. On the Payroll Entry and Salary Slip forms a script replaces the HRMS date handlers: any date
  gives the Jalali month it is in. The server refuses every period that is not one whole Jalali month. Slice 3 adds the month field.

**Trial on saved documents** (slice 0, HRMS 16.53.2, 2026-12-08), on a test site, with a stand-in for the engine that returns fixed
amounts:

| Tried | Result |
|---|---|
| One slip: save, save again, submit, cancel | The engine's rows and totals are saved; HRMS's tax and formulas are not reached; the empty Salary Structure and an assignment with base 0 are enough |
| 120 people for one month, with real commits | Calculated in about 3 seconds, submitted in under 10, cancelled in about 4; one draft posting, no ledger entry |
| An error while the posting is made | No slip is undone; the draft can be made again from the Payroll Entry |
| A slip that could not be submitted | HRMS marks the entry as submitted all the same. Submitting again takes the rest, and the posting waits for all slips |
| Cancelling the entry | Slips and draft posting are gone; refused once the posting is submitted |
| Dates | 29, 30 and 31 day months and Esfand are kept, on the server and on both forms |
| A company without Iranian payroll, on the same site | Keeps the HRMS calculation |

Not tried: a payroll in a real background worker. HRMS queues a run of more than 30 people; the job was run in the same process
instead. The Excel import and a group order of slice 2 did run in the real worker (5.7). The methods above are checked against the
installed HRMS before every payroll (`hrms_adapter/seams.py`); if one changed, payroll is refused.

### 3.4 App and packages

**A second app, `iranian_erpnext_hr`** (decided by the owner, 2026-12-08), with
`required_apps = ["frappe/erpnext", "frappe/hrms", "rahparvaz"]`.
`rahparvaz` declares that it does not need HRMS, and a company that only wants accounting should not have to install it. The
second app reuses these `rahparvaz` services:

| Service | Used for |
|---|---|
| `localization/calendar.py`, number words, print dates | Jalali months, payslips |
| `party_identity` | National code and postal code of employees |
| `tafsili` completion and connection | Person, cost-center and project accounts on payroll vouchers |
| `register` | Numbering and locking of the vouchers |
| `cheque` | Wages and remittances paid by cheque |
| The linked-cancel pattern of `cheque` and `year_end` | A payroll voucher is undone through its payroll document |

```
iranian_erpnext_hr/
  engine/        pure: segments, earnings, insurance, tax, deductions, settlement, provisions, rounding, explain
  snapshot/      reads the database into the engine's input
  hrms_adapter/  the two extensions and the guards
  personnel/     contract, order, order run, headcount
  payroll/       month, inputs, recalculation, opening balances
  posting/       account resolution, voucher builder, payment, remittance, provisions
  statutory/     insurance list, tax list, versioned exporters
  hr/            leave, missions, discipline, change requests
  reports/  prints/  setup/  tests/
```

## 4. Masters

Notation in the field tables: **R** required; **→X** link to X; **[ ]** child table. Every document has company and the usual
`amended_from` when it is submittable.

### 4.1 Payroll Company Settings (تنظیمات حقوق و دستمزد شرکت) — one per company

| Field | Notes |
|---|---|
| enabled, first payroll month | Cannot be enabled before a policy, a parameter set and a default account set exist. Enabling assigns the structure of 3.3 to everybody who already has an order in force |
| default site →Payroll Site, default account set →Payroll Account Set | Used when nothing more specific is set |
| net pay rounding | None, or down to a multiple. The remainder is carried to the next month and has its own pay item |
| provisions | Monthly, Yearly or Off, separately for Eid, severance and leave |
| headcount control | Off, Warn or Refuse (5.5) |
| voucher detail | One wages-payable row per employee, or one total row. Per employee is needed when the account has an employee layer |
| wage payment account, default bank file format | — |
| labour supply accounts [ ] | Accounts whose balance is reported as the cost of supplied workers (13.2) |
| deadlines | Days before the SSO and tax deadlines to remind, and whom |

Built so far: enabled, default site and headcount control. The other fields, and the check for a policy and a parameter set before
enabling, come with the slices that use them (3 and 4). Until then a slip is refused when the calculation misses something.

### 4.2 Payroll Parameter Set (پارامترهای قانونی) — submittable, shared by all companies

What the law fixes as a number. One document per announcement, not per year: a mid-year or retroactive change is a new document.

| Field | Notes |
|---|---|
| subject R | Wage, Social security, or Salary tax. They change on different dates |
| effective from R, issued on, document number, evidence (O/OM/S), attachment | `issued on` is later than `effective from` for a retroactive change |
| wage values | Minimum daily wage; seniority base per day; housing, household goods (بن) and marriage allowance per month; child allowance as a multiple of the minimum daily wage; raise for other levels: percentage and daily amount |
| social security values | Employee, employer and unemployment rates; daily minimum and maximum insurable wage |
| tax brackets [ ] | Annual lower limit and rate; the first limit is the annual exemption; Eid cap (1) and non-cash cap (2) in twelfths of it; flat rate for other employers |
| tiers [ ] | Seniority base by job group, for workplaces with a job-classification plan |

* For a day, the applicable version is the submitted one with the latest `effective from` on or before it; between two with the same
  date, the one issued last.
* A version used by a submitted slip cannot be cancelled. "Used" means that the slip's month ends on or after `effective from` and the
  slip was submitted after the version. A version effective in a month that already has submitted slips is accepted, and lists the
  months that need a recalculation (8.4).
* The rates that the Labour Code itself fixes (overtime 140%, night 35%, Friday 40%, shifts 10, 15 and 22.5%, a quarter of the pay
  for debts) are constants of the engine (`engine/law.py`).

### 4.3 Payroll Policy (سیاست حقوق و دستمزد) — submittable, per company, dated

What the company chooses where the law leaves a choice or is disputed, and how each pay item is treated. The versions are dated and
frozen like parameter sets, so a later choice never changes the past. A policy cannot be submitted with an unanswered
switch; a switch for something the company does not use (part-time staff, for example) can be answered "not used", and the engine
then refuses that case. A policy starts on the first day of a Jalali month, and names who made the choices and on what basis.

| Switch | Options (none is preselected) | Decision |
|---|---|---|
| Base of overtime, night, Friday and holiday premiums | Fixed wage · Total wage | D2 |
| Base of the shift allowance | Fixed wage · Total wage | D2 |
| Hours in a day for the hourly rate | 7.33 · 22/3 (exactly 44 ÷ 6) | D2 |
| Premium for work on an official holiday | Percentage, with a note of its basis | D2 |
| Esfand of 29 days | Pay 29 days · Pay 30 days | D3 |
| Share of a monthly allowance for a part month | Days ÷ days of the month · Days ÷ 30 · Not reduced | D3 |
| Housing, family, child and household allowances in tax | Taxed · Exempt up to the approved amount, from a given date | D1 |
| Employee's 7% in the tax base | Deduct all · Deduct 2/7 · Deduct nothing | D5 |
| Tax method | Each month alone · Year to date | D5 |
| Retroactive pay | Insured in the month it belongs to (supplementary list) · in the month paid. Taxed in the month paid, or the month it belongs to | D6 |
| SSO rounding, and the ceiling of one person on two workshops | Nearest · Up · Down; ceiling shared by days · by pay | D6 |
| Severance base, and yearly payment | Fixed wage · Total wage; Final · On account · Not yearly | D4 |
| Eid base, leave pay base | Fixed wage · Total wage, each | D8 |
| Unused leave above the carry-forward limit | Lapses · Is paid | D8 |
| Tax exemption in a month of hire or exit | Full month · By days | D5 |
| Monthly allowances of part-time staff | By the contracted share · In full, for each allowance | D15 |
| Minimum insurable wage of part-time staff | By the contracted share · In full | D6 |

The severance, Eid and leave switches (D4, D8) come onto the form with the settlement in slice 5.

**Pay items [ ].** One row per Salary Component the company uses. The component itself only gives the name, the side (earning,
deduction, employer contribution) and a stable code.

| Field | Values |
|---|---|
| rule | Which engine rule computes it, or "amount given" |
| in fixed wage, in total wage | Which bases it enters (Labour Code Art. 36) |
| insurance | Insurable · Not insurable |
| tax | Taxable · Exempt · Exempt up to the approved amount · Eid cap · Non-cash cap |
| part month | Follow the policy · Reduce · Never reduce |
| list columns | Where it goes in the insurance and the tax list (slice 5) |

The unit is not part of the policy: an order gives an amount per day or per month, a batch gives an amount once.

**Standard items offered.** The company can rename them and add its own. "Open" means the answer depends on a decision, so the offer
leaves the cell empty.

| Code | Item | Unit | Fixed wage | Insurance | Tax |
|---|---|---|---|---|---|
| BASE | Base wage (مزد مبنا / حقوق پایه) | day | yes | yes | taxable |
| SENIORITY | Seniority base (پایه سنوات) | day | yes | yes | taxable |
| JOB | Post, attraction and other fixed job allowances (حق پست، حق جذب) | day or month | as the order says | yes | taxable |
| HOUSING | Housing allowance (حق مسکن) | month | no | yes (S) | open D1 |
| GOODS | Household goods (بن / خواربار) | month | no | yes (S) | open D1 |
| MARRIAGE | Marriage / family allowance (حق تأهل / عائله‌مندی) | month | no | yes (S) | open D1 |
| CHILD | Child allowance (حق اولاد) | month | no | no (O) | open D1 |
| OVERTIME, NIGHT, FRIDAY, HOLIDAY, SHIFT | Premiums (اضافه‌کاری، شب‌کاری، جمعه‌کاری، تعطیل‌کاری، نوبت‌کاری) | hour or month | no | yes | taxable |
| MISSION | Mission allowance (فوق‌العاده مأموریت) | day | no | no (S) | open D13 |
| TRANSPORT, MEAL | Transport and meal (ایاب‌وذهاب، ناهار) | month or day | no | open D6 | taxable |
| PRODUCTIVITY, BONUS | Productivity pay and bonuses (کارانه، پاداش) | once | no | open D6 | taxable |
| INKIND | Benefits in kind (کارت خرید، پوشاک، هدیه) | once | no | open D6 | non-cash cap |
| EID | Eid bonus (عیدی) | once | no | no (S) | Eid cap |
| SEVERANCE | Severance (سنوات خدمت) | once | no | open D6 when paid monthly | exempt (S) |
| LEAVEPAY | Unused leave (بازخرید مرخصی) | once | no | no (S) | exempt (S) |
| FEE | Consultant's or board member's fee (حق‌المشاوره، حق حضور) | month or once | no | open D14 | flat rate or taxable, by tax status |
| RETRO | Differences of earlier months (مابه‌التفاوت) | — | as the item it corrects | same | same |
| SSO_EE, TAX | Employee's insurance and salary tax | — | — | — | — |
| SSO_ER, SSO_UN | Employer's insurance and unemployment insurance | — | — | — | — |
| ROUND_IN, ROUND_OUT | Rounding of the payment, brought from the month before and carried to the next | — | — | — | — |

### 4.4 Payroll Site, Insurance Workshop, Insurance Contract Row

A **site** is where a person works and where the cost belongs. The company defines its sites; one site is enough for a company with
one office.

| Payroll Site (محل خدمت) | Notes |
|---|---|
| title R, company R, status, from date, to date | A person cannot be assigned outside the dates |
| cost center R →Cost Center, project →Project | Go onto every accounting row of the site |
| account set →Payroll Account Set | Empty: the company's default |
| workshop R →Insurance Workshop, contract row →Insurance Contract Row | Decide the insurance list |
| staff category default | Head office (ستاد) or Line (صف) |
| holiday calendar scope | Province, for provincial holidays |

| Insurance Workshop (کارگاه بیمه) | Notes |
|---|---|
| workshop code R (unique with the company), name on the list, SSO branch, employer name, address | As registered with the SSO |
| employer-share relief | Kind, from, to. Covers small workshops and other legal reliefs (S, see D6) |
| tax workshop identifiers | For the tax list |

| Insurance Contract Row (ردیف پیمان) | Notes |
|---|---|
| workshop R, row number R, contract number, client, project, contract dates | A workshop without contracts uses the list without a row |
| clearance (مفاصاحساب) | Status: Not Requested, Requested, Issued, Disputed; number, date, attachment |

A row whose contract has ended and whose clearance is not issued is listed in the report "Contracts and Dates" (13.2). No accounting
follows from it. The account set of a site comes with slice 4.

### 4.5 Payroll Account Set (الگوی حساب‌های حقوق)

Answers "which account" for a site. This gives project accounting without one Salary Component per project, which is what HRMS's one
account per component and company would need.

| Field | Notes |
|---|---|
| title R, company R | For example "Head office", or one per project |
| wages payable R, net rounding | One wages-payable account per set, so head office and projects can have their own |
| rows [ ] | Purpose or pay item R; expense account (debit); liability account (credit); one fixed Tafsili account per layer if wanted |

* **Purposes** group pay items so that a set stays short: Earnings, Overtime, Statutory allowances, Employer insurance, Benefits,
  Savings fund, Provision expense, Provision liability, SSO payable, Tax payable, Advances.
* **Order of search:** the item in the site's set, its purpose in the site's set, the item in the default set, its purpose in the
  default set. Nothing found: the month cannot be approved, and the message names the item and the site.
* An expense account may be a profit-and-loss account or an asset such as work in progress.
* **The person on a row.** ERPNext accepts a party only on an account whose type is empty, Receivable, Payable or Equity. Saving a
  set checks the types. Where the type allows it, the row carries the employee as party and the Tafsili engine derives the person.
  Where it does not and the account has an employee layer, the builder fills in the employee's connected Tafsili account itself.
* The design adds no Tafsili rule. An account without layers is posted without them.

### 4.6 Official Holiday Calendar (تقویم تعطیلات رسمی)

One per Jalali year: date, title, kind (fixed, lunar, announced), scope (national or a province), applies to Labour Code workers. It
generates the HRMS Holiday Lists with the weekly rest day, one per scope and rest-day pattern. An announced day adds a row and
regenerates the lists; if its month is closed, the recalculation list (8.4) shows it (slice 3).

A button fills in the holidays with a fixed Jalali date. The lunar ones are entered each year from the official calendar, because they
cannot be calculated reliably.

## 5. Personnel

### 5.1 Employee (extends the HRMS document)

| Added field | Notes |
|---|---|
| national code, postal code | Already added by `party_identity` |
| father's name, identity-certificate number, place of issue, nationality | Needed by the insurance list |
| insurance number, insurance status | Insured · Other fund · Retired · Exempt; with dates |
| SSO job title and code | The list's own job table |
| tax status [ ] | Main employer · Other employer (flat rate) · Exempt, with from, to and document |
| highest education, staff category | Standard lists; used by the group report |
| hard job | Dated flag: no overtime, shorter hours, longer leave |
| military service status, veteran status | With document |
| Sheba (HRMS `iban`) | Check digits are verified; see 13.1 for who may change it |
| dependants [ ] | Relation, name, national code, birth date, **from**, **to**, counts for marriage allowance, counts for child allowance, reason it ends, covered by supplementary insurance from/to |

The marriage allowance follows a dated spouse row, not the single `marital_status` field. Child eligibility ends on the date in the
row; the system proposes it from the birth date and a study or disability document, and reminds before it ends.

### 5.2 Employment Contract (قرارداد کار) — submittable

| Field | Notes |
|---|---|
| employee, contract number, kind R, from R, to | A fixed-term contract needs an end date |
| full or part time, weekly hours | 44 is the legal full week, 36 for hard jobs |
| probation until | Checked against Art. 11 |
| duties, workplace →Payroll Site, rest day, notice, other clauses | Art. 10 content |
| term R | Permanent, Fixed Term or Specific Work |
| renews →Employment Contract, registered number and date | The chain of renewals; registration with the ministry if the company uses it. A renewal begins on the day after the renewed contract ends |
| headcount approval →Headcount Approval | 5.5 |

| Kind | How it is paid | In payroll | In headcount |
|---|---|---|---|
| Full time | Daily wage | yes | yes |
| Part time | Daily wage for the contracted share; allowances as the policy says (D15) | yes | yes |
| Hourly | Hours × hourly rate from the order | yes | yes |
| Consultant (person, no invoice) | Monthly fee; insurance and tax by the person's statuses (D14) | yes | yes |
| Board member, not an employee | Fee per meeting or month, yearly bonus; insurance and tax by the person's statuses (D14) | yes | no |
| Labour supply (تأمین نیرو) | Paid by the supplier; cost arrives as a purchase invoice | **no** | yes |
| Apprentice | By order; special rules are an open question (D16) | yes | yes |

Reminders run 60 and 30 days before a contract or a probation ends, once per stage, to the HR people who may see the record.

Days without a valid contract are paid by the order in force, and the calculation carries a note. Accepting that note is part of
approving the month (slice 3). A renewal with another kind of contract or other contracted hours needs a new order, because the order's
wage was set for the old one. Weekly hours left empty mean a full week.

### 5.3 Personnel Order (حکم کارگزینی) — submittable

The only source of pay terms. One order is in force from its effective date until the next one.

| Field | Notes |
|---|---|
| employee, contract R, order number, kind R | Hire, yearly raise, seniority step, promotion, transfer, correction, renewal, end |
| effective from R, issued on | Any day of a month |
| site R, department, designation, grade, job group, staff category | A transfer is an order |
| daily wage R, seniority base per day | For an hourly contract, the hourly rate |
| items [ ] | Pay item, unit, amount. Statutory allowances are not typed: the engine takes them from the parameter set |
| reason, previous order (shown), difference (shown) | — |

Checks at submit: the daily wage is not below the minimum for the category; the items exist in the policy; the date is inside a
valid contract. An order effective in a closed month is accepted and creates a recalculation (8.4); until slice 3 it names the months
to recalculate and the later orders to look at.

As built:

* **In force** is the submitted order with the latest effective date; of two with the same date, the one submitted last.
* **Sequence.** Hire comes first, and again only after an End. This is checked for a retroactive order and on cancelling as well. A
  draft that another order has overtaken must be saved again before it is submitted.
* **End** takes the last day of work and applies from the day after. It sets the relieving date and closes the contract; cancelling it
  takes both back. The employee's status is left to HR, and the report of 13.2 lists people who have left and are still active.
* **Employee record.** Site, department, designation, grade and staff category on the Employee are copied from the order in force,
  daily if an order takes effect later.
* **Pay of a full month** is calculated by the engine and kept in the order item by item, so that a reprint never changes. A draft that
  cannot be calculated can be saved, with the reason, but not submitted. An hourly order shows no monthly pay.
* **An order that a submitted slip has used** cannot be cancelled.

### 5.4 Personnel Order Run (صدور گروهی حکم)

Drafts orders for many people: the yearly raise (percentage plus daily amount, then the minimum-wage floor), the seniority step on
each anniversary, a bulk transfer. A company with a job-classification plan (طرح طبقه‌بندی مشاغل) keeps its wage per job group in a
dated table, **Job Group Wage**, and the run and the order take the daily wage from it. The run shows old and new pay per person,
accepts corrections per row, and submits the rows as ordinary orders.

As built:

* **Raise:** old wage × (1 + percentage) + daily amount, and at least the minimum wage. The daily amount and the minimum are taken by
  the contracted share for part time, and divided by the hours of a day for hourly contracts. Percentage and amount are proposed from
  the parameter set and can be changed. With a job group table, the table decides the wage instead.
* **Seniority base and the other fixed-wage items:** "Raised by the Percentage" or "Unchanged". There is no default; the user chooses,
  and the choice stays on the run. Which one the yearly wage decision asks for is a question for the specialist (D3).
* **An allowance in the order that falls below the newly approved amount** is taken out of the order with a note, so that the approved
  amount applies.
* **Seniority step:** on the anniversary of the hire, the amount of the parameter set, by job group where the set has steps by group,
  for the contracted share. After an End and a new hire the years count again from the new one. Somebody hired on 30 Esfand has
  the anniversary on 1 Farvardin when Esfand has 29 days.
* **Left out** of raises and steps: consultants, board members and supplied workers.
* **All or nothing:** one refused order means that none is made, and the message lists every reason. More than 50 people run in the
  background.

### 5.5 Headcount Approval (مجوز جذب نیرو) — submittable

Company, Jalali year, approving company, document and date, rows [ ] of department, site, contract kind, staff category and number.
A user of the approving company submits it. Submitting a contract compares the active contracts with the latest approval and, as the
company chose, does nothing, warns or refuses. Renewals never count as increases.

An empty cell in a row means "all". A contract must fit every row that covers it, each person counts once, and board members do not
count. The last approval stays valid in a later year until there is a new one. A contract that no row covers is treated as not approved.

### 5.6 From hire to first payroll

```mermaid
flowchart LR
  subgraph HR[HR]
    S1((New hire or renewal)) --> H1["Draft contract"]
    H2["Draft first personnel order"]
    H3["Register with the SSO within 15 days"]
  end
  subgraph MGR[Manager]
    G1{Approve contract and order?}
  end
  subgraph EMP[Employee]
    G2{Signs?}
    Z0(((Not hired)))
  end
  subgraph ERP[System]
    E1[["Check headcount, minimum wage, clauses, probation"]]
    G0{Valid?}
    E2[["Submit contract and order, create the salary assignment"]]
    E3[["Offer to connect a Tafsili account"]]
    Z1(((Ready for payroll)))
  end
  H1 --> H2 --> E1 --> G0
  G0 -- No --> H1
  G0 -- Yes --> G1
  G1 -- No --> H1
  G1 -- Yes --> G2
  G2 -- No --> Z0
  G2 -- Yes --> E2 --> E3 --> H3 --> Z1
```

### 5.7 Entering many people, and the trial of slice 2

**Personnel Import (ورود اطلاعات پرسنلی)** reads one Excel workbook with sheets for employees, family, contracts, orders and the pay
items of the orders. The user downloads the template, fills it in, has it checked, and then imports it.

* Headings and options may be Persian or English, dates Jalali or Excel dates, and digits Persian.
* All or nothing: every mistake is listed with its sheet and row, and nothing is saved while one is left.
* It runs with the user's own rights. A Sheba can only be imported by somebody who may change it (13.1), so payroll can add the bank
  accounts later with a second file. People who already exist are updated.

| Tried on the test site, with made-up people (2026-12-08) | Result |
|---|---|
| A yearly raise for 200 people, in one process | 200 orders submitted; wage and monthly pay of each equal the expected amounts |
| A yearly raise for 60 people, in the real background worker | 60 orders submitted in about 10 seconds, after some 3 minutes of waiting in the queue of the test machine |
| National code and Sheba | Right test values accepted, wrong check digits refused |
| Headcount | Refused, warned and off; renewals pass |
| Excel file with 60 people, one wage below the minimum, in the real background worker | Refused with the row and the reason; nobody saved |
| The same file, corrected | 60 employees, 60 contracts and 60 orders, submitted |
| Forms, report and prints in the browser, in Persian | Work; two layout faults of the prints were corrected |
| HR User | Sees and prints contracts without pay; personnel orders are refused |

## 6. Monthly inputs

### 6.1 Monthly Work Summary (کارکرد ماهانه) — submittable, one per month and site

Header: company, Jalali year and month, site, source (Manual, Excel, Attendance), prepared by, approved by.

| Row field | Unit | Notes |
|---|---|---|
| employee R | — | May appear on several sites in the same month |
| days on the site R | days | Over all sites they add up to the employed days of the month |
| paid leave, unpaid leave, absence, SSO-paid sick or maternity | days | With dates when the month has more than one segment (7.2) |
| mission days | days | — |
| overtime, night, Friday, holiday | hours | 10:30 is stored as minutes, not 10.3 |
| shift pattern, shift days | — | Morning–evening 10%, all three 15%, night with morning or evening 22.5% (Art. 56) |
| hourly leave, shortfall | hours | Hourly leave goes to the leave balance at month close |
| note | — | — |

Excel import shows every difference and error before saving, and never overwrites an approved summary. Checks: overtime above 4 hours
a day or for a hard job; more days than the month has; a person without an order; a person of the site who is missing.

### 6.2 Payroll Item Batch (اقلام موردی حقوق) — submittable

Bonuses, productivity pay, corrections, fines allowed by law, and benefits given outside the list. Rows [ ]: employee, pay item,
amount, site, belongs to month, note. Excel import as above. The header chooses the **mode**:

| Mode | Effect on the slip | Accounting |
|---|---|---|
| Pay with the slip | Added to pay; insured and taxed by the item's treatment | With the payroll voucher |
| Already paid or given | Not paid again; insured and taxed in the month; shown on the slip as information | None. It refers to the voucher that paid it |

The second mode is how purchase cards, clothing and gifts reach the tax and insurance bases. A report lists vouchers posted to the
benefit accounts that no batch refers to, so that none is forgotten.

### 6.3 Payroll Deduction Plan (کسور دوره‌ای) — submittable

One document for everything that repeats every month.

| Field | Notes |
|---|---|
| employee R, plan type R →Payroll Deduction Type, from R, to | — |
| amount rule | Fixed · Percentage of a base · Per covered person |
| total and instalments | For a loan: principal, instalment, number, opening balance. It stops when the balance is zero |
| employer share | Amount, percentage, or same as the employee |
| reference, guarantor (note) | Loan or policy number |
| pause | From, to, reason |

| Payroll Deduction Type | Payee | Employee share | Employer share |
|---|---|---|---|
| Savings fund (سهمین) | The fund | yes | usually |
| Loan from an outside lender | The lender | instalment | — |
| Loan from the employer (وام کارکنان) | — (reduces the receivable) | instalment | — |
| Supplementary, life and accident insurance | The insurer | by people covered | usually |
| Court order (حکم اجرایی) | The authority | within Art. 44: a quarter of the wage, never below the minimum wage | — |
| Cooperative, rent, other agreed | As set | yes | — |

The type holds the payee (a Supplier, or the related company), the accounts' purpose, the priority, whether the premium reduces
taxable pay (Art. 137), and the layout of the payee's list.

**Order when pay is not enough:** insurance and tax; court orders; advances; loan instalments; savings and insurance; other. What
does not fit is not lost: it is carried to the next month, shown on the slip and listed in a report. Net pay is never negative.

## 7. Calculation

### 7.1 Contract of the engine

`calculate(snapshot) -> result`. The snapshot has the month, the parameter and policy versions by day, the person's statuses,
segments, work rows, items, plans, advances, recalculation differences, other payments of the same month, and the year to date. The
result has lines and messages. A line has a pay item, side, site, month it belongs to, amount, rule, and the inputs of the rule.

* Arithmetic uses exact fractions. A line is rounded once, at the end, half up to the rial, except where the policy names another
  rule (SSO).
* A total is the sum of rounded lines. A split takes the rounded parts; the last part is the rest, so the parts always add up.
* A missing parameter, an unclassified item, or days that do not add up is an **error that stops the person's slip**. Nothing is
  assumed to be zero.

### 7.2 Segments

The month is cut on every day on which something changes: the order, site, dependants, insurance or tax status, parameter version,
hire or exit. Each segment knows its calendar days and its paid days.

Example: a 31-day month, 5,541,850 a day until the 15th and 6,000,000 from the 16th. The base wage is 15 × 5,541,850 +
16 × 6,000,000 = 83,127,750 + 96,000,000 = **179,127,750**.

Social-security rates can only change with a month, and the tax status is one for the whole month.

Unpaid days must fall in a segment, so the work summary asks for their dates when the person has more than one. A month with one
segment only needs the number.

### 7.3 Earnings

| Item | Formula |
|---|---|
| Per-day items | Σ segments: daily amount × paid days |
| Per-month items | Σ segments: monthly amount × the part-month share of the policy |
| Child allowance | children eligible in the segment × 3 × minimum daily wage × share |
| Hourly rate | (daily base of the policy) ÷ hours in a day |
| Overtime | hours × hourly rate × 1.40 |
| Night | hours × hourly rate × 0.35, when the person is not on a shift allowance |
| Work on Friday with another rest day | hours × hourly rate × 0.40 |
| Holiday work | hours × hourly rate × (1 + premium of the policy) |
| Shift allowance | base of the shift days × 10%, 15% or 22.5% |
| Mission | mission days × at least the daily fixed wage |

The daily or hourly wage of the order is checked against the minimum wage, times the contracted share. A shortfall is an error in the
order and stops the slip; it is never topped up silently. The check does not apply to fees.

**Details the engine had to settle.** The law or the switch leaves them open, so a specialist confirms them with the decision named.

| Case | What the engine does | With |
|---|---|---|
| Esfand of 29 days paid for 30 | Each paid day counts 30/29, for the items of the fixed wage and for shifts. Insured days stay 29 | D3 |
| Part month "by 30 days" | A full month gives the full allowance, also with 29 or 31 days; a part month gives days ÷ 30, at most 1 | D3 |
| Part month "not reduced" | Needs at least one paid day | D3 |
| A monthly item inside a daily base | Divided by 30 if the policy counts 30 days, otherwise by the days of the month | D2, D3 |
| Missing hours (کسر کار) | An unpaid fraction of a day for the fixed wage; the monthly allowances stay | D3 |
| An allowance in the order | May be above the approved amount, never below. The family rate pays nothing without a registered family member | D2 |
| Mission rate below the daily fixed wage | Refused | D13 |
| Night hours of a person with a shift allowance on every paid day | Refused, because only one of them is due | D2 |
| Tax brackets "by days" in a month of hire or exit | All limits are scaled, not only the exemption, by employed days and not by paid days | D5 |
| Hourly contracts | The insured days are entered; they are not derived from hours | D6, D15 |
| Insurable pay without an insured day | Not insured, with a note on the slip | D6 |
| An amount given once | Follows the insurance status of the person's last day in the month | D6 |

**Differences and deductions.** An earlier month may go up in one item and down in another, as long as the sum is not negative. An
overpayment is recovered with a deduction, not with a negative difference. If an employee's part of a plan does not fit into the pay,
it is carried, but the employer's part still belongs to the month in which it is due. A premium that does not fit fully does not
reduce the tax.

### 7.4 Social security

1. Insurable pay = the items the policy marks insurable, including "already paid" ones.
2. Floor and ceiling = insured days × the daily minimum and maximum. A person on two workshops has one ceiling, shared as the policy
   says. The floor is applied first, so the workshops together never insure more than the one ceiling.
3. Employee 7%, employer 20%, unemployment 3%, each rounded by the policy; the workshop's relief then reduces the employer share.
4. Status: "Other fund", "Retired" and "Exempt" have no contribution, but their days still appear in the checks of the list.

Retroactive differences are insured in the month they belong to, against that month's ceiling, or in the month paid, as the policy
says.

### 7.5 Salary tax

For all payments of one tax month together (the slip, settlements, batches already paid):

```
gross taxable = taxable items
              + allowances above the approved amount      (if the policy exempts up to that amount)
              + Eid above 1/12 of the annual exemption
              + benefits in kind above 2/12 of the annual exemption
taxable       = gross taxable − employee's insurance (as the policy says) − deductible premiums
tax           = brackets(taxable) − tax already withheld in the same month
```

* **Each month alone:** the annual brackets are divided by 12.
* **Year to date:** the brackets are multiplied by months ÷ 12, applied to the taxable pay since Farvardin or since the hire, less the
  tax already withheld. A negative result is withheld as zero and carried; refunds are the employee's matter with the tax office.
* **Other employer:** the flat rate on taxable pay, without the exemption (Art. 86 note 1).
* **Exempt:** zero, with the document that proves it.
* The limits of Eid and benefits in kind are used once per tax year, across all payments. Opening balances bring what was used before
  this system.

### 7.6 Worked examples

Values of Annex A for Ordibehesht 1405 (31 days). The policy choices are stated because they change the result. They are
**arithmetic examples, not a legal position**, and become golden test cases.

**Example 1.** Minimum wage with seniority base, married, two children, full month, 20 hours of overtime. Choices: premiums on the
fixed wage, 22/3 hours in a day, nearest rounding.

| Line | Calculation | Rial |
|---|---|---|
| Base wage | 31 × 5,541,850 | 171,797,350 |
| Seniority base | 31 × 166,667 | 5,166,677 |
| Housing | full month | 30,000,000 |
| Household goods | full month | 22,000,000 |
| Marriage | full month | 5,000,000 |
| Child | 2 × 3 × 5,541,850 | 33,251,100 |
| Overtime | 20 × (5,708,517 ÷ 22/3) × 1.40 | 21,796,156 |
| **Gross** | | **289,011,283** |
| Insurable | all except child | 255,760,183 |
| Employee's insurance | 7% | −17,903,213 |
| Tax | below 400,000,000 a month under either reading of D1 | 0 |
| **Net** | | **271,108,070** |
| Employer 20% and unemployment 3% | 51,152,037 + 7,672,805 | 58,824,842 |

**Example 2.** 40,000,000 a day, seniority base, married, one child, full month. Gross is 1,318,792,227. Insurable pay is
1,302,166,677 and the ceiling 31 × 38,792,950 = 1,202,581,450 applies, so the employee pays 84,180,702 and the employer
240,516,290 + 36,077,444. The tax shows why D1 and D5 must be answered (monthly method):

| Allowances (D1) | Employee's 7% (D5) | Taxable | Tax | Net |
|---|---|---|---|---|
| Taxed | Deduct all | 1,234,611,525 | 118,652,881 | 1,115,958,644 |
| Taxed | Deduct 2/7 | 1,294,740,598 | 133,685,150 | 1,100,926,375 |
| Exempt up to the approved amount | Deduct all | 1,160,985,975 | 102,197,195 | 1,132,414,330 |
| Exempt up to the approved amount | Deduct 2/7 | 1,221,115,048 | 115,278,762 | 1,119,332,763 |

**Example 3, two sites.** Example 1 with 20 days on site A and 11 on site B. The base wage splits 110,837,000 / 60,960,350 and
housing 19,354,839 / 10,645,161. The person has one slip, and each workshop's list has its own days.

**Example 4, retroactive change.** Housing rises from 9,000,000 to 30,000,000 after Farvardin was closed. The difference for a full
month is 21,000,000 of pay, 1,470,000 of employee's insurance, and 4,200,000 + 630,000 for the employer.

### 7.7 Payroll Calculation Record (سابقه محاسبه)

One per person and calculation, read-only, created by the system: source document, month, engine version, parameter and policy
versions, the snapshot and the result as JSON, and the lines as rows for reports. A new calculation replaces the active record and
keeps the old one as Superseded. The slip has an "Explain" button that shows each line with its rule and inputs in Persian. Lists,
provisions, reports and recalculations read the record and never recompute from today's data.

## 8. The monthly run

### 8.1 Payroll Month (ماه حقوق) — one per company and Jalali month

Holds the status, the checklist and who did each step when.

| Status | Reached by | From now on locked |
|---|---|---|
| Open | Created by the system or a user | — |
| Inputs approved | Payroll User, when every site's work summary is submitted | Work summaries, batches |
| Calculated | All slips exist without errors | — (inputs can be returned to Open) |
| Approved | Payroll Manager, after the variance report; not the person who calculated | Slips |
| Posted | Accounts, when the Payroll Posting is submitted | The slips' Payroll Entry |
| Filed | The insurance and tax lists are accepted | The lists |
| Closed | Payroll Manager, when the checklist is complete | Everything dated in the month |

A month goes back one step at a time with a reason, and only before it is Filed. **A closed month never reopens.**

### 8.2 Flow

```mermaid
flowchart LR
  subgraph SITE[Site or department]
    S((Month ends)) --> W1["Enter or import the work summary"]
  end
  subgraph PAY[Payroll User]
    P1["Check summaries, batches, plans"]
    G1{Complete?}
    P2["Read errors and the variance report"]
    G2{Corrections?}
  end
  subgraph MGR[Payroll Manager]
    G3{Approve?}
  end
  subgraph ERP[System]
    E1[["Payroll Entry creates the slips, engine calculates"]]
    E2[["Submit slips, create the draft posting"]]
    E3[["Publish payslips"]]
  end
  subgraph ACC[Accounting]
    A1["Dry run of the posting"]
    G4{Passes?}
    A2["Fix accounts or Tafsili"]
    A3["Submit the posting"]
    Z(((Payment, remittance, lists)))
  end
  W1 --> P1 --> G1
  G1 -- No --> W1
  G1 -- Yes --> E1 --> P2 --> G2
  G2 -- Yes --> P1
  G2 -- No --> G3
  G3 -- No --> P2
  G3 -- Yes --> E2 --> A1 --> G4
  E2 --> E3
  G4 -- No --> A2 --> A1
  G4 -- Yes --> A3 --> Z
```

* Normally one Payroll Entry per month and company. A second one is possible for people left out; the same person cannot be in both.
* HRMS marks a Payroll Entry as submitted even when some of its slips were skipped. The Payroll Month therefore counts the slips
  itself and submits the rest again.
* HRMS e-mails payslips on submit if its setting is on. The setting stays off; payslips are published by the month.
* Above 30 people HRMS works in the background. The Payroll Month shows progress and the list of failed people. A failed slip does not
  stop the others, but the month cannot be approved while one is missing.
* **Variance report:** per person against the previous month: new and gone people, change of net above a limit, changed items, zero
  or carried deductions, ceiling reached, contract missing.

### 8.3 Locks

The lock is our own check on `before_insert`, `before_save`, `before_submit`, `before_cancel` and `on_trash`. ERPNext's closed
Accounting Period does not check Payroll Entry.

| Document dated in the month | Inputs approved | Approved | Closed |
|---|---|---|---|
| Work summary, item batch | refused | refused | refused |
| Personnel order, dependant, status, deduction plan | allowed, slip marked outdated | refused unless the month is returned | accepted; creates a recalculation |
| Leave, attendance, mission | allowed, summary marked outdated | refused unless returned | accepted; creates a recalculation |
| Parameter set, policy | allowed, slips marked outdated | accepted; lists a recalculation | accepted; lists a recalculation |
| Salary slip, Payroll Entry | — | only the month's own actions | refused |

### 8.4 Payroll Recalculation (محاسبه مابه‌التفاوت) — submittable

For months that are closed or filed.

1. It lists the people and months affected by a reason: a parameter set, an order, a dependant, leave, a corrected summary.
2. It builds each old month's snapshot again with the corrected records and runs the engine.
3. It compares line by line with the stored record. Differences go **both ways**.
4. After approval, each difference becomes an input of the current month with the month it belongs to. An overpayment is a deduction
   within the limits of 6.3.
5. Insurance differences go to a supplementary list, or to the current one, by the policy.

Running it again gives no difference. A person who has left is settled through an Employee Settlement (11.1).

### 8.5 As built in slice 3, and where it differs from 8.1 to 8.4

The Payroll Month is the only way to make, change, submit or cancel salary slips and Payroll Entries of a company with Iranian
payroll; its buttons are Approve Inputs, Calculate, Approve, Send Back and Close. Above 30 people a step runs in the background.

| Decided while building | Why |
|---|---|
| One Payroll Entry per month, kept in step with the people of the month. No second entry for people left out | A late person is added to the month, which is sent back; two entries would need two postings |
| All slips are submitted together, or none | A month is approved as a whole; a half-approved month would show employees slips that may still change |
| Calculated goes back to Open directly; Approved goes back to Inputs Approved | Every step back from Approved cancels the slips, so the inputs need not be opened again unless they are wrong |
| "Calculate" only does what is missing or outdated; "Calculate Everybody Again" does all | A change of one person marks only that person's slip |
| A slip has one draft calculation record, updated in place. An approved record stays as Superseded when the slip is cancelled | Later months and recalculations read approved records only |
| Item batches have no "belongs to month" (6.2 has one); a difference of an earlier month only comes from a Payroll Recalculation | Its insurance and tax depend on the month it belongs to (7.4, 7.5), which only a recalculation works out; a batch is a plain amount of this month |
| A submitted Additional Salary of HRMS is read as an input and locked like a batch | Other HRMS documents make them; they must not be lost or change a paid month |
| Deduction plans and opening balances never change a paid month: refused from Approved on, also when Closed (8.3 says "creates a recalculation" for plans) | A recalculation does not deduct again what was deducted; the plan is ended or paused instead |
| A contract entered late does not touch a paid month | Only the personnel order decides the pay |
| The voucher of an "already paid" batch is typed in and looked up | Payroll has no right to read accounting vouchers |
| A month lists every change made after it was paid, and which recalculation settled it | Nothing is silently forgotten; a change that is cancelled before is removed from the list |
| Months before "Posted and Filed from Month" of the company settings, or all months while it is empty, are a trial and close from Approved | Parallel run beside the old system (15.2) until slices 4 and 5 exist |
| A company that starts during a tax year needs an opening balance for everybody employed before, also when everything is zero | Year-to-date tax and the yearly limits would otherwise be wrong without a warning |
| A salary slip or Payroll Entry that belongs to no month (made by HRMS before Iranian payroll was turned on) can still be cancelled; the month lists its people as problems until then, and its totals count only its own slips | Found in the trial: a leftover HRMS entry kept the month from calculating, and nothing could remove it |

**Recalculation, as built.** It starts from the last submitted recalculation of the person and month, or else from the slip. An
overpaid month becomes one deduction plan of the overpaid net pay (the amount less the insurance and tax withheld from it), spread
over the months chosen; insurance and tax of that month are corrected in its own lists, not by the slip (needs a specialist's
confirmation with D6). These are listed as problems and not settled: a month whose pay, insurance and tax do not all move in one
direction; insurance that changes without the pay; a person who has left (11.1); an earlier difference of the same month that is not
paid yet; and, year to date, two months of one earlier tax year in one payment. Two drafts for the same month and person cannot both be
submitted.

| Tried on the test site, with made-up people (2026-12-13) | Result |
|---|---|
| Two months in parallel, every rial worked by hand (tests) | Equal to the rial, also with leave, overtime, a raise, a leaver and a carried deduction |
| Every lock of 8.3, one by one (tests) | Refused or listed as in the table above |
| Example 4 of 7.6, upwards and downwards | Difference 21,000,000; insurance and tax differences as worked by hand; the overpayment recovered over two months; running again gives no difference |
| Nine months of a demo company, one after the other | Closed as a trial; Mehr and Aban (30 days) less than the 31-day months by the expected amount |
| 71 people in a month, each step in a forked background worker | Calculated in about 26 seconds, approved by a second person in about 33; 71 slips, one entry, 71 records, totals equal |
| Forms, reports, Explain and payslip print in the browser, in Persian and English | Work; an empty name column, three decimals of days and HRMS's Cancel button on a month's slip were corrected |
| A full suite of 177 tests, and 17 engine tests without the site | Pass |

Not tried: uploading the Excel file of a work summary or batch in the browser (the download was tried, the reading is covered by tests). On
this development bench one worker serves every site and the scheduler keeps its default queue full, so a job in the long queue waited
for more than 40 minutes; a live bench needs a worker of its own for the long queue.

**Reports and print:** Payroll Register (person × pay item, by site, with signatures in print), Payroll Variance (against the previous
month: new, gone, net and items above a limit, nothing paid, above the insurance ceiling, notes of the calculation such as a missing
contract or a carried deduction), Payroll Deductions (per payee: deducted, employer share, carried, balance) and the Persian payslip
(work, earnings, deductions, net in words, loans and savings, carried amounts, what was given already, the employer's share). All read
the stored records with the reader's rights. The Personnel Import has two more sheets, deduction plans and opening balances, which
only payroll may fill.

## 9. Accounting and payment

### 9.1 Payroll Posting (ثبت حسابداری حقوق) — submittable

Created as a draft when all slips of a Payroll Entry are submitted; also created by settlements and provisions. It belongs to the
accounting roles. It shows the voucher lines before anything is posted, with totals per site.

| Row | Debit | Credit | Dimensions |
|---|---|---|---|
| Each earning | expense or work in progress, from the site's account set | | cost center, project |
| Employer's insurance and unemployment | expense | | cost center, project |
| Employer's share of plans | expense | | cost center, project |
| Employee's and employer's insurance | | SSO payable | — |
| Salary tax | | tax payable | — |
| Plan deductions, both shares | | payable to the payee | party = payee |
| Employer loan, advance | | the receivable | party = employee |
| Net rounding | | or debit: the rounding account | — |
| Net pay | | wages payable of the main site's set | party = employee, or one total row |

* **Dry run.** Before submitting, the vouchers are built, saved and submitted inside a savepoint and rolled back. Every account,
  Tafsili and register error is listed together, by person and site.
* **Size.** ERPNext queues a Journal Entry of more than 100 rows and leaves it as a draft. The builder keeps each voucher at 90 rows or
  fewer by grouping people, and each voucher balances on its own. With "one total row" a month is normally one voucher.
* All vouchers of a posting are one transaction: all are posted or none.
* A voucher is cancelled only through its posting, with the linked-cancel pattern of cheques and year-end. A posting cannot be
  cancelled after a payment, a remittance or a filed list.
* The posting date is the last day of the month, or another date in an open fiscal period.

**Example voucher**, Example 1 (all on one site):

| Account purpose | Debit | Credit |
|---|---|---|
| Wages and allowances | 289,011,283 | |
| Employer's insurance | 58,824,842 | |
| SSO payable (17,903,213 + 58,824,842) | | 76,728,055 |
| Wages payable, employee | | 271,108,070 |
| **Total** | **347,836,125** | **347,836,125** |

### 9.2 What is still owed to a person

Wages payable per person and month = net pay of submitted slips and settlements − submitted payments. It is computed from payroll
documents and does not depend on the account's type. A check compares it with the ledger balance of the wages-payable accounts and
lists differences, for example a wage paid by a hand-made voucher.

### 9.3 Payroll Payment (پرداخت حقوق) — submittable

| Field | Notes |
|---|---|
| kind R | Wages · Advance (مساعده) · On account (علی‌الحساب) · Settlement |
| payment date, company bank account or cash, month | — |
| how much | All owed · A percentage · An amount per person · Up to a limit per person · By hand |
| rows [ ] | Employee, slip, owed, pay now, Sheba, deducted in month (advances) |
| bank file format, file, bank tracking number | — |

* Wages can be paid in any number of parts; each row lowers what is owed. Nobody is paid more than is owed.
* An advance or on-account payment has no slip yet. It is posted to the advances account and becomes an input of the month it names.
* On submit it creates the bank voucher, with the same size and cancel rules as 9.1. Returned transfers are entered per row and are
  owed again.
* **Bank file:** a plain Excel list is always available. Bank formats are separate, versioned exporters, written when the bank's
  specification is known.
* A Sheba that changed since the last payment is marked, and must be confirmed by someone other than the person who changed it.
* Payment by cheque uses the app's Cheque document.

### 9.4 Payroll Remittance (پرداخت کسور به ذی‌نفعان) — submittable

One per payee and period: the SSO (per workshop and row), the tax office, the savings fund, lenders, insurers, courts. It collects
the unpaid credits of postings with their people, shows employee and employer shares, makes the list in the payee's layout, records
the payment ID or cheque, and posts the payment. An open remittance after its deadline is on the dashboard. A company that is paid by
related companies can open the payer's list; nothing is posted in its books automatically.

### 9.5 As built in slice 4, and where it differs from 9.1 to 9.4

**Account sets.** A Payroll Account Set names the wages payable account, the rounding account and rows of a *purpose* or a *pay
item* with a debit account, a credit account and, for a credit account that needs a party that is not the person, that party. A site
names its set; the company settings name the default set. A line's account is searched in this order: the pay item in the site's
set, its purpose there, the pay item in the default set, its purpose there. Nothing found is a problem naming the item and the site;
nothing is guessed.

| Calculation line (engine rule) | Purpose | Debit | Credit, party |
|---|---|---|---|
| base, seniority, difference; a given amount in the fixed wage | Wages and Salaries | its account, site's cost center and project | — |
| overtime, night, Friday, holiday, shift | Overtime, Shifts and Holidays | same | — |
| housing, goods, marriage, child | Statutory Allowances | same | — |
| mission; a given amount outside the fixed wage | Benefits | same | — |
| employer's insurance and unemployment | Employer Insurance | its account | Insurance Payable |
| employer's share of a plan | Employer Share of Plans | its account | Deductions Payable, party = the payee of the deduction type |
| employee's insurance | Insurance Payable | — | its account |
| salary tax | Tax Payable | — | its account |
| plan of the kind Advance | Advances | — | its account, party = employee |
| plan of the kind Loan without a payee | Employee Loans | — | its account, party = employee |
| any other plan or single deduction | Deductions Payable | — | its account, party = the payee if the type names one |
| rounding brought / carried | the set's rounding account | brought | carried; party = employee where the account takes one |
| net pay | the set's wages payable, of the person's main site | — | party = employee, or one total row |

Lines that are information only (already given, carried) are not posted.

| Decided while building | Why |
|---|---|
| The posting is rebuilt from the approved records when it is checked and again when it is submitted | A draft never goes stale; what is posted is what the records say at that moment |
| "Check the Vouchers" submits every voucher in a savepoint and rolls it back; problems are listed by voucher with the account and the people of the row | ERPNext's own refusals (a disabled account, a closed period, a missing Tafsili) are found before anything is posted |
| Rows are added up by account, party, cost center, project and Tafsili; people are grouped so a voucher has at most 90 rows; each person balances, so each voucher does | ERPNext queues a voucher above 100 rows |
| A cost row carries the site's cost center and project; a balance row carries neither | A liability is the company's, not the site's |
| On an account that takes no party but has a Tafsili layer the company connected to Employee, the person's leaf is filled from the company's own Tafsili rules | Wages per person in the ledger without a party on an expense account; the company decides whether it wants this |
| A person whose line has no account is not checked for balance | Otherwise one missing account is reported once more for every person |
| A trial month (before "Posted and Filed from Month") is never posted; only an Approved month is posted; posting makes it Posted, cancelling the posting makes it Approved again | 8.5 |
| A posting cannot be cancelled while a payment or remittance of the month is submitted | 9.1 |
| Vouchers point back to their document (two fields on Journal Entry) and are cancelled only through it | The linked-cancel pattern of cheques |
| Owed = net pay of the Active records of Posted (or later) months less wages paid and not returned | 9.2; a month that is not posted cannot be paid |
| An advance or on-account payment makes a submitted deduction plan of the type named in the company settings, from the month it names (which must be open), spread over the months chosen; on account is one month | It becomes an input of that month (9.3) with the plan's own carry and pause rules |
| A returned transfer is a reversing voucher dated the day it is entered; the row is owed again | 9.3 |
| The Sheba of each row is compared with the Employee's version history since the person's last payment; the one who changed it cannot submit | 9.3 |
| Owed and remittances count only months with a submitted posting, not every month that is Posted or later | Found in the browser: months closed as a trial are Closed too, and were shown as owed although the other system paid them |
| Accounting may *select* a Payroll Month (13.1 gives it nothing): it picks the month in a payment or remittance but cannot open it. Payroll Cost by Site is asked for by posting, not by month | Found in the browser: the forms and the report were refused to accounting; Frappe also warns about a report filter of a doctype that may only be selected |
| A remittance collects the month's lines not paid on yet: SSO per workshop (employee, employer, unemployment), the tax office, or the payee of a deduction type (both shares); its voucher debits the very account the posting credited | The liability is cleared where it was made |

**Not built in slice 4:** provisions, moved to slice 5 by the owner on 2026-12-13 (11.2: they use the settlement rules, with D4 and D8 open; the account purposes Provision Expense and Provision Liability exist already), settlement payments,
payment by cheque, bank file formats (only the plain Excel list), the payee's own list layout and deadline on the dashboard, SSO
rows within a workshop, and totals per site on the posting form (the report Payroll Cost by Site shows them).

**Reports.** Payroll Cost by Site: pay items and employer cost per site, cost center, project and account, with the month's cost in
the ledger and the difference. Unpaid Wages: net, paid and owed per person and month, with the balance of the wages payable accounts
in the ledger and the difference.

| Tried on the test site, with made-up people (2026-12-13) | Result |
|---|---|
| One month of four people on two sites, with a savings plan with an employer share, a loan and income tax, posted | The ledger equals the records per site (cost centers), per item (wages, insurance, tax), per payee (the fund) and per person (wages payable); the cost report's difference is 0 |
| The same month with vouchers of at most 8 rows | Several vouchers, each balanced, together equal to the posting |
| A disabled tax account in the last voucher | The check names voucher and account; submitting is refused; no voucher, no ledger entry, the month stays Approved |
| No account for tax | One problem naming the item and the site |
| Site B with its own set for wages only | Its wages go to its own account, everything else to the company's set |
| Wage account with a Tafsili layer of people | Each person's wages under their own leaf, equal to their records |
| Three payments: 50 %, 1,000,000 each, all owed | Owed is 0 for everybody, the wages payable balance is 0 per person, Unpaid Wages equals the ledger after each step; a fourth rial is refused; a returned transfer is owed again |
| SSO, tax office and fund remittances | Each liability is 0 afterwards; paying the tax office twice is refused |
| An advance in an open month | Debited to the person's advance, deducted by the month, the advance balance is 0 after posting; cancelling the posting opens it again |
| A month closed as a trial | Nothing of it is owed |
| In the browser, as a user with only the accounting roles: the demo month of 71 people made live, checked, posted; paid 50 %; one transfer returned; SSO remitted | One voucher of 75 rows; wages payable equals the month's net pay (15,547,908,385); the cost report's and Unpaid Wages' differences are 0; insurance payable is 0 after the remittance; the bank list is an Excel file; the payment form read in Persian. Payroll Manager sees the posting without Check or Submit |
| A full suite of 189 tests, and 17 engine tests without the site | Pass |

## 10. Statutory lists

### 10.1 Insurance List (لیست بیمه) — submittable

One per workshop, contract row and month, plus numbered supplementary lists. It is a **snapshot** of calculation records.

| Level | Data |
|---|---|
| Header | Workshop code, name, employer, address, list number, year, month, contract row, number of people, totals of days, daily wage, monthly wage, benefits, insurable pay and contributions, rates |
| Row | Insurance number, national code, names, father's name, certificate number and place, birth date, sex, nationality, job title and code, start and end date in the month, days, daily wage, monthly wage, benefits, insurable pay, total pay, seniority base, marriage allowance |

Statuses: Draft, Checked, Exported, Accepted, Paid. Checks before export: every person with insured days is in exactly one row per
workshop; totals equal the records and the SSO payable of the posting; identity data is complete; leavers have an end date.

**Export:** the two files DSKKAR00 and DSKWOR00 in the SSO's encoding. The official template is **not available yet** (D7), so the
field mapping is not in this document. Exporters are versioned by list format, and the snapshot already holds all the data above.

### 10.2 Tax List (لیست مالیات حقوق) — submittable

One per company (or tax workshop) and month, plus corrections. Rows: identity, job, employment and tax status, days, continuous cash
pay, other cash pay, overtime, Eid, benefits in kind, exemptions by kind, insurance deducted, taxable pay, tax. The same statuses
and checks. The file layout is also open (D7).

### 10.3 Filing

```mermaid
flowchart LR
  subgraph ERP[System]
    S((Month posted)) --> E1[["Build both lists from the records"]]
    J1{{"split"}}
    X1[["Export insurance files"]]
    X2[["Export tax files"]]
    J2{{"join"}}
    Z(((Month filed)))
  end
  subgraph PAY[Payroll User]
    G1{Totals agree?}
    P1["Correct the source"]
    U1["Upload to the SSO"]
    U2["Upload to the tax office"]
    G2{Accepted?}
    G3{Accepted?}
    S2((Error found later)) --> P2["Recalculation, then a supplementary or corrected list"]
    Z2(((Correction filed)))
  end
  subgraph ACC[Accounting]
    A1["Pay the SSO by the end of next month"]
    A2["Pay the tax by the end of next month"]
  end
  E1 --> G1
  G1 -- No --> P1 --> E1
  G1 -- Yes --> J1
  J1 --> X1 --> U1 --> G2
  J1 --> X2 --> U2 --> G3
  G2 -- No --> X1
  G3 -- No --> X2
  G2 -- Yes --> A1 --> J2
  G3 -- Yes --> A2 --> J2
  J2 --> Z
  P2 --> Z2
```

Uploading is done by a person on the official sites. The system sends nothing to them.

### 10.4 As built in slice 5, and where it differs from 10.1 to 10.3

* **Columns are the company's.** Each item of the policy says its column in the insurance list (wage of the days, or benefits) and
  in the tax list (continuous cash pay, continuous non-cash benefits, overtime, other cash pay, other non-cash benefits, Eid, leave
  paid out, severance). The standard items name no column, and a column is not asked at submit: a list names the item that has none.
  The tax columns are **provisional** until the official layout is known (D7).
* **A list is a snapshot built on save** from the active records of the month, not from recalculations. It needs a submitted posting
  of the month. There is one main list per workshop and contract row, and one main tax list per tax workshop ID; the tax workshop is
  the one named by the insurance workshop of the person's site.
* **Supplementary lists** (insurance) and **correction lists** (tax) take the lines that belong to the month from later records that
  no list has taken yet. Each row keeps the records it came from.
* **Statuses:** Draft, then Checked on submit, Accepted with the date and tracking number (Payroll Manager), and Paid by itself when
  nothing is left to remit to that payee for the month. **Exported is left out** until there is an exporter (D7).
* When all the main lists a month needs are accepted, the month moves from Posted to **Filed**. An accepted list cannot be cancelled;
  the posting cannot be cancelled while submitted lists exist.
* **Benefits** in the insurance list are the insurable pay less the wage lines. The base of a main row is the largest base of the
  person's records times the contract row's share; of a supplementary row, the employee's share divided by the employee's rate.
* The identity a row needs: insurance number, national code, first and last name, father's name, birth date, sex and job title. A
  missing one is named; the list cannot be submitted.
* **Statutory check** (13.2): per month, the insurance and tax of the records that belong to it, of its submitted lists, the
  difference, and what was remitted. The records and lists are read by the month the lines belong to; remittances by the month they
  pay, so an amount added later and remitted with a later month shows here as a difference of that month. Trial months
  before the company's live date are left out: they are neither posted nor filed.

## 11. Settlement, provisions, year end

### 11.1 Employee Settlement (تسویه حساب کارکنان) — submittable

| Field | Notes |
|---|---|
| purpose R | Termination · Yearly · Claim for past years |
| employee R, date R, reason | Contract end, resignation, dismissal, retirement, disability, death, decision of a dispute body |
| service periods (shown) | From contracts and opening balances; unpaid periods shown |
| lines [ ] | Pay item, **belongs to year or month**, base, quantity, amount, calculated or given, insurance and tax treatment |
| deductions [ ] | Open loans, advances, carried deductions, goods not returned |
| already provided, already paid on account | From provisions and earlier settlements |
| agreement or decision | Number, date, body, attachment; instalments [ ] of date and amount |

**Calculated lines**

| Line | Rule |
|---|---|
| Severance | days per year of service by reason × daily base of the policy × service ÷ year. Days: 30 for contract end, dismissal and retirement (Arts. 24, 27, 31; resignation and death: D4), 60 for disability from work (Art. 32), 45 for an unjustified dismissal (Arts. 20, 165) |
| Unused leave | balance × daily base of the policy (Art. 71) |
| Eid | 60 days of the base, at most 90 × the minimum daily wage, by the months worked; each month at most 1/12 of the cap |
| Last month's pay | Not here: it is the ordinary slip of the month |

* **Yearly** settlements are made in bulk: Eid and, as the policy says, severance and excess leave. If severance is paid "on
  account", a later termination recomputes it for the whole service and subtracts what was paid.
* **Claims for past years** have given amounts per year, also for a person who left long ago and has no slip in the system. The lines
  carry their own insurance and tax treatment and the year they belong to, and go to supplementary lists. The 4% for hard and harmful
  jobs (Art. 76 note 2) is such a line. It is an employer cost, with an instalment plan.
* A settlement has its own calculation record. Its taxable part joins the tax base of its month (7.5). It posts through 9.1 and is paid
  through 9.3, in instalments if agreed. If the person owes money at the end, the rest becomes a receivable.

```mermaid
flowchart LR
  subgraph EMP[Employee]
    S1((Resigns)) --> N1["Written notice, works the notice month"]
    G3{Signs?}
  end
  subgraph MGR[Manager]
    S2((Contract end, dismissal, retirement, death)) --> M1["Decide the reason"]
    G2{Approve?}
  end
  subgraph HR[HR]
    H1["Exit tasks: goods, access, documents"]
    H2["Notify the SSO, end date on the list"]
  end
  subgraph PAY[Payroll User]
    P1["Settlement draft, calculated"]
    G1{Person owes money?}
    P2["Agree on repayment within the legal limits"]
  end
  subgraph EXT[Dispute bodies]
    X1["Decision"]
  end
  subgraph ERP[System]
    E1[["End order, last slip"]]
    E2[["Submit, post, pay"]]
    Z(((Left)))
  end
  N1 --> H1
  M1 --> H1
  H1 --> E1 --> P1 --> G1
  G1 -- Yes --> P2 --> G2
  G1 -- No --> G2
  G2 -- No --> P1
  G2 -- Yes --> G3
  G3 -- Yes --> E2 --> H2 --> Z
  G3 -- No --> X1 --> P1
```

### 11.2 Payroll Provision (ذخایر کارکنان) — submittable

One per company, date and kind (Eid, severance, leave). For each person it computes the **full liability at the date** with the same
engine rules as a settlement and posts the difference from the balance already provided. A raise or a correction therefore corrects
the provision by itself. It posts through 9.1 to the site's accounts. A settlement first uses the provision and posts only the rest
as expense.

Whether a company provides monthly or only at year end is a setting, separately for each kind (4.1).

### 11.3 Year end

* **Tax and leave year:** Farvardin to Esfand, whatever the company's fiscal year is. Provisions and postings follow the fiscal year.
* **In Esfand:** yearly settlement; leave carried forward up to 9 days (Art. 66) and the rest by the policy; check of the year-to-date
  tax; list of unused limits.
* **In Farvardin:** new parameter sets, an order run for the raise, the new holiday calendar, new leave allocations. The wage circular
  often comes late. Payroll can run on the old values, and the recalculation pays the difference.

### 11.4 As built in slice 5, and where it differs from 11.1 to 11.3

**Rules and switches.** Three engine rules, Eid, Severance and Unused Leave, which an item of the policy can also carry as a given
amount in a monthly slip. The Labour Code's days per year of service are in the law module (contract end, dismissal and retirement
30, disability 60, unjustified dismissal 45). Everything else is a policy switch, required at submit, waiting for D4 and D8:

| Switch | Choices |
|---|---|
| Base of severance, of Eid, of unused leave | Fixed wage, or the other bases the policy offers |
| Yearly payment of severance | Not paid yearly · final · on account |
| Service counted by | Days ÷ 365 · months ÷ 12 · not used. **Added to D4**: the law does not say how a part year is counted |
| Severance on resignation, on death | Not used, or "days below" with the days a year |
| Yearly leave above the 9 days carried | Lapses · is paid · not used |

The wage parameter set has the Eid days (60) and the cap in days of the minimum wage (90).

**Amounts.** The daily base is that of the person's orders on the last day of work. Eid = min(Eid days × base, cap × minimum daily
wage) × months ÷ 12, less the Eid paid this year; the months are the **days employed** in each Jalali month of the year (unpaid leave
is not subtracted). Severance = days a year × base × service, less what was paid on account; the service comes from the contracts and
earlier settlements, less the unpaid days of the records and those entered from before the system. The leave balance is entered, or
proposed from Frappe HR when the settings name the yearly leave type.

**Settlement document.** Termination, yearly or claim for past years. "Calculate" fills the calculated rows and leaves the rows a
person added (a claim, what an agreement adds). Submit makes an active calculation record and a draft posting. Rules:

* **Not insured.** An insurable item stops the settlement (D6).
* **Tax:** the taxable part joins the tax base of its month with the slip, and the year-to-date tax counts settlement records.
* **A termination deducts the whole open balance** of loans and advances. What does not fit stays receivable in the ledger. The limits
  of Arts. 44 and 45 are **not applied** here: to be confirmed by the specialist.
* A claim gives each amount its year. It is refused when the policy taxes differences in the month they belong to, which a claim
  cannot do yet.
* A settlement cannot be dated in a filed or closed month, or in one whose main tax list is submitted.
* **Yearly settlements in bulk:** one calculated draft per person employed on the date, for payroll to check and submit.

**Posting and payment.** A Payroll Posting is of a Payroll Entry, an Employee Settlement or a Payroll Provision, exactly one. A
settlement's posting debits the provision for the part it holds (when that kind is provided) and the expense for the rest, and keeps
on the settlement which provision it used and how much. Only the posting of a Payroll Entry moves the month. A payment of the kind
"Settlement" pays what a posted settlement still owes, in parts, and remittances take the withholdings of posted settlements.

**Provisions.** One per company, kind and date; the date must be a month end (monthly) or the fiscal year end (yearly), as the
settings say, and a kind that is "Off" has none. It covers the people with a contract in force on the date that payroll
pays under the Labour Code (not consultants, board members or supplied workers), and those who still have something
provided. For each person it works out the liability L at the date as if the contract ended
then, takes what is provided P (the L of the person's last provision, less what posted settlements took from it) and posts L − P,
provision expense against provision liability. So the provision account always equals the last liability worked out. A person who
left and has nothing provided drops out.

**Group headcount and cost** (13.2), without training: per site, contract kind, staff category and, optionally, education: the
average number over the months of the period, and base, overtime and other cost per person and month from the active records. The
cost of supplied workers is the movement of the labour supply accounts of the settings, shared over their person-months. Without
the education split, each row shows the number of the latest approval of the year. A group viewer of a parent company may read it
for the companies below.

**Browser check (2026-12-13, demo company).** Both lists of 1405/09 were built, submitted and accepted, and the month became
Filed; the statutory check showed no difference for it. A termination in 1405/10 was calculated, refused in the filed month,
submitted, posted with its Eid partly from the Eid provision of 1405/09/30, and paid in part. Found and fixed there: list rows
without the person's name; "Build Again" and "Calculate Again" did nothing on an unchanged document; trial months showed as
differences; a provision counted people without a contract, and Eid of a later settlement as already paid; the working of a
settlement printed raw numbers and keys.

Not built: exporters (D7), the instalments of an agreement, the 4% of hard and harmful jobs as its own rule (a claim line carries it),
the reports of limits used, provisions and leave balance.

## 12. Leave, attendance and other HR processes

HRMS has usable documents for most of this. The column "added" is what the Iranian practice needs on top.

| Process | HRMS documents used | Added |
|---|---|---|
| Yearly leave | Leave Type, Leave Allocation, Leave Application, Leave Adjustment | Allocation per Jalali year: 26 working days, more for hard jobs, by service in the first year; optional limit to what is earned so far; carry-forward of at most 9 days |
| Hourly leave | — | **Hourly Leave** (date, from, to, approver). The month's hours ÷ the policy's hours in a day become one Leave Adjustment at month close |
| Event, Hajj, unpaid, sick and maternity leave | Leave Type, Leave Application | Types with their legal limits. Sick and maternity days are unpaid by the employer and appear in the insurance checks. HRMS's partially paid types are not used |
| Attendance | Employee Checkin, Shift Type, Shift Assignment, Attendance | Device import; the month's work summary is **proposed** from attendance and approved by a person; Jalali monthly sheet |
| Overtime | — | Request and approval before the work; the summary takes the smaller of approved and worked hours, or reports the difference |
| Missions | Expense Claim for the costs | **Mission Order** (حکم مأموریت): place, distance or overnight, dates, days, approver. Feeds mission days |
| Recruitment | Job Requisition, Opening, Applicant, Interview, Offer | The requisition is checked against the headcount approval; Persian forms |
| Onboarding and exit | Onboarding and Separation templates | Tasks for SSO registration within 15 days, medical check, guarantees, goods; the SSO notice at exit |
| Employment guarantees (cheque or promissory note) | — | **Employment Guarantee**, linked to the contract; both kinds go to the memorandum (انتظامی) accounts (15.11) |
| Training | Training Program, Event, Result | Hours per person for the group report |
| Appraisal | Appraisal Cycle, Template, Goal | Persian templates; the result can fill an order run or an item batch, never change pay by itself |
| Discipline | Employee Grievance for complaints | **Disciplinary Record**: warning, decision, documents. Art. 27 dismissals need earlier written warnings |
| Self-service | HRMS mobile pages (Gregorian) | Desk pages with Jalali dates: payslip, leave, hourly leave, mission, loan balance. **Employee Change Request** for address, dependants and Sheba, approved by HR |

```mermaid
flowchart LR
  subgraph EMP[Employee]
    S((Needs leave)) --> P1["Request: yearly, hourly, event, unpaid, sick, maternity"]
    P2["Send the medical certificate to the SSO"]
    Z2(((Withdrawn)))
    G2{Take it unpaid?}
  end
  subgraph ERP[System]
    G0{Kind?}
    G1{Enough balance?}
    E1[["Record leave and attendance"]]
    G4{Month closed?}
    E2[["Add to the recalculation list"]]
    Z1(((Recorded)))
  end
  subgraph APP[Approver]
    G3{Approve?}
    Z0(((Rejected)))
  end
  P1 --> G0
  G0 -- Yearly, hourly, event --> G1
  G0 -- Unpaid --> G3
  G0 -- Sick, maternity --> P2 --> G3
  G1 -- Yes --> G3
  G1 -- No --> G2
  G2 -- Yes --> G3
  G2 -- No --> Z2
  G3 -- No --> Z0
  G3 -- Yes --> E1 --> G4
  G4 -- Yes --> E2 --> Z1
  G4 -- No --> Z1
```

### 12.1 As built in slice 6 (leave and attendance), and where it differs from the table above

HRMS keeps leave, shifts, check-ins and attendance. What is added lives in the app's `attendance` package. The proposal never posts
or pays anything: a person checks it and submits the work summary as before.

**Leave types.** The company makes its own HRMS Leave Types. Which column of the work summary a type fills is decided by two
switches: HRMS's *leave without pay* (unpaid leave) and the new *paid by the Social Security Organization* (sick and maternity).
Every other type is paid leave. Partly paid types are refused. The legal limits of event, Hajj, sick and maternity leave are not
built in: the company enters them on its leave types with HRMS's own fields (most days, most days in a row, holidays included).

**Yearly allocation.** A **Yearly Leave Allocation** per company and Jalali year lists everybody with a contract under the Labour Code
in that year who has no allocation yet, and on submit makes one HRMS Leave Allocation per person, from the first day employed to the
end of Esfand. A person hired later is allocated by another one. The days are worked out day by day:

* entitled = Σ over the days employed in the year of (yearly leave days, or the hard-job days on a day of a hard and harmful job)
  ÷ days of the year, to two decimals. Both numbers are new fields of the **wage parameter set**, so they are dated and evidenced
  like every legal value. The hard-job number is left for the company to enter from the official text (Annex A);
* carried = the HRMS balance on the last day of the year before, at most 9 days (Art. 66). What is above the limit is shown; it lapses
  or is paid by the yearly settlement of 11.4, as the policy says. A balance below zero is carried as it is; if it is larger than
  the new year's days, the allocation is refused.

**Balance earned so far.** An allocation holds the whole year, but on a day of the year only the share of the days up to that day is
earned: balance = HRMS balance − entitled × days left in the allocation ÷ its days. Settlements and provisions (11.4) now read this
balance. A setting *leave only up to what is earned* refuses yearly leave beyond it.

**Hourly leave.** An **Hourly Leave** document (date, from, to, reason, approver). The work summary proposes its minutes. When a month
is **approved** (not closed, as the table above said), the hourly leave of the approved months of the year ÷ the policy's hours in a day
becomes the days of one HRMS Leave Adjustment of the year's allocation. HRMS allows a single adjustment per allocation, so it is
cancelled and made again each month; sending the month back takes its hours out again. A hand-made adjustment on the same allocation
is refused with a message. A company that names no yearly leave type keeps the balance outside the system, as before.

**Missions and overtime.** A **Mission Order** (destination, distance, overnight, purpose, approver) is refused below 50 km without a
night away (Art. 46). An **Overtime Request** (date, hours, reason, approver) is refused above 4 hours (Art. 59) and in a hard and
harmful job. Only the approver, or an HR Manager, submits either; an empty approver is the employee's leave approver. With the setting
*overtime needs approval* the proposal takes the smaller of the approved and the worked overtime and notes the difference.

**Devices.** An **Attendance Device Import** reads an Excel or CSV file: the person's number in the device (the employee's
*Attendance Device ID*), the date (Jalali or Gregorian, with or without the time), the time, and optionally In or Out in English or
Persian. Saving lists unknown numbers and unreadable lines, and submitting is refused while there are any. Submitting adds the
check-ins that are not there yet; cancelling removes them, unless attendance was marked from them.

**The proposed work summary.** *Propose from Attendance* on a draft summary lists the people as before and fills each row. Each day is,
in this order: a mission day; a day of full leave (on a holiday only for a type that includes holidays); a rest day or holiday; absent
(no work and no attendance, or attendance marked absent); or present. The worked spans of a day come from its attendance if it has
times, else from its check-ins taken in pairs; attendance marked present without times is the whole shift. The shift of a day is its
Shift Assignment, else the employee's default shift; a day shift reads the whole calendar day, and a shift that passes midnight reaches
into the next morning. From the spans:

| Column | Proposed as |
|---|---|
| overtime | Work outside the shift on a working day, before and after it |
| night | Work between 22:00 and 06:00 (Art. 53), also on rest days |
| Friday, holiday | All work on a weekly rest day, on another holiday |
| shortfall | Minutes of the shift not worked, less hourly leave, half a day of paid leave and the grace periods of the Shift Type |
| hourly leave | The submitted Hourly Leave of the days |
| shift, shift days | From the new *part of the day* of the Shift Types worked (morning, evening, night): morning and evening, all three, or night with one of them (Art. 56); the days are those worked in them |
| worked | Only for an hourly contract |

The row's note lists what needs a look: a check-in without its pair, overtime above the approval or above 4 hours, attendance on leave
without an approved application. A person without an HRMS holiday list is refused, since every Friday would be absence. **HRMS 16
reads holiday lists from Holiday List Assignments**, not from the employee or the company field, so the company assigns its list there.

**Locks (8.3).** Leave Applications, Attendance, Hourly Leave, Mission Orders and Overtime Requests are checked when submitted or
cancelled. In an open or calculating month they mark the submitted work summaries of the person as **outdated** (and in a calculating
month the slips as well); an approved or posted month refuses them; a filed or closed month remembers a recalculation. Approving the
inputs is refused while a summary is outdated, until it is amended or someone confirms it is *still correct*.

**Reports.** *Jalali Attendance Sheet*: a month, person by person, day by day in Jalali days, with a code per day. *Proposed and
Entered Work*: the submitted summaries of a month beside the proposal, one line per difference; it is the check of the pilot month.

**Open points, added as D19.** The hard-job leave days; leave of part-time and hourly contracts (allocated in full days now); whether
the earned share is also what a settlement before the year end pays (it is now); whether work before the start of a shift is
overtime (it is now); whether work on a rest day beyond the hours of a shift is also overtime (it is not now).

**Results (2026-12-13).** 13 tests: seven of the day on its own (overtime before and after, grace, hourly leave, a night shift across
midnight, a rest day, unpaired check-ins, rotations) and six with the database: entitlement by days and hard job, carried at most 9
with the balance earned so far, a **pilot month whose proposal equals the summary worked out by hand** in every column and leaves the
comparison report empty, leave arriving after the summary (outdated, refused while approved) with hourly leave going to the balance
and back, the Art. 46 and 59 refusals, and a device file with Persian digits and words. The whole suite passed afterwards: 208 tests on the site, and the tests without one. **Not done
here:** a real pilot month, which needs a company's devices and a month of its people; the hard-job days and D19.

**Browser check (2026-12-13, demo company, as the HR Manager in Persian).** The yearly allocation of 1405 listed 71 people (26 days
for a whole year, 21.8 for a contract ending on 1405/10/30, 8.48 for those who joined on 1405/09/01) and made 71 HRMS allocations; a
device file of 3,682 lines, half with Persian digits, became check-ins; a mission, an overtime request, hourly leave and two leave
applications were submitted, and a 30 km mission with no night away was refused with Art. 46. "Propose from Attendance" filled the
1405/10 summary with each made-up case in its column (2:00 approved of 2:30 worked, with a note). A leave entered after submitting
marked the summary outdated with the banner; the comparison report showed that one difference and "Still Correct" cleared the mark.
Three faults found and fixed: listing employees kept the empty row a new form brings; the two attendance reports asked to read the
payroll month, which the HR roles may only pick; and Frappe tests reading on a link filter before picking and leaves a notice, so
their month filter is a pick list.

## 13. Permissions, reports, prints

### 13.1 Roles (proposal, D12)

R read, W write, S submit, C cancel, **own** = own records only, **agg** = totals without names.

| Document | Employee | HR User | HR Manager | Payroll User | Payroll Manager | Accounts User | Accounts Manager | Group HR Viewer | Auditor |
|---|---|---|---|---|---|---|---|---|---|
| Employee, basic fields | R own | RW | RW | R | R | – | – | – | R |
| Employee, bank and pay fields (level 1) | R own | – | R | R | RW | – | – | – | R |
| Dependants, statuses | R own | RW | RW | R | R | – | – | – | R |
| Employment Contract | R own | RW | RWSC | R | R | – | – | – | R |
| Personnel Order | R own | – | RWS | RW | RWSC | – | – | – | R |
| Site, Workshop, Contract Row, Holiday Calendar | – | R | RW | R | RW | R | R | – | R |
| Payroll Company Settings | – | – | – | R | RW | R | R | – | R |
| Order Run, Job Group Wage | – | – | RW | R | RWSC | – | – | – | R |
| Personnel Import | – | – | RW | – | RW | – | – | – | – |
| Opening Balance | – | – | – | RW | RWSC | R | R | – | R |
| Leave, Hourly Leave, Mission Order, Change Request | RW own | RWS | RWSC | R | R (Change Request: RWS, for a Sheba, 15.8) | – | – | – | R |
| Disciplinary Record | R own | – | RWSC | – | – | – | – | – | R |
| Headcount Approval | – | R | RW | – | – | – | – | RWSC (approving company) | R |
| Parameter Set, Policy, Pay items | – | – | – | R | RWSC | – | – | – | R |
| Account Set | – | – | – | R | R | R | RW | – | R |
| Work Summary | – | RWS | RWSC | RWS | RWSC | – | – | – | R |
| Item Batch, Deduction Plan | R own plan | – | – | RW | RWSC | – | – | – | R |
| Payroll Month, Entry, Slip, Recalculation | R own slip | – | – | RW | RWSC | – | – | – | R |
| Calculation Record | R own | – | – | R | R | – | – | – | R |
| Posting, Payment, Remittance | – | – | – | R | R | RW | RWSC | – | R |
| Insurance List, Tax List | – | – | – | RW | RWSC | R | R | – | R |
| Settlement, Provision | R own settlement | – | – | RW | RWSC | R | R | – | R |
| Group report | – | – | R | R | R | – | – | agg | R |

* **To fix before the first employee is entered:** on the current site the Employee Self Service role may write Employee, and `iban`,
  `bank_ac_no` and `ctc` have no protection of their own. HR User can submit salary slips. Installing the app repairs this; until it
  is installed there, the site stays as it is.
* **Built in slice 0**, for the documents that exist so far. The trial added these points to the table:
  * Payroll User submits the Payroll Entry, because that is what makes the draft slips. Only Payroll Manager submits slips.
  * Payroll Manager has write on Employee as a whole: Frappe asks for it before it lets a role write the protected fields.
  * Employees see their own slip once it is submitted, not the draft.
  * The payroll roles may pick from Account, Cost Center, Project, Branch, Department, Designation and Employee Grade, and read
    Company. The form cannot be filled in without that. They do not see the ledger.
  * HRMS's own pay reports read slips without checking permissions, so they are closed to everyone but the Administrator.
  * Roles belong to the site, not to a company: HR User and HR Manager lose the slips also in a company that keeps the HRMS
    calculation.
* **Added in slice 2:**
  * Employees see their own contracts and orders once they are submitted.
  * HR User prints a contract without the pay section, because the pay comes from the order.
  * A company user permission that is limited to another document type does not open pay records.
  * A headcount approval can only be submitted by a user of the approving company.
* A site supervisor gets HR User with a user permission on the Payroll Site, and sees only that site's work summaries.
* Leave and missions are also submitted by the person's approver, as in HRMS.
* A company user permission is required for every payroll role, and a linked user permission for every self-service user. A user
  without them sees nothing.
* **Separation of duties**, enforced: whoever calculates a month does not approve it; whoever changes a Sheba does not confirm the
  payment; payroll does not post; accounting does not change pay.
* All reports and exports respect these rules; no report reads slips with permissions ignored. Orders, contracts, plans, Sheba and
  parameter changes are tracked.

### 13.2 Reports

| Report | Content |
|---|---|
| Payroll register (لیست حقوق) | Person × pay item for a month, per site, with totals and signatures; equals the voucher |
| Variance | 8.2 |
| Cost by site | Pay items and employer cost per site, project and account; equals the ledger |
| Unpaid wages | Person × month: net, paid, owed |
| Deductions | Plans with balance, deducted, carried, remitted; per payee |
| Statutory check (built) | Records, lists, postings and remittances side by side per month |
| Limits used | Per person and year: Eid and in-kind limits, year-to-date taxable pay and tax |
| Provisions | Liability, provided, used, difference, per person |
| Leave balance | Jalali year: earned, taken, hourly, carried, balance |
| Contracts and dates (built) | Ending contracts, probation and child eligibility; people without an order, a contract or an insurance or tax status; people who have left and are still active; contract rows without clearance |
| Benefits without a batch | 6.2 |
| **Group headcount and cost** (built in slice 5; training added in slice 7d) | Per company and period: people by education × contract kind × staff category × site; average number; base, overtime and other cost per person and month, for full time, labour supply, and part time and consultants; training minutes per person; compared with the headcount approval |

"Other cost" in the group report is everything except base wage and overtime. Labour-supply cost is the movement of the accounts named
in 4.1.

### 13.3 Prints

Persian, A4, Jalali dates, amounts in words where a signature follows: payslip (فیش حقوقی) with pay, deductions, employer cost,
information-only benefits, loan and savings balance, leave balance and carried deductions; payroll register; contract; personnel
order; settlement with receipt; mission order; the payee lists. No print format contains a company's name or text: the letterhead and
clauses are the company's. Built: contract and personnel order.

## 14. Decisions

**Law and interpretation.** They need a labour-law or tax specialist, or the authority. Each is a policy switch or a file format, so
building can start without them. A company cannot go live without them.

**The owner, 2026-12-25: these are company settings, not development decisions.** The system is built for the standard, not for one
company: each company's own advisor answers these questions when it fills in its Payroll Policy, and development does not wait for
them. Development keeps one duty: where the built code follows a single reading of an open question, it becomes a setting too
(15.9). The table stays as the list of what a company's advisor answers, and as the questions a setup guide asks.

| # | Question | Who | Needed for |
|---|---|---|---|
| D1 | Circular 200/1405/59 (27 Mehr 1405): its exact text, its effective date, the treatment of earlier months of 1405. Reports say the housing, family, child and household allowances are outside salary tax only within the amounts approved by the Cabinet or the Supreme Labour Council (S) | Tax | Go-live |
| D2 | Base of overtime, night, shift and holiday premiums; 7.33 or 22/3 hours; holiday premium | Labour law | Go-live |
| D3 | Esfand of 29 days; part-month share of monthly allowances; the details in 7.3; whether the yearly raise also applies to the seniority base and the other fixed-wage items (5.4); the age at which the child allowance ends; the probation lengths of Art. 11 | Labour law | Go-live |
| D4 | Severance base; days for resignation and death; whether a yearly payment is final or on account; how a part year of service is counted (days ÷ 365 or months ÷ 12); whether Arts. 44 and 45 limit what a termination deducts; whether a group of companies carries service when a person moves between them, and whether a company may pay severance above the law (15.4, P5 and P12) | Labour law, management | Settlement |
| D5 | Share of the employee's 7% deducted from taxable pay; monthly or year-to-date method; the exemption for a part month, and whether the other brackets follow it | Tax | Go-live |
| D6 | Insurable items one by one; rounding; part-time floor; two workshops in a month; small-workshop relief in 1405; retroactive pay; maternity days; insured days of hourly contracts; suspension (insured days, the SSO end date; built with no insured days and no leaving date, 15.7) and the overdue list kinds (15.4, P2 and P6) | SSO branch | Go-live, lists |
| D7 | The official file formats of the insurance list and the tax list. **The owner, 2026-12-25: not needed now**; the exports wait, and the lists stay viewable and printable | Management, from the SSO and tax office | Export |
| D8 | Eid base; leave pay base; leave above the carry-forward limit | Labour law | Settlement |
| D13 | Mission allowance in salary tax | Tax | Go-live, if used |
| D14 | Consultants without an invoice, and board members who are not employees: insured or not; salary tax as main or other employer, or another withholding | SSO, tax | Go-live, if used |
| D15 | Part-time contracts: which allowances are paid by share; minimum wage, raise and seniority step of part-time and hourly contracts (5.4) | Labour law | Go-live, if used |
| D16 | Apprentices, foreign workers, free zones | Labour law, tax | Only if used |
| D19 | Yearly leave in hard and harmful jobs (Art. 64); leave of part-time and hourly contracts; the earned share paid by a settlement before the year end; whether work before a shift, and work on a rest day beyond a shift, is overtime (12.1) | Labour law | Leave and attendance |
| D20 | Salary-tax groups (regional discount, exempt zones, other legal exemptions) and exemption kinds of persons, their rates and which kinds may be combined; the tax treatment of a cheap employer loan. Rahkaran's labels name, as leads to read only: less-developed regions (labelled 50%), science parks, Art. 12 of the production-support law, war veterans, children of martyrs, freed prisoners of war, armed forces, foreign experts (Art. 91), double-tax treaties, the Ministry of Intelligence employment law, combatants, disabled persons (Art. 25 of the disability support law), the family and youth-of-population law (Art. 18) (15.4, P1 and P8). As built (15.5) the effects are no tax, a percentage reduction or an amount exempt a month; still open: whether two reductions add up or apply one after the other, how a year to date is taxed when reliefs change within it, whether a relief applies to the other-employer rate, and how the list shows what a relief left free | Tax | Go-live |

**Product and organisation**

| # | Question | Proposal | Who |
|---|---|---|---|
| D12 | Roles and separation of duties | **Closed 2026-12-25:** roles are each company's choice; the system forces none. Table 13.1 is what the app installs as a starting point, and a company changes it in Role Permission Manager. The one rule a migrate re-applied (no write on Employee for the Employee Self Service user type) becomes a site setting (15.9) | Owner |
| D17 | First company and first month | **Closed 2026-12-25:** not a development question. Which company starts, and when, is each company's rollout; the advice stays: a company with one site first, going live in Farvardin, after two months in parallel (15.2, step 5) | Owner |
| D18 | Order of the HR processes of section 12 after payroll | **Closed 2026-12-25:** leave and attendance first (slice 6), then slice 7 in the order of 15.6 | Owner |

**Decided by the owner:** D10 (where the module lives): a second app, `iranian_erpnext_hr` (3.4).

**Closed by this design:** D9 (size of a payroll run and its vouchers): 8.2 and 9.1. D11 (Tafsili on payroll accounts): 4.5 and the
dry run of 9.1; no Tafsili phase has to come first.

## 15. Delivery

### 15.1 Slices

Slices 0 to 5 are the first release: legal pay, accounting, payment and filing for one company with any number of sites.

| Slice | Content | Size | Done when |
|---|---|---|---|
| **0 Foundation** — built 2026-12-08; the request for the file formats (D7) is still to be made by the owner | App, roles and permission repair; trial of 3.3 on saved documents; file formats requested | M | A slip, a 120-person entry and a cancelled entry behave as in 3.3 on the installed HRMS; the permission tests pass; explicit Jalali dates are never changed |
| **1 Engine** — built 2026-12-08: 159 calculated and 58 refused cases | Parameter set, policy, pay items, engine, explain | L | At least 80 golden cases to the rial, with every option of every switch, every bracket edge, caps, 29, 30 and 31 days, segments, two sites; a used version cannot change |
| **2 Personnel** — built 2026-12-08; results in 5.7 | Employee fields, dependants, sites, workshops, contract rows, contracts, orders, order run, headcount, holiday calendar, imports, prints | L | A yearly raise for 200 test people; national code and Sheba test values; headcount refused, warned and off |
| **3 Monthly run** — built 2026-12-13; results in 8.5 | Payroll Month, work summary, batches, plans, calculation record, extensions, locks, recalculation, opening balances, variance, payslip, register | XL | Two months in parallel with no unexplained rial; the locks of 8.3 tested one by one; Example 4 both ways |
| **4 Accounting** — built 2026-12-13; results in 9.5 | Account sets, posting, dry run, payment, advances, remittance, cost and unpaid-wage reports | L | Payroll equals the ledger per site, item and payee; three partial payments; a posting with a wrong account changes nothing |
| **5 Statutory and settlement** | Insurance and tax lists, exporters (after D7), supplementary lists, settlement for its three purposes, provisions (moved from slice 4), statutory check, group report without training | L | One real month accepted by both authorities; specialist-signed settlement cases; a yearly settlement in bulk; the provision balance equals the recomputed liability |
| **6 Leave and attendance** — built 2026-12-13; results in 12.1 | Allocation, hourly leave, year end of leave, missions, overtime approval, attendance, device import | L | The proposed summary equals the hand-made one for a pilot month |
| **5b Filing and accounting completion** (15.4) — I1–I3 and P1–P4 built 2026-12-15; results in 15.5 | Lock reason on payroll postings (I1), salary-tax reliefs (P1), overdue insurance lists and commission (P2), insurance job code (P3), cost spread (P4); then I2, I3, P13 | M | A relief, an overdue list, a job code from the designation and a split cost each tested; a posting into a locked month refused without a reason and accepted with one |
| **7 HR processes** — order in 15.6; 7a and 7b built 2026-12-15, results in 15.7 and 15.8; settings for single readings (15.9) built 2026-12-25; 7c built 2026-12-26 (15.10); 7d built 2026-12-26 (15.11); 7e built 2026-12-28 (15.12) | Recruitment, onboarding, exit, training, appraisal, discipline, change requests, self-service, rest of the group report | L | One person goes from requisition to exit |

Dependencies: 1 and 2 can run side by side after 0; 3 needs both; 4 and 5 need 3; 6 and 7 need 2 and 3. If the first release starts
after Farvardin, leave balances are kept by the opening balance and the monthly summary until slice 6.

### 15.2 Moving from another payroll system

**Payroll Opening Balance** (one per person, submittable): service start for severance; severance, Eid and leave already provided and
paid; leave balance; year-to-date taxable pay, tax and used limits; insured days of the year; unpaid wages by month. Loans and savings
come as deduction plans with an opening balance. Every total is compared with the ledger before the first month opens.

1. **Collect**, per company: one month's payroll register and payslips without names, the insurance and tax files of the same month,
   sample contracts and orders, loan, benefit and leave rules, approval rules, bank file specification.
2. **Configure:** sites, workshops, account sets, pay items, policy.
3. **Import** people, dependants, contracts, current orders, plans and opening balances from Excel templates.
4. **Recompute a past month** and explain every difference from the old system.
5. **Parallel run** for two months, then go live.

### 15.3 Tests

* Golden cases are files with a snapshot, the expected amounts and the hand-written working of each amount. They run without a site.
  They show that the engine follows this document; they do not show that a legal reading is right. Cases signed by a specialist come
  with D1–D8.
* Adapter tests compare a saved slip with the engine, and run again after every HRMS update before it is deployed.
* All fixtures are synthetic companies. Real companies' months are used only for the acceptance of 15.2 and stay out of the
  repository.

### 15.4 What the Rahkaran comparison adds (approved by the owner 2026-12-15)

At the owner's request, this design was compared with the Hamkaran research session, which studied a live Rahkaran site read-only
(`docs/hamkaran_gap_analysis.md` on its branch, items HK-H1–H11 and its C/D points). The owner's rule: we learn from Rahkaran and are not
limited to its modules. What Rahkaran showed is option labels, fields and messages, never formulas, layouts or values, so nothing
below is legal evidence; legal points go to section 14. **The owner approved this section as written on 2026-12-15.** When each item
is built is decided in item 1 below; what slice 5b built is in 15.5.

**What this design keeps, where Rahkaran is weaker or different on purpose**

* **The fixed engine (HK-H11).** Rahkaran builds pay, Eid, leave, severance and even bank files with a formula language that users
  write. This design keeps a fixed engine whose legal values are dated parameter sets, whose every rial has an explanation, and which
  217 golden cases test; formulas written by users would lose all three. Companies define their own pay items within the engine's
  kinds ("amount given" per day or month on an order, or once in a batch). **Joint recommendation of both sessions; confirmed by the owner 2026-12-15.**
  If more is wanted, two optional rule kinds would be added rather than a language: a percentage of a named base, and an amount per
  covered person, each with a minimum and a maximum.
* Month-level approval stays (all slips or none, locks); Rahkaran's per-person status becomes only a mark (below).
* The variance review (8.2), with rules a person can explain, stays instead of Rahkaran's AI anomaly check.
* Segments within a month, two-way recalculation, explanations, month locks, payment in parts with returns, provisions of all three
  kinds, leave and attendance: Rahkaran as licensed has none of these or less.

**Additions to this design**

| # | Addition | Where | Priority |
|---|---|---|---|
| P1 | **Tax group and exemption kinds** on the employee's dated tax status: group (normal, regional discount, exempt zone, other legal exemption) and a list of exemption kinds. Rates and combination rules are values of the salary-tax parameter set, marked S until read. The kinds Rahkaran lists are recorded under D20 as leads only | 4.2, 5.1 | P1 |
| P2 | **Insurance list kinds:** main, overdue to this year, overdue to earlier years, with one file per overdue month as an option; recalculated earlier months fill the overdue kinds. A **commission rate** (پورسانتاژ) on the contract row. Layouts wait for D7 | 10, 4.4 | P1 |
| P3 | **Insurance job code** (کد شغل بیمه) on the designation, from the SSO's job list; every row of the insurance list needs one | 4, 10 | P1 |
| P4 | **Cost spread:** an optional dated split per employee over cost centres or projects with shares; the site stays the default | 4.4, 9.1 | P2 |
| P5 | **Service in group companies:** per group company, the dates and whether severance was settled at the move. Earlier outside employers are an HR and SSO record only and change no pay (the seniority step and severance count this employer's service). Severance already paid by this employer is carried | 5, 11 | P2 |
| P6 | **Suspension and return** as order kinds: no pay and no insured days while suspended, the SSO end date on suspension (D6). The End order also sets the SSO end date | 5.3 | P2 |
| P7 | **Two-step order approval** (HR, then payroll) as a Frappe Workflow on Personnel Order, which a company configures; the order's effects stay at the final submit | 5.3, 13 | P3 |
| P8 | **Loans:** a cap per loan type, a status chain, the placement of the rounding remainder (first or last instalment); interest only as an optional policy item (its tax treatment is D20) | 6.3 | P3 |
| P9 | **Bank files from a declarative layout** (fields, order, widths, padding, separator, encoding, date style, header and footer) that a company adds without code, instead of coded exporters | 9.3 | P3 |
| P10 | A **"checked" or "held" mark** per slip in the variance review; it changes no state | 8.2 | P3 |
| P11 | A **pay review pivot** over the calculation lines (person, site, cost centre, project, item, month, belongs-to month) | 13 | P3 |
| P12 | **Eid run options:** increase, decrease or replace a person's Eid days, with a reason. A severance rate above 1 only if D4 allows paying above the law | 11 | P3 |
| P13 | **Foreign nationals' code** (کد فراگیر) read from rahparvaz party identity (the research plan's HK-X2 defines it once, on Employee too) for the lists | 5.1, 10 | P2 |

**Interfaces with the accounting plan (rahparvaz)**

| # | Agreement | Who builds |
|---|---|---|
| I1 | **Locked range** (HK-A25, live since 2026-12-13). Payroll gets no exemption. The Payroll Month shows `rahparvaz.register.lock.why_locked` for its end date and warns when the inputs are approved. Every payroll document that posts (posting, payment, remittance, provision, settlement, and their cancels) gets a reason field used only when the date is locked; if `rahparvaz.register.status.may_change()` and a reason is given, `frappe.flags.register_reason` is set around submit or cancel. The date is never moved. Routine: payroll months are Posted before accounting makes them Permanent | Payroll |
| I2 | **Year end** (HK-A13, live). rahparvaz adds a hook `rahparvaz_year_end_checks` (each entry called as `check(doc)` with the Year End Closing, returning messages shown under the app's title); payroll adds `year_end_problems(doc)`, which uses the fiscal year's dates and blocks every step, so also the temporary closing, while months of the year are not Posted, the yearly provisions are not posted, or settlements of the year are in draft. A provision forgotten after the temporary closing is handled by undoing the step, not by the changer. Unpaid wages are not a problem, and wages payable is not a year-end clearing account | Both |
| I3 | **Nature control** (HK-A3, live). `rahparvaz.accounting.nature.contrary_rows(doc)` exists and reads a submitted voucher's rows. rahparvaz adds a per-voucher list, `voucher.flags.rahparvaz_nature_warnings = []`, that collects Warn findings instead of showing them; Block still refuses. Payroll's dry run sets the list and shows its findings as problems. Which accounts have which nature is the company's choice | Both |
| I4 | **Chart roles** (HK-A11, awaiting approval): wages expense, employer insurance expense, wages payable, net rounding, SSO payable, salary-tax payable, employee advances, employee loans, savings fund payable, and expense and liability for each of Eid, severance and leave pay. Payroll Company Settings offers a default account set built from them | Both |
| I5 | **Personnel Tafsili:** one mechanism in `rahparvaz.tafsili` (the research plan's HK-D1, roadmap B7), called by the hire step of 5.6; until B7 is decided the step stays a manual offer | Both |
| I6 | **SSO payable per workshop:** if a company gives its SSO payable account an insurance-workshop layer, the posting builder fills it, as for the person layer | Payroll |
| I7 | **Statutory exporters:** one convention for both apps (a registry of formats by name and version, the format chosen on the document filed, golden files, the snapshot apart from the writer); each app keeps its own exporters. Payroll writes the convention and the declarative bank layout first; the e-books file follows it | Both |
| I8 | **Contracting** (HK-N5, no owner yet): the contract row links to a future contract document and copies nothing | Later |

**For the owner**

1. Approved 2026-12-15: the additions P1–P13 and the interfaces I1–I8. **When** was left to this design by the owner the same day
   ("decide which option is better and go with that"), and is decided here:
   * **Slice 5b, now, before slice 7:** I1, P1, P2, P3 and P4. A real insurance or tax list cannot be filed without P1–P3, a
     correction in a locked month cannot be posted without I1, and P1 and P4 change the data model, which is cheapest before any
     real company's data is in. I2 and I3 followed the same day, once rahparvaz had the hook and the warning list (the research
     session built those first); P13 when its foreign nationals' code exists.
   * **With slice 7:** P5, P6, P7, P8, P10, P11 and P12. They belong to the HR processes (exit, transfer between group companies,
     discipline, orders) or wait for D4 and D6, and none blocks a first real month.
   * **P9** when the first real bank format is in hand (item 3).
   Slice 7 itself needs no 15.4 item to start.
2. Confirmed 2026-12-15: the fixed engine (HK-H11).
3. Approved 2026-12-15 as the way forward; obtaining the files is the owner's step. Official file specifications: one request covering the SSO DSKKAR and DSKWOR files, the salary-tax list, the e-commercial-books
   file, Moadian and the banks' payroll formats (the research plan's question 7). Meanwhile, if the owner agrees, the owner exports
   one past month's insurance and tax files from Rahkaran on their own system; only the structure is read (field names, types,
   widths, encoding), the files stay out of every repository and test site, no value is copied, and they are deleted afterwards. The
   official specification stays the authority.
4. Approved 2026-12-15: the new legal question D20 and the additions to D4 and D6 (section 14), for the specialists.

### 15.5 Slice 5b as built (2026-12-15)

Built in `iranian_erpnext_hr`, tried on the test site; not committed until the owner asks.

* **I1, locked periods.** `posting/vouchers.py` asks rahparvaz (`why_locked`, `may_change`) before it makes, checks or cancels the
  vouchers of a Payroll Posting, Payment or Remittance; provisions and settlements post through Payroll Posting, so they are
  covered. Each of the three has a field **Reason for a Locked Period**, shown only when its date is locked (or a reason is already
  there), with rahparvaz's own text as an orange headline. Somebody who may not change locked periods is refused with the name of
  the role that may; the changer is refused without a reason and, with one, the vouchers are made on their own date, made Permanent
  at once by rahparvaz, and the reason is written to the register's trail. The dry run reports the lock as the only problem, since
  every voucher would fail on it. The Payroll Month shows the lock of its end date until it is Posted, and approving its inputs
  warns. Without rahparvaz's lock (register off, or no lock) nothing changes.
* **P1, salary-tax reliefs.** The company defines its **relief kinds** (title, Tax Group or Exemption, an optional list code for
  D7, the legal basis its advisor confirmed); the system ships none, and Rahkaran's labels stay leads under D20. Each salary-tax
  parameter set says what each kind does in its period: **No Tax**, **Tax Reduced by a Percentage**, or **Exempt up to an Amount a
  Month** (a part month gets the same part), and whether it may apply together with others. The employee has dated relief rows,
  whole Jalali months, one kind not overlapping itself. The engine takes the exempt amount off the taxable pay, then computes the
  tax by the status (a reduction applies to the other-employer rate too), then applies no tax or the reduction; differences of an
  earlier month use the reliefs of that month. The calculation refuses, with the names: a kind the parameters do not know; two
  reliefs together unless both allow it; two reductions together; and, year to date, reliefs that change within the tax year (all
  three are D20). The tax line's explanation names the reliefs and the amount they left free; the tax list still shows the taxable
  pay before the exempt amount, since its columns wait for D7.
* **P2, insurance lists.** A supplementary list shows whether it is **overdue to this year** or **to earlier years** (the month's
  Jalali year against today's). A contract row has a **commission rate** (پورسانتاژ), copied to its lists. How the SSO applies the
  rate and codes an overdue list, and one file per overdue month, wait for the official format (D7).
* **P3, insurance job code.** The designation has a job code; a person without their own is listed with their designation's, and a
  list row without any code is a problem that stops the list.
* **P4, cost spread.** The employee has an optional dated **cost split** (cost centre, project, share), whole Jalali months, the
  shares of each month adding up to 100, cost centres of the employee's company only. Cost rows of the month's posting and the
  expense of a provision are shared by it (whole rials, the last share takes the rest); an empty project keeps the site's; balance
  rows carry none. Without a split the site's cost centre applies, as before. The cost-by-site report still groups by site.
* **I2, year end.** `payroll/year_end.py` is registered under rahparvaz's `rahparvaz_year_end_checks` (rahparvaz 7627fcd). For a
  company with Iranian payroll it reports, under the app's title, every payroll month of the fiscal year that is not a trial and
  not yet Posted, every settlement and provision of the year that is a draft or not posted, and each provision kind the company
  provides for (monthly or yearly) that has no submitted provision in the year's last Jalali month. Unpaid wages are not reported.
* **I3, nature warnings in the dry run.** The posting's check gives each trial voucher the list `rahparvaz_nature_warnings`, and
  lists what it collects as "Voucher n, warning: …" with the problems; warnings do not make the check fail or stop the submit,
  while a Block is still a problem. The real submit shows rahparvaz's warnings as usual.
* **Tests and check.** New tests: the locked month (refused without the role, without a reason, posted and cancelled with one),
  each relief effect and combination in the engine, a relief through the employee and the parameter set, the overdue kinds, the
  job code of the designation, the commission rate, the cost split, the year-end check through rahparvaz's hook (stopped by an
  unposted month, clear once posted, stopped again by a missing yearly provision) and a nature warning collected by the dry run. Full suite: 215 site tests and 34 without a site pass. In the browser on the test site (port 8003): the
  HR Manager's employee form shows Tax Reliefs and Cost Split in Persian and refuses a relief that starts mid-month and shares that
  add up to 90; with a temporary lock to 1405/09/30, the accounts manager saw the headline and the reason field on that month's
  posting, and a cancel without a reason was refused and changed nothing. The lock and the demo rows were removed afterwards.

**Next:** P13 after the research session's foreign nationals' code (HK-X2); slice 7 with P5–P8 and P10–P12; P9 with the first real
bank format.

### 15.6 Slice 7: the order of work (decided 2026-12-15)

The owner said "proceed with slice 7 as you wish" (D18 left the order of section 12's processes to the owner; leave and attendance
came first in slice 6). Slice 7 is built in five parts, each tested and offered for commit on its own. What can change pay, a
statutory list or a dismissal comes first; what only records or reports comes last.

| Part | Content | Why here |
|---|---|---|
| **7a Suspension, discipline, exit** | Suspension and Return orders (P6); Disciplinary Record; the End order's reason, and a dismissal under Art. 27 checked against the written warnings the company's disciplinary rules require | Changes pay, insured days and a dismissal's lawfulness |
| **7b Self-service and change requests** | Employee Change Request (address, dependants, Sheba) approved by HR; desk pages with Jalali dates for the payslip, leave, hourly leave, missions and loan balance | The data payroll depends on comes from the person, with a check by HR |
| **7c Loans** | Loan cap per deduction type, a status chain, where the rounding remainder goes (P8) | Changes deductions |
| **7d Hiring, onboarding, training, appraisal** | Job Requisition checked against the headcount approval; onboarding and exit tasks; employment guarantees on the contract; training hours in the group report; appraisal results into an order run or item batch; service in group companies (P5) | HRMS has most of it; the additions connect it to the orders and reports |
| **7e Review tools** | Order approval as a Workflow (P7), the checked mark (P10), the pay review pivot (P11), Eid run options (P12) | Records and reports; change no rule |

### 15.7 Slice 7a as built (2026-12-15)

Built in `iranian_erpnext_hr`, tried on the test site; not committed until the owner asks.

* **Suspension and Return to Work (P6).** Two new kinds of Personnel Order. A Suspension needs a reason and carries no terms: from
  its date the person has no part in the month, so no pay and no insured days, and stays employed (no leaving date, the contract
  goes on, the headcount still counts them). After a Suspension the next order must be a Return to Work or an End; a Return
  without a suspension is refused. A new Return order starts from the terms before the suspension and is compared with them. The
  nightly sync sets HRMS's status Suspended on the suspension's date and Active again on the return. A group order run (a yearly
  raise, for example) leaves out whoever is suspended on its date, so a Return made after one names the runs it missed; a wage
  below the new minimum is refused as before. **Open, D6:** whether the SSO wants a leaving date in the list for a suspension, and
  whether any insured day is due during one. Until the SSO branch answers, the list shows only the days worked, and an End order
  still sets the leaving date.
* **Disciplinary Record.** Employee, action (verbal warning, written warning, written warning filed, other action), dates of the
  incident, of issue and of notice to the employee, description, the rule of the company's disciplinary regulations, the
  employee's response and a signed copy. Submittable. A written warning is not submitted without the day it was given to the
  employee. It never changes pay; a deduction that the company's regulations allow goes through an item batch. Permissions as
  13.1: the HR Manager makes, submits and cancels; the HR User and the auditor read; the employee reads only their own submitted
  records.
* **End order's reason and Article 27.** The End order gains **Why Work Ended** (the settlement's list) and, for a dismissal under
  Article 27, the **opinion of the labour council or the decision of the board**. A termination settlement without a reason takes
  it from the End order. Article 27 conditions a dismissal for broken disciplinary regulations on earlier written warnings and the
  positive opinion of the Islamic Labour Council (or the guild association, else the dispute board). How many warnings is the
  company's approved regulations' answer, and whether warnings are needed for neglect of duties too is read differently, so the
  system does not choose: Payroll Company Settings has **Check of a Dismissal under Article 27** (Off, Warn, Refuse; Warn by
  default) and **Written Warnings before a Dismissal**. The check counts submitted written warnings given up to the last day.
* **Persian.** "Return to Work" rather than "Return", so the Persian «بازگشت به کار» does not replace ERPNext's «برگشت» of sales
  returns.
* **Tests and check.** New tests: suspension and return (reason, sequence, status, the terms a Return starts from), no pay and no
  insured days while suspended inside a month, a disciplinary record's dates and notice, the dismissal check refused for missing
  warnings and a missing opinion and passed with both, Warn not refusing, the settlement's reason from the End order, and who
  sees which records. Full suite: 220 site tests and 34 without a site pass. In the browser on the test site (port 8003), as the
  HR Manager: the order's kinds list «تعلیق» and «بازگشت به کار»; for a suspension the place and pay sections hide and the reason
  is required; the Disciplinary Record form and its sidebar link show in Persian; a written warning without the notice day was
  refused with the Persian message and stayed a draft (deleted afterwards). The two settings sit beside the headcount control in
  Payroll Company Settings, which only the Payroll Manager edits; the existing company got Warn and 0.

### 15.8 Slice 7b as built (2026-12-15)

Built in `iranian_erpnext_hr`, tried on the test site; not committed until the owner asks.

* **Employee Change Request.** The employee writes it; submitting it is the decision. It may change the current and permanent
  address, the postal code (checked by rahparvaz's rules), the mobile number (11 digits beginning with 09) and the Sheba (checked
  digits), and add a family member or set the last day of one already in the file (found by national code, else by relation and
  name; exactly one must match). Whether a new member counts for the marriage or child allowance is set by HR on the request
  (a field the employee cannot write), and the Employee's own checks run when the change is applied (a child's last day at 18,
  national code, the locks of 8.3). A value equal to the present one, or a request that changes nothing, is refused.
  * **Approved** by submitting: the employee file changes and the request keeps the values it replaced. **Rejected** with a
    reason through the Reject button: submitted, nothing changes. Nobody decides their own request.
  * **A new Sheba** is approved only by a role that may write the Employee's bank fields (13.1: the Payroll Manager), so the
    Payroll Manager also gets submit on the request. This keeps the protection of the bank fields; HR approves everything else.
  * An approved request is not cancelled: a new request changes the file again, and the Employee's version history keeps both.
* **Own requests.** An employee reads and writes their own change requests, hourly leave and missions, in any state, and sees
  nobody else's; HR and payroll staff see all of them as before. The employee cannot submit any of them.
* **Self-service page** «حقوق و مرخصی من» at `/desk/self-service` (roles Employee and Employee Self Service): the last twelve
  payslips with Jalali months and a print link to the Persian payslip, the yearly leave left, leave applications, hourly leave,
  missions, deduction plans with their balance, and change requests, each with a button for a new one. It reads with the
  employee's own permissions. It sits in a module of its own, **Self Service**, with a Workspace and a Sidebar "My Pay and
  Leave" (the page, then the employee's change requests, hourly leave and missions), so an employee sees that sidebar and not the
  HR staff's. **How an employee gets there** (the owner's choice of 2026-12-15, passed on by the theme session): the one
  «منابع انسانی» tile on the apps screen is shown to employees too. Its route is `/iranian-hr`, a page of the app that sends HR
  staff to `/desk/iranian-hr`, employees to `/desk/self-service`, anyone else to `/desk`, and a visitor who is not signed in to
  the login page and back; the desk opens a route that is not a desk route as it is, so one tile leads two ways. The app's dock
  rail gains "My Pay and Leave" after "Iranian HR". Employees also see the Iranian HR rail, holding only their own records;
  the owner accepted that. A Desktop Icon ships in `desktop_icon/` for a site whose desk uses the icon grid; in Apps mode, as
  on the test site, Frappe imports none.
* **Tests and check.** New tests: a request with an address, a postal code, a Persian-digit mobile number, a new child and a
  spouse's last day, approved by the HR User; each refusal; a Sheba refused for the HR User and approved by the Payroll Manager;
  a rejection; nobody deciding their own request; each employee seeing only their own requests; the page's data. In the browser
  on the test site (port 8003), a demo employee login (made on the test site for HR-EMP-00180) saw the page in Persian with last
  month's payslip and the yearly leave left, made a request from it, could not submit it, and the HR User approved it; the
  employee file got the new address and postal code. The demo login is in the session's scratchpad, not in any repository.
  The tile was checked over HTTP inside the container (no port was forwarded to Windows after the restart of 2026-12-25): the
  demo employee is sent to `/desk/self-service`, the HR User to `/desk/iranian-hr`, an accounts user to `/desk` and has no HR
  tile, and a visitor who is not signed in to the login page and back. The redirect is temporary (302), so a browser does not
  remember one user's landing for the next. **Not yet seen in a browser:** the tile on the apps screen, the rail with both
  entries, and the page with the Self Service sidebar; that waits until the container's ports are forwarded again.
  The full suite passes: 226 site tests and 34 engine tests.

### 15.9 Single readings become settings (decided 2026-12-25)

The owner chose that no company is held to one reading of an open question. Where the built code follows one reading, it becomes a
setting of the Payroll Policy (or of the site, for a permission), with today's behaviour as one option and no default. Refusals stay
refusals: a case the system refuses forces no reading. Built 2026-12-25 as its own part before 7c (as built below the table).

| # | Where | Built today | The other reading(s) | With |
|---|---|---|---|---|
| R1 | Esfand of 29 days paid as 30, in a part month (7.3) | Each paid day counts 30/29 for the fixed wage and shifts | Only a whole month is paid as 30; a part month pays its days as they are | D3 |
| R2 | ~~Part month "by 30 days" (7.3)~~ | Dropped on a closer look: paying 31/30 of a monthly allowance in a whole month is not a reading of "by 30 days"; the switch itself defines it | – | – |
| R3 | A monthly item inside a daily base (7.3) | ÷ 30 when the policy counts 30 days, otherwise ÷ the days of the month | Always ÷ 30 | D2, D3 |
| R4 | Missing hours (کسر کار) (7.3) | An unpaid fraction of a day of the fixed wage; monthly allowances stay | Allowances reduced in the same share | D3 |
| R5 | Tax brackets "by days" in a month of hire or exit (7.3) | All limits scaled by employed days | Only the exemption scaled; or scaled by paid days | D5 |
| R6 | An amount given once (7.3) | Follows the insurance status of the person's last day in the month | Status on the day it is paid | D6 |
| R7 | Insurable pay without an insured day (7.3) | Not insured, with a note on the slip | Refused until insured days are entered | D6 |
| R8 | Overpaid month (8.5) | One deduction plan of the overpaid net pay; insurance and tax corrected in that month's own lists | The gross amount deducted, insurance and tax corrected through the current slip | D6 |
| R9 | Termination settlement (11.4) | Deducts the whole open balance of loans and advances; Arts. 44 and 45 not applied | Deduction held to the Art. 44/45 limits, the rest stays receivable | D4 |
| R10 | Suspension (15.7) | No insured days and no leaving date with the SSO | The leaving date reported at the start of the suspension | D6 |
| R11 | Salary-tax reduction (15.5) | A reduction applies to the other-employer rate too | Main-employer brackets only | D20 |
| R12 | Self-service write on Employee (12, 13.1) | Every migrate takes the Employee Self Service user type's write on Employee away | A site setting: locked at install, a site may switch it back on, and migrate keeps the setting. A permission is per site, so it is a site setting, not a company one | D12 |

A settlement with an insurable item is refused today (11.4); that refusal stays until insurance on settlements is built.

**As built (2026-12-25).** On a closer look two readings of the list were not open: R2 (above), and the insured days of an Esfand
paid as 30, which follow the calendar (29), so R1 keeps only the part month. The others are questions of the Payroll Policy, each
without a default, required at submit like the rest; where a question only matters in some cases it has "Not Used", and the
calculation stops if such a case comes:

| # | Question on the policy | Answers (the first is what the system did before) |
|---|---|---|
| R1 | An Esfand of 29 Days Paid as 30, in a Part Month | Each Paid Day Counts 30/29 · Only a Whole Month Is Paid as 30 · Not Used |
| R3 | A Monthly Item in a Daily Base Is Divided By | As Monthly Allowances in a Part Month · 30 · The Days of the Month |
| R4 | Missing Hours Reduce | The Wage Only · The Wage and Monthly Items (in the share the missing hours take of the paid days) · Not Used |
| R5 | Scaled in a Month of Hire or Exit; Scaled By (both used only when the brackets go by days) | All Brackets · Only the Exemption (the brackets above it keep their monthly width; refused with a year to date, whose stored months cannot say it) · Not Used; Employed Days · Paid Days · Not Used |
| R6 | An Amount Given Once, When the Insurance Status Changes in the Month | Follows the Status on the Last Day · Is Refused |
| R7 | Insurable Pay without an Insured Day | Not Insured, with a Note · Refused |
| R8 | An Overpaid Earlier Month | Net Pay Recovered by a Deduction Plan · Refused, Settled by Hand (the recalculation lists the person as a problem) |
| R9 | Loans and Advances at a Termination | The Whole Balance Is Deducted · Not Deducted by the Settlement (the last slip still takes what its limits allow) |
| R10 | A Suspension in the Insurance List | No Leaving Date · The Last Day before It as the Leaving Date |
| R11 | A Tax Reduction and the Other-Employer Rate | Applies to It Too · Main-Employer Brackets Only · Not Used |
| R12 | Iranian HR Settings (one per site): Self-Service Users Edit Their Own Employee Record | Off by default, as before. On gives the user type its write on Employee back, at both permission levels as HRMS had it, and a migration keeps it |

R6, R7 and R8 offer a refusal as the other answer: the other readings (a status on the day paid, insurance in another month, a
gross recovery corrected through the current slip) need facts or lists the system does not have yet, and a refusal holds no
company to the present reading. The engine's snapshot records every answer, and an older snapshot reads back with the answers
the system used then; a patch gives the policies that existed before these answers (the first of each row), since their months
were calculated that way. A month earlier than a policy change keeps the answers of its own policy when it is recalculated.
Tests: worked cases for each answer the engine uses (paid and refused), a relief on the other-employer rate, a termination that
leaves the loan, a suspension's leaving date, an overpaid month refused, and the site setting.

### 15.10 Slice 7c, loans, as built (2026-12-26)

Built in `iranian_erpnext_hr`, live since 2026-12-26. Everything is a rule of the company's own
Payroll Deduction Type (kind Loan) and off by default, so a type and a plan that existed before work as they did.

* **Number of instalments and the remainder (P8).** A loan is entered with its total and a number of instalments; the amount of a
  month is worked out from what is still owed when the plan begins. The type may round instalments down to a number of rials. What
  rounding leaves over is added to the first or the last instalment: the type says which (the last by default), a single loan may
  choose otherwise. Before, 100,000,000 over twelve months could only be entered as 8,333,333, and a thirteenth instalment of 4
  rials followed. "First" is the first instalment that is due, not the first month: a pause moves it. What does not fit into the
  pay is carried as before, and the remainder is taken once. A plan entered with an amount and no number is not changed.
* **Limit per type (P8).** The highest amount a person may owe with all approved loans of the type together, the loans not paid yet
  included, less what is repaid. A loan above it is refused unless a reason is entered, which stays on the loan for whoever
  approves it. A type with a limit needs a total on each loan. The limit is checked when a loan is saved and when it is
  submitted; lowering it later changes no loan that exists.
* **Status.** Requested → (Rejected) → Waiting for Payment → Being Deducted → Repaid; Ended when the last month passed with
  something still owed or without a total; Cancelled. It is shown and filtered in the list and on the self-service page. The system sets it: approving
  a month or a settlement, or taking one back, and each night for plans that ended. Whoever may submit a plan may reject it, with a reason; it stays a
  draft, cannot be submitted as it is, and saving it again asks once more.
* **Deducted only after the loan is paid.** A choice of the type. An approved loan then waits for the day it was paid (Loan Paid On,
  not in the future) and is deducted from that month at the earliest; a day in a month that is already approved is refused. A loan
  that was never paid is not recovered by a termination settlement. A plan keeps what its type said when it was approved, so
  switching the choice on stops no loan that is being deducted. Plans made by a recalculation never wait and have no limit.
* **Repaired on the way.** The self-service page always showed an empty loan balance (it read a field that is not stored). An
  Until Month entered after submitting was not stretched to the whole month, so that month was not deducted at all.
* The Personnel Import's plan sheet has the new columns (number of instalments, remainder, day of payment, reason).

**Not built, on purpose.** Interest (P8 leaves it as an optional policy item; its tax treatment is D20). The voucher that pays a
loan to the employee: Payroll Payment pays wages, advances and settlements, so a loan's payment is still entered as a journal entry
on the Employee Loans account, and its day on the loan; a payment kind Loan that does both is a possible next step. A request for a
loan by the employee on the self-service page.

### 15.11 Slice 7d, hiring, onboarding, training and appraisal, as built (2026-12-26)

Built in `iranian_erpnext_hr`; live on the main site since 2026-12-28. HRMS keeps its documents; this connects
them to the headcount, the contract, the orders, the settlement and the group report. Every control is off by default.

* **Job Requisition and headcount (R21).** The requisition has a work site, kind of contract and staff category. When it becomes
  *Open & Approved*, its open places are compared with the latest Headcount Approval, as strictly as the company's headcount control
  says (Off, Warn, Refuse). Counted are the people who still have a place on the expected day and the open places of all other
  approved requisitions, so two requisitions cannot both take the last place. A contract that only runs out before that day still
  counts, since it may be renewed; one that was ended does not. Asking (Pending) is always possible.
* **From requisition to contract.** A new contract finds its requisition through the Job Offer of the employee (offer, applicant,
  opening), or HR chooses it. The contract that takes the last place sets the requisition to *Filled*; cancelling it opens it again.
  A renewal fills nothing. The check of the contract itself (5.5) is unchanged.
* **Onboarding and exit.** *Add the Usual Tasks* on the HRMS templates writes a list that the company changes: among them the
  registration with the SSO with 15 days, whose text says that the source is of 2016 and must be checked. Buttons lead from the onboarding to
  the contract and from a submitted End order to the Employee Separation. A company setting checks the exit tasks before a
  termination is settled (Off, Warn, Refuse); a list from an earlier employment does not count. HRMS lets only a system manager
  submit an Employee Separation; the HR Manager gets that right, unless the site has set its own permissions for it.
* **Employment Guarantee**, a document of its own, linked to the contract: cheque, promissory note or other, number, amount, who gave it, received on,
  then given back or collected. **Differs from section 12** in two points. It is not a table of the contract, because a guarantee outlives renewals.
  And a cheque does not use the Cheque document, which would book it as money receivable; `cheque_design.md` leaves guarantees to the
  memorandum accounts too. If the company names a pair of memorandum accounts, accounting makes a draft voucher from the guarantee,
  and the opposite one when it is given back or collected. Settling a termination lists what is still held.
* **Training.** Hours of a person come from the Training Result, else from the new *Hours of Training* of the event for everybody
  present; start and end times are not used, since they include nights. Events without hours are named above the report and not counted. The
  group report shows training minutes per person in the period (R22).
* **Appraisal.** An **Appraisal Scale** of the company says what a final score brings: a percentage and an amount. A yearly raise run
  adds the percentage to each person's wage raise (not to the seniority base or other items, and not to a wage from the job group table, which the row then notes); an item
  batch lists the amounts. Both show the appraisal and its score per row and stay drafts that a person changes and submits. Only
  submitted appraisals count.
* **Service in group companies (P5).** Dated rows in the personnel file: company, days without pay, whether severance was settled at
  the move, document. The new policy question *Service in Other Companies of the Group* (Not Counted, or Counted unless Severance
  Was Settled) decides whether the severance of a termination, and the severance provision, counts them; Eid, leave and seniority do
  not. Policies from before get *Not Counted*, which is what they did. Which answer is right is D4, for each company's advisor. The Personnel
  Import has a sheet for the rows.
* **Repaired on the way.** Somebody who left and was hired again had the severance of a second termination counted from the first
  contract, so the first employment and the time away were counted too (in a trial 792 days, where 62 were worked since the return).
  It now counts from the last hiring; the time before belongs to its own settlement. The Eid months of a year likewise leave out the
  time away, the yearly settlements for everybody include somebody who came back, and the reason of the end is that of the
  employment being settled. All of these now read the Hire and End orders instead of the one leaving date of the employee, which
  after a new hiring is still that of the time before.

**Not built, on purpose.** Persian texts for appraisal templates (each company's own). A request for training, and a cost of
training. Taking the service rows by itself from another company's employee record in the same site: the person is entered by hand,
since only the document of the move says whether severance was settled.

### 15.12 Slice 7e, review tools, as built (2026-12-28)

Built in `iranian_erpnext_hr`, tried on the test site; not committed until the owner asks. Nothing changes for a company until it
uses one of these; no calculation rule changed.

* **Two-step approval of orders (P7).** Payroll Company Settings has *Approval of Personnel Orders*: One Step (as before, the
  default) or *HR, then Payroll*. The first company that chooses two steps gets a ready-made Frappe Workflow for the whole site:
  Draft, Checked by HR, Approved. An administrator may change its roles or add steps, and a workflow the site already has is left
  alone. Frappe allows one workflow for a document type, so companies with one step pass through it too: their *Submit* button
  becomes *Approve* in the menu Actions, for every role that may submit orders when the workflow is made; a role that gets the
  right later is added to the workflow by hand.
  * Frappe lets whoever may submit a document skip its workflow with a plain submit. The rule is therefore also kept on the server:
    an order needs a check, the approver is another person than the checker, and the step must be the approver's in the workflow.
  * What was checked cannot be changed; it is sent back first. The order shows who checked it and when.
  * A group order and the Personnel Import make many orders at once. There the second person is whoever submits or imports, who
    may not be the one who made the document. Cancelling an order needs no second person, as before.
* **A mark per slip (P10).** In the variance report a payroll user marks draft slips as *Checked* or *Questioned*, the latter with a
  note (the word "held" is taken by the guarantees). A mark changes no state and stops nothing: the month's checklist counts the
  marks, and the approver is told how many questions are open. A new calculation with another result removes *Checked*; a question stays
  until somebody takes it away. The approved record keeps its mark.
* **Payroll Pivot (P11).** A report over the calculation lines of a range of months: two groups down and one across, out of person,
  work site, cost centre, project, pay item, kind, month paid and month it belongs to; amount, insurable or taxable. Earnings and
  the employer's share are divided by a person's cost split as the posting does. Drafts and settlements count (settlements can be left
  out); recalculations do not, since a slip pays their differences. It refuses to add earnings and deductions together.
* **Eid days of one person (P12).** A settlement can increase, decrease or replace the Eid days, with a reason. A day is worth its
  share of the Eid of a full year, so the cap of the law applies to it in proportion. The working shows the days, and the settlement notes
  when the result is lower than the days of the wage parameter set give. The list of settlements got two actions: make the yearly drafts
  for everybody (this existed without a button), and change the Eid days of the chosen drafts.

* **Posting sources.** `rahparvaz` lets a company say which parts of the system may post to an account (`posting_sources_design.md`).
  The vouchers of this app now count as payroll there; before, they would have counted as written by hand.

**Not built, on purpose.** A severance rate above 1. It depends on D4, and an agreed extra amount can already be entered as a row
of its own in the settlement, where it stays apart from what the law gives.

## 16. Risks

| Risk | Answer |
|---|---|
| The law changes during the year or backwards | Dated versions and recalculation |
| A wrong legal reading creates debt for years | No defaults; the choice is recorded with who made it; the recalculation shows the cost of the other reading |
| The file formats cannot be obtained | The lists can be printed and typed in; exporters are separate from calculation |
| An HRMS update changes an extended method | Few, named seams (3.3); adapter tests; each extension checks at start that the method exists with the expected arguments and otherwise refuses payroll with a clear message |
| Salary data leaks | Slice 0 comes before any real person is entered; permission tests |
| The old system's numbers are themselves wrong | Differences are explained, not copied |

---

## Annex A. Legal values and rules

**1405 values**

| Value | Rial | Evidence |
|---|---|---|
| Minimum daily wage | 5,541,850 | S |
| Raise for other levels | 45% of the fixed wage + 519,549 a day, at least the minimum | S |
| Seniority base | 166,667 a day after one year | S |
| Housing, from 1 Farvardin | 30,000,000 a month; 9,000,000 in 1404 | S (Cabinet resolution 9234, 15 Ordibehesht 1405) |
| Household goods / marriage | 22,000,000 / 5,000,000 a month | S |
| Child allowance | 3 × the minimum daily wage = 16,625,550 per child and month | O (rule), S (amount) |
| Insurable wage per day | 5,541,850 to 38,792,950 | S |
| Tax exemption | 4,800,000,000 a year | OM (INTA 200/1005/ص, 31 Farvardin 1405) |
| Tax above it, annual limits in million rial | 10% to 9,600 · 15% to 12,000 · 20% to 14,400 · 25% to 16,800 · 30% above | OM |

As of 2026-12-08 a mid-year change of the 1405 wage was under discussion and not decided, and the 1406 values did not exist (S).

**Permanent rules used**

| Rule | Basis | Evidence |
|---|---|---|
| A 31-day month is paid for 31 days | Labour Code Art. 37 | O |
| What is fixed wage and what is not | Art. 36 | O |
| Limits on deductions from pay | Arts. 44, 45 | O |
| Mission allowance at least the fixed wage, from 50 km or overnight | Art. 46 | O |
| 44 hours a week, 36 for hard jobs | Arts. 51, 52 | O |
| Shift 10 / 15 / 22.5%; night +35%; overtime +40%, at most 4 hours a day, none for hard jobs | Arts. 56, 58, 59, 61 | O; base is D2 |
| Friday work +40% with another rest day | Art. 62 | O |
| Night work is work between 22:00 and 06:00 | Art. 53 | to be read in the official text |
| Yearly leave in hard and harmful jobs: longer than one month (the number is entered in the wage parameter set) | Art. 64 note | to be read in the official text |
| Leave: one month including four Fridays; at most 9 days carried; the balance is paid at the end | Arts. 64, 66, 71 | O |
| New hire registered with the SSO within 15 days | Insurance list regulation | O (as of 2016) / S |
| Severance days by reason | Arts. 20, 24, 27, 31, 32, 165 | O; base is D4 |
| Eid: 60 days, at most 90 × the minimum daily wage, by months | Law of 6 Esfand 1370 | S |
| Insurance 7% / 20% / 3% | SSO law Art. 28; Unemployment Insurance Law Art. 5 | O (2016–17 copies) |
| 4% for hard and harmful jobs, on the worker's request | SSO law Art. 76 note 2 | O |
| Insurance list and payment by the end of the next month | SSO law Art. 39 | O |
| Contracted work: the list per contract, and clearance | SSO law Arts. 38, 41 | to be read in the official text |
| Salary tax paid and listed by the end of the next month | Direct Tax Law Art. 86 | S |
| Other employer: flat rate, no exemption | Art. 86 note 1 | S |
| Exempt: severance and unused leave; Eid to 1/12; benefits in kind to 2/12 | Art. 91 | S |

## Annex B. HRMS 16.53.2 facts this design relies on

Checked in the source on 2026-12-08. They are checked again at each update (15.3).

| Fact | Consequence |
|---|---|
| `get_month_details` counts Gregorian months from the fiscal year's start: 1 March 2027 gives 21–31 March **2026** | Periods are always explicit |
| `Salary Slip.get_date_details` derives dates only when the end date is empty | Explicit dates are kept |
| The tax slab adds one rial per bracket; without a Payroll Period tax is silently zero | HRMS tax is not used |
| Arrear keeps only positive differences, once per payroll period | Own recalculation |
| Cancelling a Salary Slip leaves its accounting entry | Cancel only through the Payroll Entry |
| Cancelling a Payroll Entry cancels **and deletes** its slips | Refused after approval; calculation records do not depend on the slip |
| `submit_salary_slips_for_employees` skips slips with negative net pay or a validation error, then calls `make_accrual_jv_entry`; an exception there rolls everything back | 3.3, 8.2 |
| One account per Salary Component and company; project only from the Payroll Entry | Payroll Account Set |
| ERPNext queues a Journal Entry above 100 rows | At most 90 rows |
| HRMS adds Payroll Entry to `period_closing_doctypes`, but ERPNext's check is bound to ERPNext's own list | Own locks |
| ERPNext accepts a party only on accounts of type Receivable, Payable, Equity or none | 4.5 |
| A Salary Structure Assignment with base 0 evaluates no component | 3.3 |
| `on_submit` of a slip reads `benefit_ledger_components`, which only `calculate_net_pay` of HRMS sets | `create_benefits_ledger_entry` is replaced |
| A Payroll Entry counts as submitted even if a slip was skipped | The posting waits for every slip |
| The forms ask for dates without sending the company | The dates are handled on the form, and checked on the server |
| The reports of module Payroll query slips without permissions | They are closed (13.1) |

## Annex C. Sources

* Labour Code: [ILO NATLEX translation, archived](https://web.archive.org/web/20191229141435/http://www.ilo.org/dyn/natlex/docs/WEBTEXT/21843/64830/E90IRN01.htm)
* 1405 wage circular and housing resolution: [ekhtebar, wage](https://www.ekhtebar.ir/بخشنامه-مزد-۱۴۰۵-ابلاغ-شد/), [ekhtebar, housing](https://www.ekhtebar.ir/مصوبه-کمک-هزینه-مسکن-کارگران-مشمول-قان/)
* 1405 tax: [copy of the INTA circular](https://thdorsan.com/law-doc/احکام-مالیاتی-قانون-بودجه-سال-کل-کشور-200-1005-ص)
* Circular 200/1405/59: [SNN, 4 Aban 1405](https://snn.ir/fa/news/1477507/), [Tasnim, 28 Mehr 1405](https://www.tasnimnews.ir/fa/news/1405/07/28/3727740/), [Mehr, 28 Mehr 1405](https://www.mehrnews.com/news/6984124/)
* Eid law: [ekhtebar](https://www.ekhtebar.ir/قانون-تعیین-عیدی-و-پاداش-سالانه-کارگرا/)
* SSO law Art. 28 and Direct Tax Law Arts. 86, 91: [wikihoghoogh, Art. 28](https://wikihoghoogh.net/wiki/ماده_۲۸_قانون_تامین_اجتماعی_مصوب_۱۳۵۴), [hesabdanan, Art. 86](https://hesabdanan.com/library/terms-and-conditions/direct-taxes-law/book3/season3/matter86/), [wikihoghoogh, Art. 91](https://wikihoghoogh.net/wiki/ماده_91_قانون_مالیات_های_مستقیم)
* 1405 insurable-wage limits: [eghtesadnews](https://www.eghtesadnews.com/بخش-اخبار-سایر-رسانه-ها-61/782911-)
* Insurance list regulation: [ekhtebar](https://www.ekhtebar.ir/آئین-نامه-طرز-تنظیم-صورت-مزد-و-حقوق-و-مو/)
