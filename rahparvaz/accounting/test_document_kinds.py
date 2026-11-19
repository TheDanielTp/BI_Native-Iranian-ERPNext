"""Checks for opening, closing and account-closing documents (bench execute ... run_all).

They use whatever companies and documents the site has, never fixed names or dates;
a check that needs a kind of document the site lacks reports that it was skipped.
"""

import json
from collections import Counter
from decimal import Decimal

import frappe
from frappe.utils import getdate

from rahparvaz.accounting import document_kinds as dk
from rahparvaz.accounting import statement_hooks
from rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger import (
	execute as accounting_ledger,
)
from rahparvaz.setup.property_setters import ensure_voucher_types

STATEMENT = "Iranian Statement of Financial Position"


def _amount(value):
	return Decimal(str(value or 0))


def _companies_with(kinds):
	"""Companies whose live GL contains rows of every given kind."""
	rows = frappe.db.sql(
		"""select company, is_opening, voucher_type, voucher_subtype from `tabGL Entry`
		where is_cancelled = 0 group by company, is_opening, voucher_type, voucher_subtype""",
		as_dict=True,
	)
	present = {}
	for row in rows:
		kind = dk.entry_kind(row)
		if kind:
			present.setdefault(row.company, set()).add(kind)
	return [company for company, found in present.items() if set(kinds) <= found]


def _company_with(kinds):
	return next(iter(_companies_with(kinds)), None)


def check_voucher_types():
	assert ensure_voucher_types() is False  # already in place, and stays so
	options = (frappe.get_meta("Journal Entry").get_field("voucher_type").options or "").split("\n")
	assert {dk.OPENING_ENTRY, dk.CLOSING_ENTRY, dk.ACCOUNT_CLOSING_ENTRY} <= set(options)
	with open(
		frappe.get_app_path("erpnext", "accounts", "doctype", "journal_entry", "journal_entry.json"),
		encoding="utf-8",
	) as handle:
		erpnext_options = next(f for f in json.load(handle)["fields"] if f["fieldname"] == "voucher_type")[
			"options"
		].split("\n")
	assert set(erpnext_options) <= set(options), "ERPNext's own types must all remain"
	# ERPNext itself copies the type onto every GL row of the voucher.
	for voucher_type in (dk.CLOSING_ENTRY, dk.ACCOUNT_CLOSING_ENTRY, dk.OPENING_ENTRY):
		doc = frappe.new_doc("Journal Entry")
		doc.voucher_type = voucher_type
		assert doc.get_voucher_subtype() == voucher_type
	return {"types": len(options)}


def check_importer_mapping():
	from rahparvaz.accounting_import.source_kinds import (
		FUND_SQL_SOURCE_KINDS,
		VERESK_SOURCE_KINDS,
		voucher_type_for,
	)
	from rahparvaz.accounting_import.vouchers import voucher_type_for_source_kind

	assert [voucher_type_for_source_kind(kind) for kind in ("1", "2", "3", "0", None)] == [
		dk.OPENING_ENTRY,
		dk.CLOSING_ENTRY,
		dk.ACCOUNT_CLOSING_ENTRY,
		"Journal Entry",
		"Journal Entry",
	]
	assert [
		voucher_type_for(FUND_SQL_SOURCE_KINDS, kind)
		for kind in ("Opening", "Closing", "Account Closing", "Regular", None)
	] == [dk.OPENING_ENTRY, dk.CLOSING_ENTRY, dk.ACCOUNT_CLOSING_ENTRY, "Journal Entry", "Journal Entry"]
	# The patch and the importers read the same mappings.
	assert set(VERESK_SOURCE_KINDS.values()) <= set(dk.KIND_VOUCHER_TYPES)
	assert set(FUND_SQL_SOURCE_KINDS.values()) <= set(dk.KIND_VOUCHER_TYPES)
	return {"mapped": True}


def check_classifier():
	"""The SQL and Python classifiers agree on every GL row, and the kinds partition them."""
	rows = frappe.db.sql(
		"""select is_opening, voucher_type, voucher_subtype, count(*) n from `tabGL Entry`
		where is_cancelled = 0 group by is_opening, voucher_type, voucher_subtype""",
		as_dict=True,
	)
	by_kind = Counter()
	for row in rows:
		by_kind[dk.entry_kind(row)] += row.n
	total = sum(by_kind.values())
	assert total == frappe.db.count("GL Entry", {"is_cancelled": 0})
	for kind in dk.KINDS:
		kept = frappe.db.sql(
			f"select count(*) from `tabGL Entry` where is_cancelled = 0 {dk.exclusion_sql({kind})}"
		)[0][0]
		assert kept == total - by_kind[kind], kind
	none_left = frappe.db.sql(
		f"select count(*) from `tabGL Entry` where is_cancelled = 0 {dk.exclusion_sql(set(dk.KINDS))}"
	)[0][0]
	assert none_left == by_kind[None]
	assert dk.entry_kind({"voucher_type": dk.PERIOD_CLOSING_VOUCHER}) == "account_closing"
	assert dk.excluded_kinds({"exclude_closing_documents": 1, "exclude_opening_documents": 0}) == {"closing"}
	assert dk.excluded_kinds({}) == set()
	return {"total": total, "kinds": {str(k): v for k, v in by_kind.items()}}


def check_reclassify():
	"""Changing a document's kind updates the voucher and its GL rows, and can be undone."""
	name = frappe.db.get_value("Journal Entry", {"docstatus": 1, "voucher_type": "Journal Entry"}, "name")
	if not name:
		return {"skipped": "no ordinary Journal Entry"}
	frappe.db.savepoint("kinds_reclassify")
	try:
		for kind, expected in (
			("closing", dk.CLOSING_ENTRY),
			("account_closing", dk.ACCOUNT_CLOSING_ENTRY),
			("opening", dk.OPENING_ENTRY),
			("regular", "Journal Entry"),
		):
			assert dk.reclassify_journal_entry(name, kind, comment=False) is True
			assert frappe.db.get_value("Journal Entry", name, "voucher_type") == expected
			subtypes = set(
				frappe.get_all(
					"GL Entry",
					filters={"voucher_type": "Journal Entry", "voucher_no": name},
					pluck="voucher_subtype",
				)
			)
			assert subtypes == {expected}, (kind, subtypes)
			opening = set(
				frappe.get_all(
					"GL Entry",
					filters={"voucher_type": "Journal Entry", "voucher_no": name},
					pluck="is_opening",
				)
			)
			assert opening == {"Yes" if kind == "opening" else "No"}
			assert dk.reclassify_journal_entry(name, kind, comment=False) is False  # nothing to do
		try:
			dk.reclassify_journal_entry(name, "nonsense")
		except frappe.ValidationError:
			pass
		else:
			raise AssertionError("An unknown kind was accepted")
	finally:
		frappe.db.rollback(save_point="kinds_reclassify")
	return {"journal_entry": name}


def check_ledger_exclusion():
	"""Every ledger book leaves out exactly the documents of the excluded kinds."""
	company = _company_with(["closing"]) or _company_with(["account_closing"]) or _company_with(["opening"])
	if not company:
		return {"skipped": "no opening or closing documents"}
	first, last = frappe.db.sql(
		"select min(posting_date), max(posting_date) from `tabGL Entry` where company = %s and is_cancelled = 0",
		company,
	)[0]
	base = {
		"company": company,
		"from_date": str(first),
		"to_date": str(last),
		"include_default_book_entries": 1,
	}
	rows = frappe.db.sql(
		"""select name, is_opening, voucher_type, voucher_subtype from `tabGL Entry`
		where company = %s and is_cancelled = 0 and (finance_book is null or finance_book = '')""",
		company,
		as_dict=True,
	)
	checked = []
	for excluded in (
		{"closing"},
		{"account_closing"},
		{"opening"},
		{"closing", "account_closing"},
		set(dk.KINDS),
	):
		flags = {dk.EXCLUDE_FILTERS[kind]: 1 for kind in excluded}
		expected = {row.name for row in rows if dk.entry_kind(row) not in excluded}
		if not expected or expected == {row.name for row in rows}:
			continue  # this site has none of that kind: nothing to prove
		journal = accounting_ledger({**base, **flags, "ledger_type": "Journal"})[1]
		assert {r["gl_entry"] for r in journal if r.get("gl_entry")} == expected, excluded
		checked.append(sorted(excluded))
		# Balance books: the closing balance is the net of what was left in.
		account = frappe.db.get_value("GL Entry", {"company": company, "is_cancelled": 0}, "account")
		net = sum(
			(
				_amount(r.debit) - _amount(r.credit)
				for r in frappe.get_all(
					"GL Entry",
					filters={"name": ("in", list(expected)), "account": account},
					fields=["debit", "credit"],
					limit_page_length=0,
				)
			),
			Decimal(0),
		)
		moein = accounting_ledger({**base, **flags, "ledger_type": "Moein", "account": [account]})[1]
		closing = next(r for r in moein if r.get("ledger_row_type") == "closing")
		assert _amount(closing["balance"]) == net, (excluded, closing["balance"], net)
	return {"company": company, "combinations": checked}


def _expected_roots(company, through_date, excluded):
	"""Direct SQL net (debit - credit) per root type for the statement's accounts.

	A left-out closing document still counts from the company's next opening document on
	(``document_kinds.defers_closing``), so only the closing documents of the open year stay out.
	"""
	rows = frappe.db.sql(
		f"""select a.root_type, coalesce(sum(g.debit - g.credit), 0) net
		from `tabGL Entry` g inner join `tabAccount` a on a.name = g.account
		where g.company = %s and g.is_cancelled = 0 and g.posting_date <= %s
			and (g.finance_book is null or g.finance_book = '')
			{dk.exclusion_sql(excluded, prefix="g.")}
		group by a.root_type""",
		(company, through_date),
		as_dict=True,
	)
	roots = {row.root_type: _amount(row.net) for row in rows}
	if not dk.defers_closing(excluded):
		return roots
	closing = frappe.db.sql(
		f"""select a.root_type, g.posting_date, coalesce(sum(g.debit - g.credit), 0) net
		from `tabGL Entry` g inner join `tabAccount` a on a.name = g.account
		where g.company = %s and g.is_cancelled = 0 and g.posting_date <= %s
			and (g.finance_book is null or g.finance_book = '') and g.voucher_subtype = %s
			{dk.exclusion_sql(set(excluded) - {"closing"}, prefix="g.")}
		group by a.root_type, g.posting_date""",
		(company, through_date, dk.CLOSING_ENTRY),
		as_dict=True,
	)
	for row in closing:
		effective = dk.reopening_date(company, row.posting_date)
		if effective and effective <= getdate(through_date):
			roots[row.root_type] = roots.get(row.root_type, 0) + _amount(row.net)
	return roots


def check_statement_exclusion():
	"""A year-end statement shows balances once the closing documents are left out."""
	from erpnext.accounts.utils import get_fiscal_year
	from frappe.utils import flt

	companies = _companies_with(["closing"])
	if not companies:
		return {"skipped": "no closing documents"}
	return {company: _check_statement_exclusion(company) for company in companies}


def _check_statement_exclusion(company):
	from erpnext.accounts.utils import get_fiscal_year

	year_end = frappe.db.sql(
		"""select max(posting_date) from `tabGL Entry` where company = %s and is_cancelled = 0
		and voucher_subtype = %s""",
		(company, dk.CLOSING_ENTRY),
	)[0][0]
	year_start = get_fiscal_year(year_end, company=company)[1]
	report = frappe.get_doc("Report", STATEMENT)
	base = frappe._dict(
		company=company,
		filter_based_on="Date Range",
		period_start_date=str(year_start),
		period_end_date=str(year_end),
		periodicity="Yearly",
		accumulated_values=1,
		include_default_book_entries=1,
		selected_view="Report",
	)

	def run(**flags):
		result = report.execute_script_report(frappe._dict(base, **flags))
		columns, rows, message = result[0], result[1], result[2]
		# A fiscal year that does not follow the Jalali year spans several columns;
		# the last one is the balance at the end date.
		key = [
			c["fieldname"] for c in columns if c.get("fieldtype") == "Currency" and c["fieldname"] != "total"
		][-1]
		totals = {r["account_title"]: _amount(r.get(key)) for r in rows if r.get("statement_total")}
		return rows, message, totals, key

	# Nothing excluded: the closing document has zeroed every account at the end date. When
	# that leaves the whole table empty, the report says why.
	rows, message, totals, key = run()
	assert all(abs(_amount(r.get(key))) < Decimal("0.01") for r in rows if r.get("statement_account"))
	assert all(value == 0 for value in totals.values())
	if not any(r.get("statement_account") for r in rows):
		assert message and "اختتامیه" in message

	# Closing documents excluded (the report's default): real balances that add up.
	for excluded in ({"closing"}, {"closing", "account_closing"}):
		flags = {dk.EXCLUDE_FILTERS[kind]: 1 for kind in excluded}
		rows, message, totals, key = run(**flags)
		roots = _expected_roots(company, year_end, excluded)
		assert any(r.get("statement_account") for r in rows), excluded
		assert totals["مجموع دارایی‌ها"] == roots.get("Asset", 0), excluded
		assert totals["مجموع بدهی‌ها"] == -roots.get("Liability", 0), excluded
		assert totals["مجموع بدهی‌ها و حقوق مالکانه"] == totals["مجموع دارایی‌ها"], excluded
		# Whatever income and expense remain open appear as the provisional result
		# (or as prior years' unclosed result), credit-positive.
		open_result = roots.get("Income", Decimal(0)) + roots.get("Expense", Decimal(0))
		shown = totals.get("سود (زیان) دوره", Decimal(0)) + totals.get(
			"سود (زیان) سنوات قبل بسته‌نشده", Decimal(0)
		)
		assert abs(shown + open_result) < Decimal("0.01"), (excluded, shown, open_result)
		assert not any(not r.get("account_title") for r in rows if r.get("statement_total")), (
			"nameless total row"
		)
	return {"year_end": str(year_end)}


def check_statement_hook_scope():
	"""The wrapper of ERPNext's query function acts only inside the excluding block."""
	from erpnext.accounts.report import financial_statements

	from rahparvaz.localization.standard_reports import execute_balance_sheet

	company = _company_with(["closing"]) or frappe.db.get_value("GL Entry", {"is_cancelled": 0}, "company")
	filters = frappe._dict(
		company=company,
		filter_based_on="Date Range",
		period_start_date=str(
			frappe.db.sql("select min(posting_date) from `tabGL Entry` where company=%s", company)[0][0]
		),
		period_end_date=str(
			frappe.db.sql("select max(posting_date) from `tabGL Entry` where company=%s", company)[0][0]
		),
		periodicity="Yearly",
		accumulated_values=1,
		include_default_book_entries=1,
		selected_view="Report",
	)
	before = execute_balance_sheet(filters.copy())[1]
	execute_balance_sheet(frappe._dict(filters, exclude_closing_documents=1, exclude_opening_documents=1))
	assert frappe.flags.get(dk._FLAG) is None
	assert execute_balance_sheet(filters.copy())[1] == before
	assert statement_hooks.is_installed(financial_statements, "apply_additional_conditions")
	# Installing twice must not stack wrappers.
	function = financial_statements.apply_additional_conditions
	statement_hooks.install()
	assert financial_statements.apply_additional_conditions is function
	return {"scoped": True}


def check_template_statement():
	"""The Financial Report Template path honours the same options."""
	companies = _companies_with(["closing"])
	if not companies or not frappe.db.exists("Financial Report Template", "Standard Balance Sheet (IFRS)"):
		return {"skipped": "no closing documents or template"}
	from erpnext.accounts.utils import get_fiscal_year

	report = frappe.get_doc("Report", STATEMENT)

	def magnitude(company, **flags):
		year_end = frappe.db.sql(
			"select max(posting_date) from `tabGL Entry` where company = %s and voucher_subtype = %s",
			(company, dk.CLOSING_ENTRY),
		)[0][0]
		filters = frappe._dict(
			company=company,
			filter_based_on="Date Range",
			period_start_date=str(get_fiscal_year(year_end, company=company)[1]),
			period_end_date=str(year_end),
			periodicity="Yearly",
			accumulated_values=1,
			include_default_book_entries=1,
			report_template="Standard Balance Sheet (IFRS)",
			selected_view="Report",
			**flags,
		)
		result = report.execute_script_report(filters)
		return sum(
			abs(value)
			for row in result[1]
			if row
			for key, value in row.items()
			if isinstance(value, (int, float)) and key.startswith(("j", "fy", "m", "q", "h"))
		)

	# A test company's chart need not feed the template, and a year that crosses Nowruz also has a column before the
	# closing: one company must show nothing after its closing and the balances without it.
	shown = [
		company
		for company in companies
		if not magnitude(company) and magnitude(company, exclude_closing_documents=1)
	]
	assert shown, "excluding the closing documents shows the closed balances"
	return {"company": shown[0]}


def check_patch_is_idempotent():
	from rahparvaz.patches.v1_0 import reclassify_imported_documents

	before = frappe.db.sql("select voucher_subtype, count(*) from `tabGL Entry` group by 1")
	reclassify_imported_documents.execute()
	assert frappe.db.sql("select voucher_subtype, count(*) from `tabGL Entry` group by 1") == before
	return {"stable": True}


def test_flow_excluded_kinds():
	"""Flow statements leave every kind out unless it is explicitly included."""
	assert dk.flow_excluded_kinds({}) == set(dk.KINDS)
	assert dk.flow_excluded_kinds(None) == set(dk.KINDS)
	assert dk.flow_excluded_kinds({"include_account_closing_documents": 1}) == {"opening", "closing"}
	assert dk.flow_excluded_kinds({"include_account_closing_documents": "0"}) == set(dk.KINDS)
	assert dk.flow_excluded_kinds({f"include_{kind}_documents": 1 for kind in dk.KINDS}) == set()
	# The balance-sheet convention is unchanged: absent means included.
	assert dk.excluded_kinds({}) == set()


def run_all():
	test_flow_excluded_kinds()
	return {
		"voucher_types": check_voucher_types(),
		"importer_mapping": check_importer_mapping(),
		"classifier": check_classifier(),
		"reclassify": check_reclassify(),
		"ledger_exclusion": check_ledger_exclusion(),
		"statement_exclusion": check_statement_exclusion(),
		"statement_hook_scope": check_statement_hook_scope(),
		"template_statement": check_template_statement(),
		"patch_idempotent": check_patch_is_idempotent(),
	}
