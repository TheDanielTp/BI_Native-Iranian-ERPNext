"""Read-only, GL-based reconciliation of the Iranian financial-position report.

The expected balances below are built directly from posted GL Entry rows and
Account parent links. They do not call ERPNext's financial-statement calculation
functions or reuse the report's account balances.
"""

from collections import defaultdict
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from erpnext.accounts.utils import get_fiscal_year
from frappe.utils import getdate

from rahparvaz.localization.calendar import from_jalali, get_jalali_period_list, to_jalali

REPORT = "Iranian Statement of Financial Position"
BALANCE_SHEET_ROOTS = ("Asset", "Liability", "Equity")
ROOT_LABELS = {
	"Asset": ("مجموع دارایی‌ها", "دارایی‌ها"),
	"Liability": ("مجموع بدهی‌ها", "بدهی‌ها"),
	"Equity": ("مجموع حقوق مالکانه", "حقوق مالکانه"),
}
RIAL = Decimal("1")


def _rial(value):
	return Decimal(str(value or 0)).quantize(RIAL, rounding=ROUND_HALF_UP)


def _accounts(company):
	return {
		row.name: row
		for row in frappe.get_all(
			"Account",
			filters={"company": company},
			fields=["name", "parent_account", "root_type", "is_group"],
			limit_page_length=0,
		)
	}


def _posted_gl(company, through_date):
	"""Read ordinary and default-book postings without Account Closing Balance."""
	default_book = frappe.db.get_value("Company", company, "default_finance_book") or ""
	books = sorted({"", default_book})
	book_placeholders = ", ".join(["%s"] * len(books))
	return frappe.db.sql(
		f"""select gl.account, gl.posting_date, sum(gl.debit - gl.credit) as net
			from `tabGL Entry` gl
			where gl.company = %s and gl.is_cancelled = 0
				and gl.posting_date <= %s
				and coalesce(gl.finance_book, '') in ({book_placeholders})
			group by gl.account, gl.posting_date""",
		(company, through_date, *books),
		as_dict=True,
	)


def _expected_balances(accounts, entries, from_date, to_date):
	"""Calculate every ancestor independently from the posted leaf accounts."""
	from_date = getdate(from_date) if from_date else None
	by_account = defaultdict(Decimal)
	by_root = defaultdict(Decimal)
	for entry in entries:
		if entry.posting_date > to_date or (from_date and entry.posting_date < from_date):
			continue
		account = accounts.get(entry.account)
		assert account, f"GL account {entry.account} is missing from its company chart"
		assert not account.is_group, f"GL posting on group account {entry.account}"
		net = Decimal(str(entry.net or 0))
		by_root[account.root_type] += net
		ancestor = entry.account
		while ancestor:
			by_account[ancestor] += net
			ancestor = accounts[ancestor].parent_account
	return by_account, by_root


def _period_ends(jalali_year, end_date, periodicity):
	"""Expected calendar cutoffs, separate from the report's period builder."""
	step = {"Monthly": 1, "Quarterly": 3, "Half-Yearly": 6, "Yearly": 12}[periodicity]
	cutoffs = []
	for next_month in range(step + 1, 14, step):
		if next_month == 13:
			cutoff = from_jalali(jalali_year + 1, 1, 1) - timedelta(days=1)
		else:
			cutoff = from_jalali(jalali_year, next_month, 1) - timedelta(days=1)
		if cutoff >= end_date:
			cutoffs.append(end_date)
			break
		cutoffs.append(cutoff)
	return cutoffs


def _assert_same(label, actual, expected):
	assert _rial(actual) == _rial(expected), f"{label}: report={actual}, posted GL={expected}"


def _check_report(company, filters, expected_ends, entries, accounts):
	result = frappe.get_doc("Report", REPORT).execute_script_report(
		frappe._dict(filters.copy(), basis="Books")
	)
	columns, rows, _, chart, summary = result[:5]
	period_columns = [
		column
		for column in columns
		if column.get("fieldtype") == "Currency" and column.get("fieldname") != "total"
	]
	assert len(period_columns) == len(expected_ends), (
		f"{company} {filters.periodicity}: {len(period_columns)} report periods, "
		f"{len(expected_ends)} expected"
	)
	assert len(chart["data"]["labels"]) == len(expected_ends)
	assert chart["type"] == ("bar" if len(expected_ends) == 1 or not filters.accumulated_values else "line")
	by_title = {row.get("account_title"): row for row in rows if row.get("statement_total")}
	account_rows = [row for row in rows if row.get("statement_account")]
	chart_values = {item["name"]: item["values"] for item in chart["data"]["datasets"]}
	assert account_rows, f"No account rows for {company}"
	assert all(len(values) == len(expected_ends) for values in chart_values.values())
	for index, (column, cutoff) in enumerate(zip(period_columns, expected_ends, strict=False)):
		period_start = (
			None
			if filters.accumulated_values
			else (
				getdate(filters.period_start_date)
				if index == 0
				else expected_ends[index - 1] + timedelta(days=1)
			)
		)
		by_account, by_root = _expected_balances(accounts, entries, period_start, cutoff)
		key = column["fieldname"]
		for row in account_rows:
			account = accounts[row["account"]]
			factor = 1 if account.root_type == "Asset" else -1
			_assert_same(
				f"{company} {cutoff} account {row['account']}",
				row.get(key),
				factor * by_account[row["account"]],
			)
		for root in BALANCE_SHEET_ROOTS:
			total_label, chart_label = ROOT_LABELS[root]
			expected = by_root[root] * (1 if root == "Asset" else -1)
			if total_label in by_title:
				_assert_same(f"{company} {cutoff} {root} total", by_title[total_label].get(key), expected)
			else:
				_assert_same(f"{company} {cutoff} absent {root} total", 0, expected)
			_assert_same(
				f"{company} {cutoff} {root} chart",
				chart_values.get(chart_label, [0] * len(expected_ends))[index],
				expected,
			)
		asset = by_root["Asset"]
		liability = -by_root["Liability"]
		equity = -by_root["Equity"]
		profit = -(by_root["Income"] + by_root["Expense"])
		_assert_same(f"{company} {cutoff} accounting equation", asset, liability + equity + profit)
		reported_profit = sum(
			(
				Decimal(str(by_title[label].get(key) or 0))
				for label in ("سود (زیان) دوره", "سود (زیان) سنوات قبل بسته‌نشده")
				if label in by_title
			),
			Decimal(0),
		)
		_assert_same(f"{company} {cutoff} period and unclosed profit", reported_profit, profit)
		_assert_same(
			f"{company} {cutoff} final total", by_title["مجموع بدهی‌ها و حقوق مالکانه"].get(key), asset
		)
	if filters.accumulated_values:
		_, roots = _expected_balances(accounts, entries, None, expected_ends[-1])
		summary_by_label = {item["label"]: item["value"] for item in summary}
		for root, (total_label, _) in ROOT_LABELS.items():
			expected = roots[root] * (1 if root == "Asset" else -1)
			_assert_same(f"{company} {root} dashboard", summary_by_label[total_label], expected)
	return len(account_rows)


def check_live_ledger_reconciliation():
	"""Read-only site entry point: all populated companies and four Jalali periods."""
	companies = frappe.db.sql(
		"""select company, max(posting_date) as last_date
		from `tabGL Entry` where is_cancelled = 0 group by company""",
		as_dict=True,
	)
	assert companies, "No posted GL entries to reconcile"
	checks = []
	for item in companies:
		company, end_date = item.company, item.last_date
		jalali_year = to_jalali(end_date).year
		start_date = from_jalali(jalali_year, 1, 1)
		accounts = _accounts(company)
		entries = _posted_gl(company, end_date)
		assert any(start_date <= row.posting_date <= end_date for row in entries), company
		for periodicity in ("Monthly", "Quarterly", "Half-Yearly", "Yearly"):
			filters = frappe._dict(
				company=company,
				filter_based_on="Date Range",
				period_start_date=str(start_date),
				period_end_date=str(end_date),
				periodicity=periodicity,
				accumulated_values=1,
				include_default_book_entries=1,
				selected_view="Report",
				show_zero_values=1,
			)
			ends = _period_ends(jalali_year, end_date, periodicity)
			count = _check_report(company, filters, ends, entries, accounts)
			checks.append(
				{
					"company": company,
					"periodicity": periodicity,
					"basis": "Date Range",
					"periods": len(ends),
					"account_rows": count,
				}
			)
			if periodicity == "Monthly":
				filters.accumulated_values = 0
				_check_report(company, filters, ends, entries, accounts)
				checks.append(
					{
						"company": company,
						"periodicity": periodicity,
						"basis": "Period Movement",
						"periods": len(ends),
						"account_rows": count,
					}
				)
		fy_name, fy_start, fy_end = get_fiscal_year(end_date, company=company)
		for periodicity in ("Monthly", "Quarterly", "Half-Yearly", "Yearly"):
			filters = frappe._dict(
				company=company,
				filter_based_on="Fiscal Year",
				from_fiscal_year=fy_name,
				to_fiscal_year=fy_name,
				period_start_date=str(fy_start),
				period_end_date=str(fy_end),
				periodicity=periodicity,
				accumulated_values=1,
				include_default_book_entries=1,
				selected_view="Report",
				show_zero_values=1,
			)
			periods = get_jalali_period_list(
				fy_name,
				fy_name,
				str(fy_start),
				str(fy_end),
				"Fiscal Year",
				periodicity,
				company=company,
			)
			assert periods[0].from_date == fy_start
			assert periods[-1].to_date == fy_end
			ends = [period.to_date for period in periods]
			count = _check_report(company, filters, ends, entries, accounts)
			checks.append(
				{
					"company": company,
					"periodicity": periodicity,
					"basis": "Fiscal Year",
					"periods": len(ends),
					"account_rows": count,
				}
			)
	return {"checks": checks, "companies": len(companies)}
