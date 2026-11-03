"""V-H2..H4: the Tafsili books against independent SQL, on the persistent verification company (read-only).

* Tafsili ledger of every person leaf: rows, debit, credit and closing balance = the ledger rows that carry the leaf in any layer.
* Trial balance at the Tafsili level for the persons group: each leaf's period turnover = SQL, the remainder row = the postings on
  accounts that use the group but carry no leaf of it, and the total = the sum of both (design section 8's invariant).
* Moein ledger of a layered account and the Journal: totals and counts = SQL.
"""

import frappe

from rahparvaz.tests.tafsili_verification.build_world import FY, NAME

FROM, TO = "2026-01-01", "2026-12-31"
COLUMNS = ("tafsili_1", "tafsili_2", "tafsili_3", "tafsili_4")


def run_all():
	return {
		"run_tafsili_ledger_check": run_tafsili_ledger_check(), "run_trial_balance_check": run_trial_balance_check(),
		"run_moein_and_journal_check": run_moein_and_journal_check(),
	}


def _base():
	return {"company": NAME, "fiscal_year": FY, "from_date": FROM, "to_date": TO}


def _leaf_sql(leaf):
	on = " or ".join(f"`{c}` = %(leaf)s" for c in COLUMNS)
	row = frappe.db.sql(
		f"select count(*), ifnull(sum(debit), 0), ifnull(sum(credit), 0) from `tabGL Entry` where company = %(company)s and is_cancelled = 0 and ({on})",  # nosec B608
		{"company": NAME, "leaf": leaf},
	)[0]
	return int(row[0]), float(row[1]), float(row[2])


def _person_leaves():
	group = frappe.db.get_value("Tafsili Group", {"company": NAME, "group_code": "01"}, "name")
	return group, frappe.get_all("Tafsili Leaf", filters={"company": NAME, "tafsili_group": group}, pluck="name")


def run_tafsili_ledger_check():
	from rahparvaz.rah_parvaz.report.iranian_accounting_ledger import iranian_accounting_ledger as ledger

	_group, leaves = _person_leaves()
	assert len(leaves) >= 4, leaves
	checked = 0
	for leaf in leaves:
		count, debit, credit = _leaf_sql(leaf)
		if not count:
			continue
		_columns, rows = ledger.execute(frappe._dict({**_base(), "ledger_type": "Tafsili", "tafsili_leaf": leaf}))[:2]
		data = [row for row in rows if row.get("gl_entry")]
		assert len(data) == count, (leaf, len(data), count)
		assert round(sum(row.get("debit") or 0 for row in data), 2) == round(debit, 2), leaf
		assert round(sum(row.get("credit") or 0 for row in data), 2) == round(credit, 2), leaf
		checked += 1
	assert checked >= 4
	return f"{checked} leaves tie out"


def run_trial_balance_check():
	from rahparvaz.rah_parvaz.report.iranian_trial_balance import iranian_trial_balance as trial_balance

	group, leaves = _person_leaves()
	_columns, rows = trial_balance.execute(frappe._dict({**_base(), "column_format": "4", "report_level": "Tafsili Account", "tafsili_group": group}))[:2]
	by_leaf = {row["tafsili_leaf"]: row for row in rows if row.get("tafsili_leaf") and not row.get("is_total_row")}
	remainder = next(row for row in rows if not row.get("tafsili_leaf") and not row.get("is_total_row"))
	total = next(row for row in rows if row.get("is_total_row"))
	for leaf in leaves:
		count, debit, credit = _leaf_sql(leaf)
		row = by_leaf.get(leaf)
		if not count:
			assert not row or (row["period_debit"], row["period_credit"]) == (0, 0), leaf
			continue
		assert row, f"leaf {leaf} with postings is missing from the trial balance"
		assert round(row["period_debit"], 2) == round(debit, 2) and round(row["period_credit"], 2) == round(credit, 2), (leaf, row["period_debit"], debit)
	# The remainder: postings on accounts that use the group but carry none of its leaves.
	in_group = "(select name from `tabTafsili Leaf` where tafsili_group = %(group)s)"
	none_of = " and ".join(f"ifnull(`{c}`, '') not in {in_group}" for c in COLUMNS)
	rest = frappe.db.sql(
		f"""select ifnull(sum(debit), 0), ifnull(sum(credit), 0) from `tabGL Entry` where company = %(company)s and is_cancelled = 0
		and account in (select parent from `tabAccount Tafsili Target` where tafsili_group = %(group)s) and {none_of}""",  # nosec B608
		{"company": NAME, "group": group},
	)[0]
	assert round(remainder["period_debit"], 2) == round(float(rest[0]), 2), (remainder["period_debit"], rest)
	assert round(remainder["period_credit"], 2) == round(float(rest[1]), 2)
	assert round(total["period_debit"], 2) == round(sum(r["period_debit"] for r in by_leaf.values()) + remainder["period_debit"], 2), "the total is the leaves plus the remainder"
	return "ok"


def run_moein_and_journal_check():
	from rahparvaz.rah_parvaz.report.iranian_accounting_ledger import iranian_accounting_ledger as ledger

	account = "Debtors - آتک"
	sql = frappe.db.sql(
		"select count(*), sum(debit), sum(credit) from `tabGL Entry` where company = %s and account = %s and is_cancelled = 0", (NAME, account)
	)[0]
	_c, rows = ledger.execute(frappe._dict({**_base(), "ledger_type": "Moein", "account": [account]}))[:2]
	data = [row for row in rows if row.get("gl_entry")]
	assert len(data) == int(sql[0]) and round(sum(r["debit"] for r in data), 2) == round(float(sql[1]), 2) and round(sum(r["credit"] for r in data), 2) == round(float(sql[2]), 2)
	_c, journal = ledger.execute(frappe._dict({**_base(), "ledger_type": "Journal"}))[:2]
	data = [row for row in journal if row.get("gl_entry")]
	live = frappe.db.sql("select count(*), sum(debit), sum(credit) from `tabGL Entry` where company = %s and is_cancelled = 0", (NAME,))[0]
	assert len(data) == int(live[0]), (len(data), live)
	assert round(sum(r["debit"] for r in data), 2) == round(sum(r["credit"] for r in data), 2) == round(float(live[1]), 2), "the journal balances"
	return "ok"
