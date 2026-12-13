"""The legal books (دفاتر قانونی, HK-A7 in docs/hamkaran_gap_analysis.md): the journal (روزنامه) and the general ledger (کل) of
a period, built from locked vouchers only and fixed once submitted, so a reprint gives the same pages.

A **Legal Books Run** reads the voucher register: every live voucher of the period must be Permanent or Final (make the period
permanent first). Its ledger rows are summed per Kol account (the parent of each Moein, as the Iranian Trial Balance does) into
summary entries, one per day or one per voucher in the register's order. Memorandum (انتظامی) accounts never reach the GL, so
they are not in the books (the owner's decision, 2026-12-13). Each Kol account's ledger starts on a new page with its opening
balance; every page of both books carries its totals forward. Entry and page numbers continue the previous run of the year.
"""
