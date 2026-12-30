# Posting sources of an account (HK-A6)

Which parts of the system may post to an account. A company can say, for example, that its bank accounts take postings only from
receipts, payments and cheques, so that a voucher typed by hand can't move the bank balance away from its documents. The plan is
row HK-A6 of `docs/hamkaran_gap_analysis.md`; the code is `accounting/posting_sources.py`.

Nothing is restricted until a company restricts it. There is no list of "accounts that should be restricted" in the app: the
company decides, from the report below.

## 1. The settings on the account

The section **Posting Sources** (منابع مجاز ثبت) on Account:

| Field | Meaning |
|---|---|
| Take Postings Only from Ticked Sources | Unticked (the default): every voucher may post. Ticked: only the sources ticked below. |
| One tick per source | See section 2. |
| Own Posting Sources | The same rule as the nature and the cash-flow settings: a Moein takes its Kol's settings and follows them until it has its own. |

With the restriction on and nothing ticked, the account takes only the openings, closings and system entries. That suits an account
such as retained earnings, which nobody posts to during the year. Without the restriction the ticks are cleared, so none is left to
surprise someone later. Memorandum accounts have no such section: they never reach the General Ledger.

A copied chart takes the settings with it. Changing them on an account of a child company is not a change of the chart, like the
other classification settings.

## 2. Where a voucher comes from

| Source | Documents |
|---|---|
| Vouchers Entered by Hand | A Journal Entry that carries none of the marks below, whatever its type (Bank Entry too). |
| Receipts, Payments and Cheques | Payment Entry, every step of a cheque, Invoice Discounting. |
| Sales Documents | Sales Invoice, POS Invoice; the monthly entries of deferred revenue. |
| Purchase Documents | Purchase Invoice; the monthly entries of deferred expense. |
| Stock Documents | Receipts, deliveries, stock entries and reconciliations; the entry of periodic inventory. |
| Fixed Asset Documents | Asset, its capitalization, repair, depreciation, value adjustment and disposal. |
| Payroll and Personnel Documents | Payroll runs, Expense Claim, Gratuity, Leave Encashment, final settlements, returned advances. |
| Other Documents | Any other document that posts, such as one of an app that hasn't named its source. |
| *Openings, Closings and System Entries* | Always allowed, so without a tick. See section 3. |
| *Imported Vouchers* | Always allowed too, and counted apart: an import doesn't say which part of the old system made a voucher. |

Most sources follow from the doctype. The Journal Entry is the hard one, because cheques, the year-end, depreciation, payroll and
people all post it. Its source is read from **stored marks**, never from who is signed in or which screen is open, so the check at
posting and the report on old vouchers agree:

1. system entries (section 3), then imported vouchers;
2. a field another app has named in its hook;
3. a cheque on a row;
4. for a reversal: the source of the entry it reverses;
5. a type made for one part (Deferred Revenue, Deferred Expense, Periodic Accounting Entry);
6. a row that names a document only one part of the system uses: an asset, a payroll run, a final settlement, an employee advance,
   an invoice discounting. Rows that name documents of two parts were put together by a person;
7. otherwise it was entered by hand. An invoice named on a row says nothing: a hand-typed settlement names it too.

**Known limit.** The Journal Entry that ERPNext's bank reconciliation makes from a bank transaction carries no mark when it is
posted, so it counts as entered by hand. On a restricted bank account use its Payment Entry, or tick the hand-entered source.

**A naming reference is not proof.** A person can name an asset on a row by hand. The control is there to stop mistakes, not a
person determined to get around it; the register and the report still show the voucher.

### Another app's documents

An app says in its `hooks.py` where its documents belong:

```python
rahparvaz_posting_doctypes = {"Loan Disbursement": "treasury"}
rahparvaz_posting_journal_links = {"ir_payroll_document": "payroll"}  # a Journal Entry with this field filled
```

The payroll app (`iranian_erpnext_hr`) needs the second line. Until it has it, its vouchers count as entered by hand, which matters
only on accounts a company has restricted.

## 3. What is never refused

- openings and closings: the year-end tool's vouchers, the Opening, Closing and Account Closing types, Period Closing Voucher;
- entries the system makes to match payments with invoices, and exchange gains and losses (`is_system_generated`), and an exchange
  revaluation made from its document;
- vouchers of the app's own importer (they carry its mark for good), and anything posted during a Data Import. A voucher that came
  through Data Import carries no mark afterwards, so the report counts it as entered by hand;
- patches, migrations and installs;
- cancelling, and rebuilding the ledger of, a voucher that was posted before the restriction. The check runs only when a voucher is
  submitted. A Tafsili Correction posts nothing new, so it isn't checked either.

## 4. The check

Once per voucher, on submit, after its ledger rows exist. The rows are what counts, so an account that ERPNext adds by itself (a
rounding account, a discount) is checked too. It reads the voucher's accounts and, only when one of them is restricted, the source.
Nothing is cached, so a changed setting works at once.

A refused voucher names each account, what it takes, and what the voucher counts as.

### Posting anyway, with a reason

The same rule the owner chose for locked periods (2026-12-13): the changer role of the register may submit it with a reason, others
may not. The reason, the accounts and the source go to the register's trail of the voucher (to a comment on the document when the
register is off). The voucher stays Temporary, unlike one posted into a locked period.

- On a draft Journal Entry the form says it in advance and offers **Submit with a Reason**.
- On any document, the refusal itself has that button, for the changer.
- The entry panel (`docs/voucher_entry_design.md`) names the sources of an account that takes nothing entered by hand, as soon as
  the row has the account.

While building this, one older fault came up and is fixed: a Journal Entry of more than 100 rows is submitted by a background job,
which didn't have the reason, so "Submit with a Reason" didn't work for it, in a locked period either.

## 5. The report

**Account Posting Sources** (منابع ثبت حساب‌ها), under Data Checks:

- *Accounts*: what each account takes, how many vouchers of the period are outside that, and how many each source posted. A source
  that posted nothing has no column. A company reads it before restricting an account, to see what the restriction would have stopped.
- *Outside the Sources*: those vouchers one by one.

It opens on the current fiscal year up to today or, for a company with nothing posted in it yet, on its latest year with postings.
Changing the company sets the period the same way. Dates that the user or a link gives stay.

## 6. Tests

`accounting/test_posting_sources.py` (settings, every mark, the check, the reason, the report) and
`tests/test_voucher_register.cjs` (the form's notices) and `tests/test_account_posting_sources.cjs` (the period the report opens on). Checked in the browser in Persian on hk-test: the section on a Kol and on its
Moein, the notice on a draft, the refusal and its button, the entry panel, both views of the report and its place in the menu.
