"""Checks for the memorandum ledger report and for the isolation of memorandum entries.

Part of ``rahparvaz.memorandum.test_memorandum.run_all``; every check is rolled back.
"""

import re
from pathlib import Path

import frappe
from frappe.utils import add_days, nowdate

from rahparvaz.memorandum.test_memorandum import _company, _expect_error, _isolated
from rahparvaz.memorandum.test_posting import _financial_accounts, _journal, _memo_pair
from rahparvaz.rah_parvaz.report.memorandum_ledger import memorandum_ledger
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.test_layers import _set_layers, _world


def _run(company, **filters):
	return memorandum_ledger.execute(
		frappe._dict({"company": company, "from_date": nowdate(), "to_date": nowdate(), **filters})
	)


def _post(company, memo, *, date=None, **extra):
	doc = _journal(company, memo=memo, **extra)
	if date:
		doc.posting_date = date
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc


@_isolated
def run_report_check():
	company = _company()
	guarantee, contra = _memo_pair(company, "report")
	yesterday = add_days(nowdate(), -1)
	# A Tafsili layer on the guarantee account, so a line can carry a Tafsili account.
	groups, leaves = _world(company)
	_set_layers(guarantee, {1: (0, [(groups["x"], rules.ALL, [])])})
	leaf = [leaves["n"]]

	_post(company, [(guarantee, 100, 0), (contra, 0, 100)], date=yesterday)
	today = _journal(company, memo=[(guarantee, 40, 0), (contra, 0, 40)])
	if leaf:
		today.memorandum_accounts[0].tafsili_1 = leaf[0]
	today.insert(ignore_permissions=True)
	today.submit()

	columns, rows = _run(company, account=guarantee)
	kinds = [row.get("ledger_row_type") for row in rows]
	assert kinds[0] == "opening" and rows[0]["balance"] == 100 and rows[0]["balance_side"] == "بد", rows[0]
	movement = [row for row in rows if row.get("voucher_no") == today.name]
	assert len(movement) == 1 and movement[0]["debit"] == 40 and movement[0]["balance"] == 140
	total = next(row for row in rows if row.get("ledger_row_type") == "account_total")
	assert (total["debit"], total["credit"]) == (40, 0)
	closing = next(row for row in rows if row.get("ledger_row_type") == "closing")
	assert closing["balance"] == 140 and closing["remarks"] == "مانده پایان دوره"
	assert "grand_total" not in kinds, "one account: no grand total"
	fieldnames = [column["fieldname"] for column in columns]
	assert ("tafsili_code_1" in fieldnames) == bool(leaf)

	# A group selects every account below it; two accounts get a grand total.
	group = frappe.db.get_value("Account", guarantee, "parent_account")
	_, rows = _run(company, account=group)
	grand = next(row for row in rows if row.get("ledger_row_type") == "grand_total")
	assert (grand["debit"], grand["credit"]) == (40, 40)
	assert len([row for row in rows if row.get("ledger_row_type") == "opening"]) == 2

	# The Tafsili filter keeps the lines that carry the leaf.
	if leaf:
		_, rows = _run(company, tafsili_leaf=leaf[0])
		assert [row["voucher_no"] for row in rows if row.get("voucher_no")] == [today.name]

	# Wider period: nothing before it, so the opening balance is zero and is not listed.
	_, rows = _run(company, from_date=yesterday, account=group)
	assert not any(row.get("ledger_row_type") == "opening" and row.get("balance") for row in rows)
	assert len([row for row in rows if row.get("voucher_no")]) == 4

	# Cancelled documents leave the report.
	today.cancel()
	_, rows = _run(company, account=guarantee)
	assert not [row for row in rows if row.get("voucher_no") == today.name]
	assert next(row for row in rows if row.get("ledger_row_type") == "closing")["balance"] == 100

	# Rejections.
	_expect_error(lambda: memorandum_ledger.execute({"company": company}), "required")
	_expect_error(lambda: _run(company, account=_financial_accounts(company)[0]), "not a memorandum account")


@_isolated
def run_document_kind_filters_check():
	company = _company()
	guarantee, contra = _memo_pair(company, "kinds")
	opening = _post(company, [(guarantee, 70, 0), (contra, 0, 70)], voucher_type="Opening Entry")
	regular = _post(company, [(guarantee, 5, 0), (contra, 0, 5)])

	_, rows = _run(company, account=guarantee)
	assert {row["voucher_no"] for row in rows if row.get("voucher_no")} == {opening.name, regular.name}
	_, rows = _run(company, account=guarantee, exclude_opening_documents=1)
	assert {row["voucher_no"] for row in rows if row.get("voucher_no")} == {regular.name}

	tomorrow = add_days(nowdate(), 1)
	_, rows = _run(company, account=guarantee, from_date=tomorrow, to_date=tomorrow)
	assert next(row for row in rows if row.get("ledger_row_type") == "opening")["balance"] == 75
	_, rows = _run(
		company, account=guarantee, from_date=tomorrow, to_date=tomorrow, exclude_opening_documents=1
	)
	assert next(row for row in rows if row.get("ledger_row_type") == "opening")["balance"] == 5


@_isolated
def run_isolation_check():
	"""Memorandum entries appear in the memorandum ledger and nowhere else."""
	from rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger import (
		execute as ledger,
	)
	from rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger import (
		get_group_account_options,
	)
	from rahparvaz.rah_parvaz.report.iranian_trial_balance.iranian_trial_balance import get_account_structure

	company = _company()
	guarantee, contra = _memo_pair(company, "isolation")
	filters = {"company": company, "from_date": nowdate(), "to_date": nowdate(), "ledger_type": "Journal"}
	before = ledger(dict(filters))
	_post(company, [(guarantee, 999, 0), (contra, 0, 999)])
	assert ledger(dict(filters)) == before, "the Journal does not show memorandum lines"

	flagged = set(frappe.get_all("Account", filters={"company": company, "is_memorandum": 1}, pluck="name"))
	assert guarantee in flagged
	assert not flagged & {row.name for row in get_account_structure(company).accounts}, (
		"trial balance structure"
	)
	assert not flagged & {row["value"] for row in get_group_account_options(company)}, "Kol picker"

	# Nothing but the memorandum package, its report and the importers reads the table.
	root = Path(frappe.get_app_path("rahparvaz"))
	# The Tafsili layer rules also need to know whether a memorandum account already has postings
	# (to protect a layer in use) and which doctypes get layer columns; no report is among them. The Tafsili
	# Correction changes the Tafsili cell of memorandum rows like those of the general ledger (it reads nothing for
	# a report). The voucher register numbers memorandum-only vouchers, so it reads which vouchers posted memorandum
	# rows, never their amounts.
	allowed = {
		"memorandum",
		"accounting_import",
		"rah_parvaz/doctype",
		"rah_parvaz/report/memorandum_ledger",
		"patches",
		"tafsili/layers.py",
		"tafsili/settings.py",
		"tafsili/test_layers.py",
		"tafsili/migration.py",
		"tafsili/test_entries.py",
		"tafsili/correction.py",
		"tafsili/test_correction.py",
		"register/core.py",
	}
	offenders = []
	for path in root.rglob("*.py"):
		relative = path.relative_to(root).as_posix()
		if any(relative.startswith(prefix) for prefix in allowed) or "__pycache__" in relative:
			continue
		if re.search(r"Memorandum Ledger Entry", path.read_text(encoding="utf-8")):
			offenders.append(relative)
	assert not offenders, f"Only the memorandum ledger may read the memorandum table: {offenders}"


CHECKS = (run_report_check, run_document_kind_filters_check, run_isolation_check)
