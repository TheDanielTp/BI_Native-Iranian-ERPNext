# Performance statements design: صورت سود و زیان and صورت سود و زیان جامع

Status: implemented (phases 0–11; phase 12 is an interface). Research basis: `reports/Iranian profit and loss statement.md`
and its notes in `research_notes/Iranian profit and loss statement/`. Items the research could not
verify against the official text are marked **verify**.

## Principle

The app serves any number of Iranian reporting entities. **Nothing in code, templates or tests
refers to a particular company, chart of accounts or account number.** A company's specifics are
configuration it owns: a reporting profile, a category on each account, the choice of a shipped
layout. The reports are complete with respect to the Iranian standards, whether or not a given
company uses every feature today.

## Scope

A complete Iranian set (Std 1 para 9) has five statements plus notes. This design covers the two
performance statements and the P&L-related note data:

| Statement / note | In this design |
|---|---|
| صورت سود و زیان (by function or by nature) | yes |
| صورت سود و زیان جامع | yes |
| Notes fed by the P&L: expenses by nature (para 98), EPS basis (Std 30), discontinued operations analysis (Std 31), tax expense split (Std 35) | data and layout hooks |
| صورت تغییرات در حقوق مالکانه, صورت جریان‌های نقدی | no (separate designs); this design defines the restatement and comprehensive-income data they consume |
| Iranian Statement of Financial Position | exists; shares the foundations below |

## Requirements

| # | Requirement | Source |
|---|---|---|
| R1 | Minimum face items: درآمدهای عملیاتی؛ هزینه‌های مالی؛ سهم از سود یا زیان واحدهای وابسته و مشارکت‌های خاص (ارزش ویژه)؛ هزینه مالیات؛ one amount for discontinued operations؛ سود یا زیان دوره؛ its attribution to NCI and owners of the parent | Std 1 para 83 |
| R2 | Expense analysis **by function or by nature**, the entity's choice; by function also requires disclosure of depreciation, amortisation and employee benefits | Std 1 paras 93–98 |
| R3 | Function layout of the Audit Organization model (1401): operating «سایر درآمدها / سایر هزینه‌ها» above سود عملیاتی; «سایر درآمدها و هزینه‌های غیرعملیاتی» below هزینه‌های مالی | model 1401 |
| R4 | Extra sub-totals only if made of recognised items, clearly named, consistent | Std 1 para 86 |
| R5 | No offsetting of income and expense (except where a standard allows, e.g. disposal gains net of carrying amount); no extraordinary items | Std 1 paras 31–34, 90 |
| R6 | No «گردش حساب سود انباشته» under the P&L; corrections and policy changes go through equity | revised Std 1; Std 34 |
| R7 | Comparative prior period for every amount; restated comparatives labelled «(تجدید ارائه شده)»; discontinued operations re-presented in the comparative | Std 1 para 36–37; Std 34; Std 31 |
| R8 | Currency and rounding level stated; negatives in parentheses; note-reference column «یادداشت»; footer «یادداشت‌های توضیحی، بخش جدایی‌ناپذیر صورت‌های مالی است» | Std 1 para 52; model |
| R9 | Basic EPS in ریال, split عملیاتی / غیرعملیاتی and continuing / discontinued, each net of its tax effect, on the weighted average of ordinary shares less treasury shares; diluted EPS when dilutive instruments exist (**verify** Std 30 text) | Std 30; model note 15 |
| R10 | Comprehensive income: سود یا زیان دوره → OCI grouped into items never reclassified and items that may be reclassified → tax → سود و زیان جامع → attribution; omitted when OCI is nil | Std 1 paras 100–103, 107 |
| R11 | Consolidated statements: share of associates' results; attribution of profit and comprehensive income to owners and NCI; EPS on the parent owners' share | Std 39; Std 1 paras 83, 100 |
| R12 | Interim P&L: the discrete quarter and year-to-date, each with the prior-year comparative | Std 22 (revised 1400) |
| R13 | Non-profit entities may retitle statements and lines («صورت درآمد و هزینه», «مازاد (کسری) درآمد بر هزینه») | Std 1 para 5 |
| R14 | The same format and valuation methods as the previous year, or both versions | Commercial Code art. 233 |
| R15 | A closed year still shows its full result: year-end closing documents excluded | closing practice |
| R16 | Jalali fiscal year starting in any month; Jalali months and fiscal quarters | local practice |
| R17 | Drill-down to the Iranian ledgers; Excel and print output in the model layout | local software |

## Architecture

```
Iranian Profit and Loss Statement / Iranian Statement of Comprehensive Income (Script Reports)
  └─ rahparvaz/accounting/performance_statements.py
       ├─ Financial Reporting Profile of the company → layout, terminology, unit, scope, EPS
       ├─ JalaliFinancialReportEngine (subclass of ERPNext's Financial Report Template engine)
       │    ├─ Jalali periods (get_jalali_period_list)
       │    ├─ document-kind exclusions in every GL query (flow default: account closing out)
       │    ├─ per-row operation scope (continuing / discontinued / all)
       │    └─ row metadata kept for presentation (reference code, note, hidden)
       ├─ adjustments: comparative restatements, EPS, consolidation attribution (interfaces)
       ├─ presentation: columns per view, terminology, unit, footing, parentheses, titles
       └─ integrity checks: mapping identity, unmapped / disabled accounts → visible errors
```

ERPNext 16's template engine already evaluates ordered rows, formulas, sub-totals and Excel
styles, and the app already subclasses it with Jalali periods and exclusions. Layouts are data,
which serves R14. Its weaknesses (it reads only enabled leaf accounts; a formula error silently
becomes 0) are fenced off by the integrity checks. No ERPNext file is changed.

## Decisions

### 1. Closing documents in flow statements (correctness foundation)

1. Every flow statement (P&L, comprehensive income, cash flow, gross-profit) **excludes
   account-closing documents** (Journal Entry subtype `Account Closing Entry` and Period Closing
   Vouchers) unless the request sets `include_account_closing_documents`. ERPNext's own report
   pages, charts and API callers never send the filter and must not show a closed year as zero.
   The SOFP keeps its current filters.
2. `document_kinds.flow_excluded_kinds(filters)` = the user's choices plus `account_closing`
   unless included.
3. `execute_profit_and_loss`, `execute_cash_flow` and `execute_gross_and_net_profit` run inside
   `excluding(flow_excluded_kinds(filters))` and `_fast_account_queries()`, as the Balance Sheet
   adapter does. On the template path the engine receives `_flow_statement = 1` and
   `JalaliFinancialQueryBuilder` applies the flow default.
4. The Iranian Trial Balance recognises account-closing Journal Entries through `document_kinds`
   too (today it checks only Period Closing Vouchers).

### 2. Financial Reporting Profile (one per company)

A new doctype `Financial Reporting Profile` (named by company) holds every reporting choice, so
the reports contain no company knowledge:

| Field | Values | Effect |
|---|---|---|
| entity_type | انتفاعی / غیرانتفاعی | terminology set (Decision 5) |
| expense_analysis | بر حسب کارکرد / بر حسب ماهیت | face layout (R2) |
| statement_scope | جداگانه / تلفیقی | consolidated rows and attribution (R11) |
| present_eps | check | EPS block (R9); needs the share register |
| eps_tax_allocation | تسهیم به نسبت / حساب‌های مالیات تفکیک‌شده | how tax is split between operating and non-operating EPS (**verify** Std 30) |
| reporting_unit | ریال / هزار ریال / میلیون ریال | default unit (R8) |
| pl_template, oci_template | Link to Financial Report Template | default: the shipped layout for the chosen analysis |
| terminology overrides | child table: reference code → label | para 5 and para 89 retitling |
| note numbers | child table: reference code → note number | the «یادداشت» column, per company and year |
| template history | child table: fiscal year → template | R14: the report warns when the layout changed from the prior year |

### 3. Account classification

Two independent attributes on every income, expense and OCI account:

**(a) Function category**: ERPNext's `Account.account_category`. The app ships the Iranian set in
`rah_parvaz/financial_report_template/account_categories.json`. A category has one root type,
so lines that net income and expense have two categories.

| Code | Category | Root | Face line (function layout) |
|---|---|---|---|
| REV | درآمدهای عملیاتی | Income | درآمدهای عملیاتی |
| REV-RET | برگشت از فروش و تخفیفات | Income | netted into درآمدهای عملیاتی; shown in its note |
| COGS | بهای تمام‌شده درآمدهای عملیاتی | Expense | بهای تمام‌شده درآمدهای عملیاتی |
| SELL | هزینه‌های فروش و توزیع | Expense | هزینه‌های فروش، اداری و عمومی (split in its note) |
| ADMIN | هزینه‌های اداری و عمومی | Expense | هزینه‌های فروش، اداری و عمومی |
| IMP | زیان کاهش ارزش دریافتنی‌ها | Expense | زیان کاهش ارزش دریافتنی‌ها |
| OOI | سایر درآمدهای عملیاتی | Income | سایر درآمدها |
| OOE | سایر هزینه‌های عملیاتی | Expense | سایر هزینه‌ها |
| FIN | هزینه‌های مالی | Expense | هزینه‌های مالی |
| ASSOC-I / ASSOC-E | سهم از سود / زیان واحدهای وابسته و مشارکت‌های خاص | Income / Expense | its own line (R1) |
| NOI | سایر درآمدهای غیرعملیاتی | Income | سایر درآمدها و هزینه‌های غیرعملیاتی |
| NOE | سایر هزینه‌های غیرعملیاتی | Expense | سایر درآمدها و هزینه‌های غیرعملیاتی |
| TAX-CUR / TAX-DEF | هزینه مالیات جاری / مالیات انتقالی | Expense | هزینه مالیات بر درآمد (split in its note, Std 35) |
| OCI-REVAL | مازاد تجدید ارزیابی دارایی‌ها | Equity | comprehensive income, not reclassified |
| OCI-DB | تجدید اندازه‌گیری طرح‌های مزایای تعریف‌شده | Equity | comprehensive income, not reclassified |
| OCI-FX | تفاوت تسعیر ارز عملیات خارجی | Equity | comprehensive income, may be reclassified |
| OCI-ASSOC-N / OCI-ASSOC-R | سهم از سایر اقلام جامع واحدهای وابسته | Equity | in each group |
| OCI-TAX | مالیات اقلام سود و زیان جامع | Equity | comprehensive income tax line |
| INV-FG | موجودی کالای ساخته‌شده و در جریان ساخت | Asset | nature layout: «تغییرات در موجودی…» |

Mapping is per leaf account, never by tree position or code prefix: Iranian charts often hold
finance costs or taxes inside an administrative کل, or put operating expenses under a heading
named non-operating.

**(b) Expense nature**: custom field `Account.rahparvaz_expense_nature` (Select): مواد اولیه و
ملزومات مصرف‌شده؛ هزینه مزایای کارکنان؛ استهلاک دارایی‌های ثابت مشهود؛ استهلاک دارایی‌های نامشهود؛
سایر هزینه‌ها. It drives the nature layout and the para 98 disclosure under the function layout.

**Enforcement**

* `Account.validate` (doc_event): in a company with a profile, an income or expense leaf cannot be
  saved without a category, nor an expense leaf without a nature. OCI categories are allowed only
  on Equity accounts.
* Under the nature layout, an expense account posted through a perpetual-inventory COGS account
  mixes natures. The nature layout is valid only when cost of sales is recorded by nature
  (absorption and variance accounts, or the periodic method). The report refuses the nature layout
  when a COGS-category account has postings in the period, and says why.

### 4. Shipped layouts

App-owned templates in `rah_parvaz/financial_report_template/<name>/<name>.json`. Rows use
Period Movement with `reverse_sign`, so income is positive, expenses negative and every sub-total
is a sum. Every row has a stable reference code; labels come from the terminology set.

**Layout F: «صورت سود و زیان – طبقه‌بندی بر حسب کارکرد»** (model 1401)

| Ref | Line | Formula / source | Scope |
|---|---|---|---|
| H_CONT | عملیات در حال تداوم | heading | |
| REV | درآمدهای عملیاتی | REV + REV-RET | continuing |
| COGS | بهای تمام‌شده درآمدهای عملیاتی | COGS | continuing |
| GP | **سود (زیان) ناخالص** | REV + COGS | |
| SGA | هزینه‌های فروش، اداری و عمومی | SELL + ADMIN | continuing |
| IMP | زیان کاهش ارزش دریافتنی‌ها | IMP; hide when empty | continuing |
| OOI | سایر درآمدها | OOI; hide when empty | continuing |
| OOE | سایر هزینه‌ها | OOE; hide when empty | continuing |
| OP | **سود (زیان) عملیاتی** | GP + SGA + IMP + OOI + OOE | |
| FIN | هزینه‌های مالی | FIN | continuing |
| ASSOC | سهم از سود (زیان) واحدهای وابسته و مشارکت‌های خاص | ASSOC-I + ASSOC-E; hide when empty | continuing |
| NONOP | سایر درآمدها و هزینه‌های غیرعملیاتی | NOI + NOE | continuing |
| PBT | **سود (زیان) عملیات در حال تداوم قبل از مالیات** | OP + FIN + ASSOC + NONOP | |
| TAX | هزینه مالیات بر درآمد | TAX-CUR + TAX-DEF | continuing |
| NP_CONT | **سود (زیان) خالص عملیات در حال تداوم** | PBT + TAX | |
| H_DISC | عملیات متوقف‌شده | heading; hide when empty | |
| DISC | سود (زیان) خالص عملیات متوقف‌شده | all P&L categories | discontinued |
| NP | **سود (زیان) خالص** | NP_CONT + DISC | |
| ATTR_OWN / ATTR_NCI | قابل انتساب به: مالکان شرکت اصلی / منافع فاقد حق کنترل | consolidation interface | consolidated only |
| EPS block | سود پایه هر سهم: عملیاتی، غیرعملیاتی، ناشی از عملیات در حال تداوم، ناشی از عملیات متوقف‌شده، سود پایه هر سهم (ریال); diluted lines when present | EPS service (Decision 7) | when present_eps |
| ACT_NP | (hidden) all Income − all Expense | root_type filters | all |
| VAL_DIFF | (hidden) NP − ACT_NP | must be 0 | |

**Layout N: «صورت سود و زیان – طبقه‌بندی بر حسب ماهیت»** (Std 1 para 96, completed with the
para 83 items):

| Ref | Line | Source |
|---|---|---|
| REV | درآمدهای عملیاتی | REV + REV-RET |
| OI | سایر درآمدها | OOI |
| INVCH | تغییرات در موجودی کالای ساخته‌شده و کالای در جریان ساخت | movement of INV-FG accounts, sign reversed |
| MAT | مواد اولیه و ملزومات مصرف‌شده | expense accounts of nature «مواد اولیه و ملزومات» |
| EMP | هزینه مزایای کارکنان | nature «مزایای کارکنان» |
| DEP | هزینه استهلاک دارایی‌های ثابت مشهود و دارایی‌های نامشهود | both depreciation natures |
| OTH | سایر هزینه‌ها | nature «سایر», excluding FIN, ASSOC, NOI/NOE, TAX categories |
| TOTEXP | **جمع هزینه‌ها** | INVCH + MAT + EMP + DEP + OTH |
| FIN, ASSOC, NONOP, PBT, TAX, NP_CONT, DISC, NP, attribution, EPS, ACT_NP, VAL_DIFF | as in layout F | |

**Layout C: «صورت سود و زیان جامع»** (R10):

| Ref | Line | Source |
|---|---|---|
| NP | سود (زیان) خالص | from the P&L run of the same filters |
| H_OCI | سایر اقلام سود و زیان جامع | heading |
| H_NR | اقلامی که به سود یا زیان دوره منتقل نخواهد شد | heading |
| OCI_REVAL, OCI_DB, OCI_ASSOC_N | مازاد تجدید ارزیابی…؛ تجدید اندازه‌گیری…؛ سهم واحدهای وابسته | Period Movement of the OCI categories |
| H_R | اقلامی که در صورت تحقق شرایط خاص به سود یا زیان دوره منتقل خواهد شد | heading |
| OCI_FX, OCI_ASSOC_R | تفاوت تسعیر ارز عملیات خارجی؛ سهم واحدهای وابسته | |
| OCI_TAX | مالیات اقلام سود و زیان جامع | OCI-TAX (or net presentation, para 102) |
| OCI_TOT | **سایر اقلام سود و زیان جامع پس از کسر مالیات** | sum |
| CI | **سود (زیان) جامع دوره** | NP + OCI_TOT |
| ATTR | قابل انتساب به: مالکان شرکت اصلی / منافع فاقد حق کنترل | consolidated only |

When every OCI line is zero for both periods, the report prints «اجزای صورت سود و زیان جامع محدود
به سود خالص است و ارائه آن مورد ندارد» instead of a table, as the standard allows.

**Ownership and sync.** ERPNext's sync only inserts missing templates and never updates them.
The app's `after_migrate` runs `sync_performance_templates()`: it upserts the shipped layouts from
JSON (the shipped layout is authoritative) and validates them with ERPNext's `TemplateValidator`.
A company that needs a different layout makes a copy under another name and points its profile
at it; the sync never touches copies. Layout changes happen only through reviewed commits.

### 5. Terminology sets

Labels are resolved at run time: the shipped label of each reference code, replaced by the
entity-type set, then by the profile's overrides. Default غیرانتفاعی set: title «صورت درآمد و هزینه»;
every «سود (زیان) …» result line becomes «مازاد (کسری) درآمد بر هزینه …»; «سود (زیان) ناخالص» becomes
«مازاد (کسری) ناخالص»; the EPS block is not offered. Para 89 retitling (financial institutions)
uses the same override table.

### 6. Operation scope and discontinued operations (Std 31)

* A component held for sale or disposed of is identified by an **accounting-dimension value**
  (Cost Center by default; configurable) carrying `rahparvaz_discontinued_from` (date). Accounts
  stay as they are.
* Each template row has `rahparvaz_operation_scope`: continuing, discontinued or all.
  `JalaliFinancialQueryBuilder` adds the dimension condition per scope. Continuing rows exclude the
  component's GL rows; DISC takes all of them.
* The classification applies to **both** columns, so the comparative is re-presented automatically
  (R7), and the DISC line's note analysis (revenue, expenses, tax) comes from the same rows.

### 7. Earnings per share (Std 30)

* `Share Capital Movement` doctype per company: date, type (issue, bonus issue, split or
  consolidation, treasury purchase, treasury sale), number of shares, reference document.
* Weighted average ordinary shares per period from the movements. Bonus issues, splits and
  consolidations are applied retrospectively to all periods presented, including the comparative.
* Operating EPS = (OP − its tax effect) ÷ shares; non-operating EPS = (FIN + ASSOC + NONOP − its
  tax effect) ÷ shares; continuing and discontinued likewise. The tax effect follows the
  profile's `eps_tax_allocation` (**verify** the Std 30 rule).
* Diluted EPS («سود تقلیل‌یافته هر سهم») lines when the profile lists dilutive potential ordinary
  shares (**verify** Std 30 presentation).
* Implemented as Custom API rows (`rahparvaz.accounting.eps.*`) returning one value per period;
  shown in ریال regardless of the statement unit.

### 8. Comparatives, restatement and layout changes (Std 34, art. 233)

* `Comparative Restatement` doctype per company: fiscal year restated, reason (اصلاح اشتباه /
  تغییر رویه حسابداری / طبقه‌بندی مجدد), approval status, lines (function category or account,
  amount), linked correcting Journal Entries.
* The report adds approved restatements to the comparative column only and labels it
  «(تجدید ارائه شده)». The same records feed the future equity statement's
  «اصلاح اشتباهات / تغییر در رویه‌های حسابداری» rows.
* Comparatives are always computed in the current layout from the GL (re-presentation). When the
  profile's template history shows a different layout for the prior year, the report warns that
  art. 233 requires disclosure and offers «نمایش با قالب سال قبل».

### 9. Consolidated scope (Std 39)

The P&L report does not consolidate. When the profile's scope is تلفیقی, the company is a
consolidation company whose GL holds the combined amounts, and the attribution rows call the
interface `rahparvaz.consolidation.attribution(filters, periods) → {owners: [...], nci: [...]}`.
Until a consolidation module provides it, the تلفیقی scope cannot be selected. Associates'
results under the equity method use the ASSOC categories in both scopes.

### 10. The reports

**«Iranian Profit and Loss Statement»** (fa «صورت سود و زیان», on-screen title from the
terminology set) and **«Iranian Statement of Comprehensive Income»** (fa «صورت سود و زیان جامع»).
Script Reports, module Rah Parvaz, ref doctype GL Entry, roles Accounts Manager, Accounts User and
Auditor, `prepared_report: 0`, `disable_prepared_report_automation: 1`.

Filters:

| Filter | Default |
|---|---|
| شرکت | user default; the company must have a profile |
| سال مالی | the company's latest ended fiscal year |
| نمایش | صورت مالی / میان‌دوره‌ای / مدیریتی |
| دوره میان‌دوره‌ای | the latest ended fiscal quarter (interim view) |
| مقایسه با دوره قبل | on |
| واحد مبالغ | profile unit |
| نمایش ریز حساب‌ها | off (leaf accounts under each line) |
| افشای ماهیت هزینه‌ها | off (function layout only) |
| نادیده گرفتن اسناد بستن حساب‌ها | on |
| مرکز هزینه، پروژه، ابعاد حسابداری | empty (ERPNext dimension filters) |

Views:

* **صورت مالی**: «شرح | یادداشت | current year | prior year», current year first (the engine's
  oldest-first periods are reversed). Header: company, title, «برای سال مالی منتهی به …»,
  «(مبالغ به … ریال)». Footer per R8. A prior year missing in ERPNext shows «-» with a note.
* **میان‌دوره‌ای** (R12): current quarter | same quarter last year | year-to-date | prior year-to-date.
* **مدیریتی**: Jalali months or fiscal quarters of the year, a total and «درصد از درآمد» (each line ÷
  درآمدهای عملیاتی, computed in the wrapper); optional same months of the prior year; exact figures.

Presentation rules:

* **Rounding and footing**: in a rounded unit, each face line is rounded from its exact value and
  each sub-total is the sum of the rounded lines above it, so the statement foots; the exact
  identity stays in the hidden check rows.
* Negatives in parentheses, zero as «-», Persian digits on screen, in print and in Excel.
* **Nature disclosure** (para 98): under the function layout, a block of employee benefits,
  depreciation and amortisation included in the face lines, with a check row tying to the face.

Integrity checks on every run, shown as an error above the table, never silently:

1. `VAL_DIFF ≠ 0`: lists income and expense leaves with postings in the period whose category is
   missing or unused by the layout, with amounts.
2. Disabled income or expense accounts with postings in the period.
3. Expense accounts without a nature (nature layout and nature disclosure).
4. The nature layout over COGS postings (Decision 3).
5. Memorandum accounts in the GL (the SOFP check, shared).

Drill-down: a line or leaf opens the Iranian Accounting Ledger for its accounts, column dates,
scope and exclusions. Output: Excel through the app's Jalali export and `get_xlsx_styles`;
print templates in the model layout (A4 portrait, Vazirmatn, single rules under sub-totals, a
double rule under the result, signature block).

### 11. Engine extension

All in `localization/standard_reports.py` subclasses:

* `JalaliFinancialQueryBuilder`: flow default (Decision 1.3) and per-row operation scope
  (Decision 6); account requests are keyed by (filter, scope).
* `JalaliFinancialReportEngine.format_report_data`: keeps `reference_code`, note, scope and the
  row's accounts on each output row (the stock formatter drops them); applies terminology.
* Custom API rows for EPS and attribution; the comprehensive-income engine takes NP from a P&L
  run with the same filters.

### 12. Onboarding a company

The same steps for every company, through generic tools:

1. Create its Financial Reporting Profile (entity type, analysis method, scope, unit, EPS).
2. Open **«Account Classification Review»** (new Script Report): every income, expense and OCI
   candidate account with its category, nature and postings in a chosen period, unmapped and
   inconsistent accounts first, with bulk assignment of category and nature.
3. Run the statement; the integrity checks must be clean.

No company-specific mapping script lives in the repository.

## Testing

* **Synthetic fixtures** built by test code, never real company data: a set of test companies
  whose charts exercise every feature: function and nature layouts; انتفاعی and غیرانتفاعی
  terminology; a fiscal year starting mid-year and a 366-day Jalali year; closing by account-closing
  Journal Entry and by Period Closing Voucher; a discontinued component with re-presented
  comparatives; an approved restatement; EPS with a bonus issue and treasury shares; OCI in both
  groups and the omission case; an interim quarter; unmapped, disabled and nature-less accounts.
  Expected values are computed independently from the fixture's postings.
* **Pure tests**: flow exclusion defaults; column order per view; footing; parentheses and digits;
  terminology resolution; EPS weighting; scope split.
* **Live checks** (read-only `bench execute`, over every company with a profile): face result =
  GL `sum(credit − debit)` on income and expense with `exclusion_sql`; `VAL_DIFF = 0`; ERPNext's own
  P&L page equals the GL; management months sum to the year; report flags; the shipped templates
  pass `TemplateValidator` (re-run after any ERPNext upgrade past 16.34).
* Tests call statements through the app's adapters, never ERPNext's `profit_and_loss_statement.execute`
  directly: outside the Jalali periods it splits a 366-day year into two periods with one key.
* **External acceptance**: audited statements of real entities are used only to confirm results
  after a company is onboarded, not as design input.

## Implementation plan

| Phase | Work | Main files | Done when |
|---|---|---|---|
| 0 | Settle the uncommitted `_fast_account_queries` change from the stopped speed-up session (review, test, commit or drop) | `localization/standard_reports.py` | SOFP output unchanged, timing recorded |
| 1 | Flow-statement exclusion and Trial Balance fix (Decision 1); live GL-identity check | `accounting/document_kinds.py`, `localization/standard_reports.py`, Iranian Trial Balance | ERPNext's own P&L equals the GL for every closed year of every company |
| 2 | Financial Reporting Profile; categories JSON; nature field; Account validation; template custom fields (scope, note) | new doctype, `rah_parvaz/financial_report_template/account_categories.json`, setup module, `hooks.py` | migrate creates them; validation rejects incomplete accounts |
| 3 | Account Classification Review report | `rah_parvaz/report/account_classification_review/` | every unmapped account with postings is listed and assignable |
| 4 | Layouts F, N, C; terminology sets; `sync_performance_templates()` | `rah_parvaz/financial_report_template/*/`, sync module | templates validate; VAL_DIFF = 0 on every fixture |
| 5 | Engine extension (Decision 11) and the P&L report: statutory view, checks, drill-down, Excel, print | `rah_parvaz/report/iranian_profit_and_loss_statement/`, `accounting/performance_statements.py`, `translations/fa.csv` | fixture expectations met; live checks clean |
| 6 | Shared statement JS moved out of the SOFP into `public/js/`, used by all statements | `public/js/`, SOFP js | SOFP unchanged on screen |
| 7 | Comprehensive-income report and layout C | `rah_parvaz/report/iranian_statement_of_comprehensive_income/` | omission rule and both OCI groups on fixtures |
| 8 | Discontinued operations: dimension flag, per-row scope, re-presentation | query builder, Cost Center custom field | fixture with a discontinued component |
| 9 | Comparative Restatement doctype and its use in the comparative column | new doctype, report | «(تجدید ارائه شده)» fixture |
| 10 | Share Capital Movement and the EPS rows | new doctype, `accounting/eps.py` | EPS fixtures, incl. bonus issue |
| 11 | Interim and management views; nature disclosure | report | quarter/YTD and month-sum checks |
| 12 | Consolidated scope, once a consolidation module provides `attribution()` | — | attribution fixture |

Phases 1–5 deliver a complete separate-entity P&L by function or nature for profit and non-profit
entities. Phases 7–11 complete the remaining standard requirements. Phase 12 depends on a
consolidation design that does not exist yet.

## Open points (standards, not data)

1. **verify** the 1401 model wording against any later Audit Organization model, especially after
   Std 43 became mandatory on 1404/01/01.
2. **verify** Std 30: the rule for allocating tax between operating and non-operating EPS, and the
   presentation of diluted EPS.
3. **verify** Std 31's required note analysis and Std 35's current and deferred tax note lines.
4. **verify** the consolidated model's attribution wording.
5. Non-profit wording: Std 1 para 5 permits retitling but prescribes no wording; the default
   غیرانتفاعی set should be checked by a practitioner, and every label stays overridable per profile.

## Implementation notes (where the build differs from the plan above)

* **Changes in inventories** is an expense *nature* («تغییرات در موجودی کالای ساخته‌شده و کالای در جریان
  ساخت»), not a movement of an asset category. Books kept by nature record it in P&L accounts
  (the periodic inventory adjustment and absorption accounts), so the statement by nature stays
  inside income and expense and its control row (VAL_DIFF) holds. The asset category was dropped.
* **Earnings per share** are computed by `financial_reporting/eps.py` from the statement's
  figures, not by Custom API template rows: they are in Rial per share, outside the statement
  unit and its footing. Income tax is allocated between operating and non-operating EPS in
  proportion to their profit before tax (the "separate tax accounts" option was dropped: it needs
  categories the standard does not define and its rule is unverified). Diluted EPS uses the
  profile's «سهام عادی بالقوه کاهنده» table (weighted potential shares and profit adjustment per
  year). Anti-dilution is not tested.
* **Discontinued operations** are identified by the Cost Center field «عملیات متوقف‌شده از تاریخ»
  (with its child cost centers). Another dimension is not configurable yet.
* **Presentation** is built from the engine's processed rows (`financial_reporting/statements.py`),
  not from ERPNext's report formatter, and every view is a list of columns run in one engine pass
  (statutory: years; interim: quarter and year-to-date with comparatives; management: months or
  quarters, the year and the prior year, with a percent-of-revenue column).
* **The profile is optional.** A company without one is reported with the doctype's defaults (the model
  statement: for-profit, by function, million Rial, no EPS), with a note and a link to create one;
  the strict account validation applies only once a profile exists.
* **Phase 6** shares the performance statements' own script (`public/js/performance_statements.js`);
  the Statement of Financial Position was left unchanged, because the P&L did not duplicate it.
* **Restatements** apply to full-year comparative columns; interim comparatives are not restated.
* A year that does not start on the first of a Jalali month has a short first month; its twelfth
  month and fourth quarter run to the year end.

## Tests

Run each with `bench --site <site> execute <module>.run_all` (all are read-only or roll back):
`rahparvaz.financial_reporting.test_foundations`, `.test_layouts`, `.test_discontinued`,
`.test_restatement_and_eps`, `.test_views`;
`rahparvaz.rah_parvaz.report.account_classification_review.test_account_classification_review`,
`…iranian_profit_and_loss_statement.test_iranian_profit_and_loss_statement`,
`…iranian_statement_of_comprehensive_income.test_iranian_statement_of_comprehensive_income`;
the flow-statement checks in `rahparvaz.localization.test_standard_reports` and
`…iranian_trial_balance.test_iranian_trial_balance.check_account_closing_exclusion`;
and `node tests/test_performance_statements.cjs`.
