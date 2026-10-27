# One-off data migrations

Scripts that moved two companies' history into this system. They are **not part of the app**: they
sit outside the `rahparvaz` package in a folder whose name is not importable, so no hook runs them and `bench execute`
can't reach them by accident. Each one was written for one company and has already been run.

| Script | Company | What it did | In git |
|---|---|---|---|
| `veresk_legacy_cleanup.py` | شرکت اندیشه راه ورسک | **Deletes** the company's documents, accounts and masters (and some legacy custom fields) before a re-import. `preview()` lists what `delete()` would remove. | yes |
| `fund_sql.py` | موسسه صندوق پس انداز کارکنان راه آهن | Imports fiscal years 1403-04 and 1404-05 from the Behandish SQL extract, one Journal Entry per source document. `delete_previous()` **deletes** the company's earlier import. | no, kept out on purpose |
| `extract_fund_sql.py` | the fund | Runs on the SQL Server host and writes the extract that `fund_sql.py` reads. | no, kept out on purpose |
| `veresk_statement_categories.py` | Veresk | Assigns ERPNext Account Categories to Veresk's balance-sheet accounts by Kol code. | no |

The scripts kept out of git are listed in `.gitignore`, so a `git add -A` can't commit them.

## Running one again

They are plain Python files that expect a connected Frappe site. Load one in a site console and call
its functions:

```
bench --site rahparvaz.localhost console
>>> exec(open("../apps/rahparvaz/data-migrations/veresk_legacy_cleanup.py").read())
>>> preview()
```

The deleting functions (`delete()`, `delete_previous()`) remove real data: take a backup first.
The generic import tools stay in the app: the Nosa XML importer (`rahparvaz/accounting_import/`)
and the Excel opening imports (`rahparvaz/tafsili/opening.py`, `rahparvaz/cheque/opening.py`).
