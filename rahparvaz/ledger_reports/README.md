# Iranian Accounting Ledger (development app)

One report, `Iranian Accounting Ledger` / `دفتر حسابداری ایرانی`, reads posted
`GL Entry` rows. A Journal Entry is only one possible source voucher; invoices,
payments and other transactions are included when they post to the ordinary
ledger. The separate memorandum/`انتظامی` ledger remains outside its scope.

The filters select the view without changing the underlying source of truth:

| Account filter | Tafsili leaf filter | View |
| --- | --- | --- |
| Empty | Empty | Daybook: chronological vouchers, their posting lines, voucher difference and optional voucher totals. |
| One Kol | Empty | Kol: one movement per voucher, aggregated from its direct Moein descendants, with a Kol opening/running/closing balance. |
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

Read-only checks in `test_ledgers.py` reconcile displayed GL IDs and totals
against direct ledger queries, compare account mode with upstream ERPNext
General Ledger, exercise account/Tafsili intersection, and verify the installed
report and client script. They also reject cross-company account/Tafsili
filters and check Kol's optional currency and dimension columns. Full-period
reconciliation and a larger-volume daybook benchmark are available separately.
Tests use the approved sample company and imported postings; no voucher is
modified by them. A distinct company-restricted user and certified legal-book
print/export process still require acceptance testing before production sign-off.
