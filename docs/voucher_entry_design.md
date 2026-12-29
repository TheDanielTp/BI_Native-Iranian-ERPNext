# Voucher entry aids (HK-A18)

Built 2026-12-28, the owner's go-ahead of the same day; live since 2026-12-29. Part of roadmap track T3 (fast voucher entry). Code: `rahparvaz/voucher_entry/`
(server), `public/js/voucher_entry.js` (form), `tafsili/sheet.py` (the Excel parser shared with the opening balances).

One rule holds for all of them: **an aid only fills the form.** No server call here saves anything, and what an aid filled is
completed and checked when the voucher is saved, like what a person types. So no aid has its own copy of an accounting rule.

## 1. The aids

| Aid | Where | What it does |
|---|---|---|
| Balancing amount | «تراز کردن» under both tables, F8, and ERPNext's own difference button | Puts the amount that balances the table on one row |
| Balance panel | Under the table, for the row in hand | The account; with the row's party; with each of its Tafsili accounts; all together. Columns: without this voucher, this voucher, with it |
| Standard descriptions | A table on Account; a list while the row's description is typed | The description of the row above, then the account's own texts, then its groups' |
| Copy a voucher | «کپی سند» on a saved voucher | A new unsaved voucher on a chosen date, with or without the amounts, or with debit and credit swapped |
| Rows from another voucher | «ردیف‌ها» menu | Pick rows of another voucher of the company |
| Rows from Excel, and to Excel | «ردیف‌ها» menu | The file is checked first; every problem is named with its row, and rows are added only when there is none |
| Swap | «ردیف‌ها» menu | Debit and credit of the ticked rows change places |

The row's description («شرح») is now a column of both tables. A person who saved their own column layout adds it with
"Configure Columns".

## 2. Choices

1. **Which row takes the balancing amount.** One ticked row, whatever it holds; else the last row without an amount; else a new
   row. An amount a person typed is never changed on a row they did not tick. With two rows ticked, nothing happens.
2. **The new balancing row has no account.** ERPNext repeats the last party's account on a new row. Together with the balancing
   amount that gives a voucher with the same party on both sides, ready to save. The person chooses the account.
3. **Foreign-currency rows are entered by hand**, both for the balancing amount and in the sheet: they need their own amount and
   rate. Copying a voucher keeps the rates of its rows.
4. **The panel leaves the voucher itself out of the ledger balance** and adds the rows on the screen, so it is right for a new
   voucher, a draft and a submitted one. Income and expense accounts count from the start of the fiscal year. Memorandum accounts
   are read from the memorandum ledger. It shows only to people who may read the ledger.
5. **A balance against the account's nature is marked in the panel**, on the line where the nature is controlled. It is a sign,
   not a rule: HK-A3's check decides when the voucher is submitted. The same goes for an account that takes nothing entered by
   hand: the panel names what it takes (HK-A6, `docs/posting_sources_design.md`).
6. **Standard descriptions are suggestions**, kept on accounts so that each company has its own. A group's texts reach every
   account below it. A company made from another company's chart gets them too.
7. **A copy keeps descriptions, Tafsili accounts, parties, cost centers and projects.** It leaves out what ties the original to
   other documents: references, cheques, the bill, the reversal, the import marks. A voucher only a process makes (depreciation,
   exchange revaluation, deferred amounts) is copied as an ordinary one.
8. **The Excel file is not kept.** It is read from the request, within the site's file size limit.

## 3. Faults found on the way, fixed here

- **An imported voucher could not be amended or duplicated.** Every imported voucher carries a unique import fingerprint; the copy
  took it along and was refused. A reversal carried the other import marks. The marks are no longer copied. An amendment keeps the
  source voucher's number and year, which tell where it came from, and loses only the fingerprint.
- **Duplicating a row of an unbalanced voucher gave the copy both a debit and a credit**: ERPNext added the difference to the
  copied amount. The copy keeps its original's amounts, without the cheque and the import mark.
- **Persian digits in the Excel sheets**, the opening balances' too: a description's «۱۲» came back as "12", and a party named with
  Persian digits was not found. Descriptions stay as written; names are looked up as written, then with Latin digits.
- **Frappe's Duplicate drops the rows' descriptions and the voucher's remark.** «کپی سند» keeps them; Duplicate is unchanged.

## 4. Tests

`voucher_entry.test_voucher_entry` on the site, and `tests/test_voucher_entry.cjs` for the form's rules. Checked in the browser in
Persian on hk-test.

## 5. Left for the rest of T3

Account typed by code in the grid, a key map for the whole grid, and the benchmark in rows per minute against the old system.
