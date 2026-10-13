# Iranian Accounting Ledger (development app)

One report, `Iranian Accounting Ledger` / `دفتر حسابداری ایرانی`, reads posted
`GL Entry` rows. A Journal Entry is only one possible source voucher; invoices,
payments and other transactions are included when they post to the ordinary
ledger. The separate memorandum/`انتظامی` ledger remains outside its scope.

The filters select the view without changing the underlying source of truth:

| Account filter | Tafsili leaf filter | View |
| --- | --- | --- |
| Empty | Empty | Daybook: chronological vouchers, their posting lines, voucher difference and optional voucher totals. |
| One group account (Kol or any level above, roots included) | Empty | Kol: one movement per voucher, aggregated from every posting account beneath the group, with an opening/running/closing balance for the whole subtree. |
| One Moein | Empty | Moein: posted leaf-account lines with ERPNext General Ledger balance and filter semantics. |
| Empty | One leaf | Tafsili: matching entries across Moein accounts, with independent balances for each Moein. |
| Any account | Group or leaf | The account/Tafsili intersection, balanced independently for each (Tafsili leaf, Moein) pair. |

A selected Tafsili group filters entries and displays a separate section for
each matching leaf. A multi-account selection, or a higher chart branch, is an
analytical view, not a single account's formal Kol/Moein book. The optional
layer narrows matches. A GL row is selected once even when rules intersect:
the query uses a same-detail `EXISTS` predicate instead of multiplying rows.
Company permissions, Finance Book, party, voucher, cost-center, project and
other ERPNext accounting-dimension filters remain available. An account or
Tafsili leaf from a different company is rejected.

Moein and analytical-account modes preserve the original General Ledger's
balances, grouping, currency and filters while separating account and Tafsili
codes from titles. Kol mode is aggregated and therefore omits the Tafsili
columns: one Kol movement can contain many distinct Tafsili leaves.
The consolidated-voucher grouping mode cannot show a single Tafsili per row,
so those columns are hidden with an explanation. Daybook voucher subtotals
reflect the displayed lines; if a line-level filter omits part of a voucher,
the subtotal label explicitly says so rather than claiming a balanced full
voucher. Account-filtered voucher subtotals also describe only displayed
lines. Currency fields remain numeric for exports.

Vouchers of different transaction types are ordered by their first GL posting,
and their lines are kept together. Historical imports without
`voucher_detail_no` cannot prove the original source-line order; the fallback
is deterministic GL creation/name order. This interactive accounting report
must not be represented as a certified statutory book or frozen legal export.

Gregorian values remain the database/API format. The site's common
localization layer presents dates as Jalali and numbers as Persian in the UI.
The English internal report key is a stable Frappe route identifier; its
Persian display name comes from `translations/fa.csv` and can be renamed later.

## Behaviour notes

- **Period boundaries.** Every view uses the strict date range for opening
  vouchers (`is_opening`). ERPNext's General Ledger also pulls in opening
  vouchers of *later* fiscal years, which distorted earlier periods' opening
  balances (one Moein showed -548M instead of -438M); the Moein view therefore
  drops entries posted after the end date before ERPNext builds its totals.
  The Journal always lists the opening document of the period, because it is
  part of the daybook; "show opening entries" only affects the balance books.
- **Balance indicator.** Balance books add a `تشخیص` column next to the signed
  balance: `بد` debit, `بس` credit, `--` zero.
- **Conditional columns.** Party type/party appear only when returned rows carry a
  party; `شماره سند منبع` (the original accounting-system voucher number from
  an import) appears only when imported Journal Entries are present.
- **Journal** rejects Account, Tafsili and Categorize-by filters instead of
  silently switching to another book. "Categorize by Account" is not offered
  for Moein (ERPNext rejects it for a posting account). "Categorize by Voucher"
  keeps ERPNext's per-voucher balance.
- **Opening, closing and account-closing documents.** Every ledger book and the
  Statement of Financial Position can leave each kind out («نادیده گرفتن اسناد
  افتتاحیه / اختتامیه / بستن حساب‌ها»; unchecked means included, as before). The
  kinds come from `accounting/document_kinds.py`: opening is ERPNext's own
  `is_opening` / `Opening Entry`; account closing is the new Journal Entry type
  `Account Closing Entry` or ERPNext's Period Closing Voucher; closing (اختتامیه)
  is the new type `Closing Entry`. ERPNext copies the type onto every GL row
  (`voucher_subtype`), so no GL change is needed. The two types are added to the
  Journal Entry type list on every migrate (rebuilt from ERPNext's own list).
  The Statement leaves out اختتامیه by default, because that document zeroes the
  permanent accounts on the last day of the year; with it included a year-end
  statement is empty and says why. Documents created before these types existed
  are reclassified by a patch from the importer's source kinds, and
  `reclassify_journal_entry` does it for single documents.
- **Column editor.** The checkboxes that only showed or hid columns are gone. A pencil
  icon in the table's header corner (and "ویرایش ستون‌ها" in the report menu) opens a
  dialog listing every column the current book allows, to tick, search and reorder
  (drag, or the arrow buttons). The choice is saved per user and per book in User
  Settings and applied on the server, so print, PDF and exports match the table.
  `columns.py` holds each book's catalog: *mandatory* columns (the bare minimum) can
  never be hidden, the others are shown by default, shown only when rows have a value
  (party, source number, cancelled status) or hidden (project, cost center, dimensions,
  transaction currency, voucher difference). Total, opening and closing labels sit in
  the first mandatory text column: the account title in the Journal, the description
  in the other books. One account per report (Moein, Kol) means its account columns
  are optional and hidden by default.
- **Journal columns.** The Kol (code, title) is available before the Moein (code, title) but hidden by default.
  With "show cancelled entries" a `وضعیت` column marks each line of a cancelled
  voucher: `ابطال‌شده` for the original and `برگشت ابطال` for the reversal ERPNext
  wrote (identified by its fixed "On cancellation of" remark). ERPNext merges
  similar lines in a reversal, so the two kinds may differ in number, and
  totals then include both and say so. `اختلاف سند` is shown only on request.
- **Journal filters.** Account (a Kol includes its Moein), description search
  (literal text), recorded by (GL owner) and a line-amount range apply to lines,
  so voucher totals are labelled as covering displayed lines. Fiscal year only
  fills the two dates, offering global years and those listing the company.
  The other books refuse the Journal-only filters.
- Accounts Settings `general_ledger_remarks_length` limits remarks in all views.
- Not covered: print format for a certified legal book, and a counter-account
  (`against`) column.

Read-only checks in `test_ledgers.py` reconcile displayed GL IDs and totals
against direct ledger queries, compare account mode with upstream ERPNext
General Ledger, exercise account/Tafsili intersection, and verify the installed
report and client script. They also reject cross-company account/Tafsili
filters and check Kol's optional currency and dimension columns. Full-period
reconciliation and a larger-volume daybook benchmark are available separately.
Tests use the approved sample company and imported postings; no voucher is
modified by them. A distinct company-restricted user and certified legal-book
print/export process still require acceptance testing before production sign-off.
