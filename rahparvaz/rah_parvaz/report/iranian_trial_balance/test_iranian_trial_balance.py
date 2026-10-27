import frappe
from frappe.utils import add_days, flt, getdate

from rahparvaz.rah_parvaz.report.iranian_trial_balance.iranian_trial_balance import execute, finalize_metrics


def run_smoke_test(company=None):
	_formula_test()
	for doctype, title_field in (
		("Tafsili Group", "group_title"),
		("Tafsili Leaf", "leaf_title"),
	):
		meta = frappe.get_meta(doctype)
		assert meta.title_field == title_field
		assert meta.show_title_field_in_link
	company = company or _get_imported_company()
	fiscal_year = _get_fiscal_year_with_entries(company)
	start, end = getdate(fiscal_year.year_start_date), getdate(fiscal_year.year_end_date)
	entry_dates = frappe.db.sql(
		"""
		select min(posting_date), max(posting_date)
		from `tabGL Entry`
		where company = %s and is_cancelled = 0 and posting_date between %s and %s
		""",
		(company, start, end),
	)[0]
	if not entry_dates[0]:
		frappe.throw("The selected company has no GL Entries in a Fiscal Year.")

	from_date = getdate(entry_dates[0])
	to_date = getdate(entry_dates[1])
	if from_date < to_date:
		from_date = add_days(from_date, max((to_date - from_date).days // 2, 1))

	base = {
		"company": company,
		"fiscal_year": fiscal_year.name,
		"from_date": from_date,
		"to_date": to_date,
		"show_zero_values": 1,
		"include_default_book_entries": 1,
		"with_period_closing_entry_for_opening": 1,
		"with_period_closing_entry_for_current_period": 1,
	}
	expected_period = frappe.db.sql(
		"""
		select coalesce(sum(debit), 0), coalesce(sum(credit), 0)
		from `tabGL Entry`
		where company = %s and is_cancelled = 0
		  and posting_date between %s and %s
		  and coalesce(is_opening, 'No') != 'Yes'
		""",
		(company, from_date, to_date),
	)[0]

	account_results = {}
	for level in ("Group", "Kol", "Moein"):
		for column_format in ("2", "4", "6", "8"):
			columns, rows = execute({**base, "report_level": level, "column_format": column_format})
			assert sum(column.get("fieldtype") == "Currency" for column in columns) == int(column_format)
			total = rows[-1]
			assert total["is_total_row"]
			assert abs(flt(total["period_debit"]) - flt(expected_period[0])) < 0.005
			assert abs(flt(total["period_credit"]) - flt(expected_period[1])) < 0.005
			_assert_balanced_pairs(total, column_format)
		account_results[level] = len(rows) - 1

	group_rows = execute({**base, "report_level": "Group", "column_format": "8"})[1]
	selected_group = group_rows[0]["account"]
	kol_rows = execute({**base, "report_level": "Kol", "column_format": "8", "account": selected_group})[1][
		:-1
	]
	assert kol_rows
	assert all(
		frappe.db.get_value("Account", row["account"], "parent_account") == selected_group for row in kol_rows
	)
	selected_kol = kol_rows[0]["account"]
	moein_rows = execute({**base, "report_level": "Moein", "column_format": "8", "account": selected_kol})[1][
		:-1
	]
	assert moein_rows
	assert all(
		frappe.db.get_value("Account", row["account"], "parent_account") == selected_kol for row in moein_rows
	)

	group = _get_tafsili_group_with_entries(company, from_date, to_date)
	tafsili_results = {}
	if group:
		columns, leaf_rows = execute(
			{**base, "report_level": "Tafsili Account", "column_format": "8", "tafsili_group": group}
		)
		assert sum(column.get("fieldtype") == "Currency" for column in columns) == 8
		assert leaf_rows[-1]["is_total_row"]
		tafsili_results["Tafsili Account"] = len(leaf_rows) - 1
		remainder = [row for row in leaf_rows[:-1] if not row.get("tafsili_leaf")]
		assert len(remainder) <= 1
		for row in leaf_rows[:-1]:
			if not row.get("tafsili_leaf"):
				continue  # the remainder row: what the accounts using the group carry outside its accounts
			assert row["account_title"] == frappe.db.get_value(
				"Tafsili Leaf", row["tafsili_leaf"], "leaf_title"
			)
		assert flt(leaf_rows[-1]["period_debit"]) or flt(leaf_rows[-1]["period_credit"])
		expected_tafsili_period = _get_tafsili_period_movement(company, group, from_date, to_date)
		leaves_debit = flt(leaf_rows[-1]["period_debit"]) - sum(flt(row["period_debit"]) for row in remainder)
		leaves_credit = flt(leaf_rows[-1]["period_credit"]) - sum(
			flt(row["period_credit"]) for row in remainder
		)
		assert abs(leaves_debit - flt(expected_tafsili_period[0])) < 0.005
		assert abs(leaves_credit - flt(expected_tafsili_period[1])) < 0.005

	return {
		"company": company,
		"fiscal_year": fiscal_year.name,
		"from_date": from_date,
		"to_date": to_date,
		"account_rows": account_results,
		"tafsili_group": group,
		"tafsili_rows": tafsili_results,
		"column_formats": [2, 4, 6, 8],
		"period_debit": flt(expected_period[0]),
		"period_credit": flt(expected_period[1]),
		"formula_test": True,
	}


def _formula_test():
	values = finalize_metrics(
		{
			"opening_debit_raw": 100,
			"opening_credit_raw": 40,
			"pre_debit": 30,
			"pre_credit": 10,
			"period_debit": 20,
			"period_credit": 50,
		}
	)
	assert values["opening_debit"] == 60
	assert values["opening_credit"] == 0
	assert values["previous_debit"] == 90
	assert values["previous_credit"] == 10
	assert values["turnover_debit"] == 110
	assert values["turnover_credit"] == 60
	assert values["closing_debit"] == 50
	assert values["closing_credit"] == 0


def _assert_balanced_pairs(total, column_format):
	pairs = {
		"2": (("closing_debit", "closing_credit"),),
		"4": (("turnover_debit", "turnover_credit"), ("closing_debit", "closing_credit")),
		"6": (
			("previous_debit", "previous_credit"),
			("period_debit", "period_credit"),
			("closing_debit", "closing_credit"),
		),
		"8": (
			("opening_debit", "opening_credit"),
			("before_debit", "before_credit"),
			("period_debit", "period_credit"),
			("closing_debit", "closing_credit"),
		),
	}[column_format]
	for debit_field, credit_field in pairs:
		assert abs(flt(total[debit_field]) - flt(total[credit_field])) < 0.005


def _get_imported_company():
	company = frappe.db.get_value(
		"Accounting Import Batch", {"status": "Completed"}, "target_company", order_by="completed_at desc"
	)
	if not company:
		frappe.throw("No completed Accounting Import Batch was found.")
	return company


def _get_fiscal_year_with_entries(company):
	from erpnext.accounts.utils import FiscalYearError, get_fiscal_year

	for fiscal_year in frappe.get_all(
		"Fiscal Year", fields=["name", "year_start_date", "year_end_date"], order_by="year_start_date desc"
	):
		# Only the company's own year: ERPNext creates years for other companies (and for
		# none) whose dates overlap this company's GL; it resolves the company's dates to one.
		try:
			if get_fiscal_year(fiscal_year.year_end_date, company=company)[0] != fiscal_year.name:
				continue
		except FiscalYearError:
			continue
		if frappe.db.exists(
			"GL Entry",
			{
				"company": company,
				"is_cancelled": 0,
				"posting_date": ("between", [fiscal_year.year_start_date, fiscal_year.year_end_date]),
			},
		):
			return fiscal_year
	frappe.throw("No Fiscal Year containing GL Entries was found.")


def _get_tafsili_group_with_entries(company, from_date, to_date):
	per_layer = " union all ".join(
		f"""select leaf.tafsili_group from `tabGL Entry` gle
		inner join `tabTafsili Leaf` leaf on leaf.name = gle.tafsili_{layer}
		where gle.company = %(company)s and gle.is_cancelled = 0
		  and gle.posting_date between %(from_date)s and %(to_date)s
		  and coalesce(gle.is_opening, 'No') != 'Yes'"""
		for layer in range(1, 5)
	)
	rows = frappe.db.sql(
		f"select tafsili_group from ({per_layer}) postings group by tafsili_group order by count(*) desc limit 1",
		{"company": company, "from_date": from_date, "to_date": to_date},
	)
	return rows[0][0] if rows else None


def _get_tafsili_period_movement(company, tafsili_group, from_date, to_date):
	in_group = " or ".join(
		f"gle.tafsili_{layer} in (select name from `tabTafsili Leaf` where tafsili_group = %(group)s)"
		for layer in range(1, 5)
	)
	return frappe.db.sql(
		f"""
		select coalesce(sum(gle.debit), 0), coalesce(sum(gle.credit), 0)
		from `tabGL Entry` gle
		where gle.company = %(company)s and gle.is_cancelled = 0
		  and gle.posting_date between %(from_date)s and %(to_date)s
		  and coalesce(gle.is_opening, 'No') != 'Yes' and ({in_group})
		""",
		{"group": tafsili_group, "company": company, "from_date": from_date, "to_date": to_date},
	)[0]


def check_account_closing_exclusion():
	"""Without «بستن حساب‌ها», income and expense show the year's activity, for every company-year.

	«بستن حساب‌ها» is either a Period Closing Voucher or an Account Closing Entry Journal Entry;
	the "with period closing entry" options must leave out both.
	"""
	from rahparvaz.localization.test_standard_reports import _company_years, gl_result

	checked = []
	for year in _company_years():
		base = {
			"company": year.company,
			"fiscal_year": year.name,
			"from_date": year.year_start_date,
			"to_date": year.year_end_date,
			"report_level": "Group",
			"column_format": "8",
			"show_zero_values": 1,
			"include_default_book_entries": 1,
			"with_period_closing_entry_for_opening": 1,
		}
		results = {}
		for with_closing in (1, 0):
			rows = execute({**base, "with_period_closing_entry_for_current_period": with_closing})[1]
			results[with_closing] = sum(
				flt(row["period_credit"]) - flt(row["period_debit"])
				for row in rows[:-1]
				if frappe.db.get_value("Account", row["account"], "root_type") in ("Income", "Expense")
			)
		without = gl_result(
			year.company, year.year_start_date, year.year_end_date, kinds={"opening", "account_closing"}
		)
		every = gl_result(year.company, year.year_start_date, year.year_end_date, kinds={"opening"})
		assert abs(results[0] - without) < 0.01, (year.company, year.name, results[0], without)
		assert abs(results[1] - every) < 0.01, (year.company, year.name, results[1], every)
		checked.append((year.company, year.name, without, every))
	return {"checked": checked}
