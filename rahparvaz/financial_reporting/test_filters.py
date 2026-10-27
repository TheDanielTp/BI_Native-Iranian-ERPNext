"""Every filter of the performance statements, on both bases, against the ledger.

Run with ``bench --site <site> execute rahparvaz.financial_reporting.test_filters.run_all``.

A fixture gives the filters something to tell apart: a cost-center tree, a project, a
finance book, postings spread over the year and the year before, and an account-closing
and a closing document. Every combination of basis (standard statement, books), column view
and filter is run, and every column is compared with an independent query of the GL with
the same filters. The printed figures must be whole numbers that foot, and the report's
columns, chart and summary must show the same figures. Everything is rolled back.
"""

import itertools
from contextlib import contextmanager

import frappe
from frappe.utils import add_days, flt, getdate

from rahparvaz.accounting.document_kinds import exclusion_sql, flow_excluded_kinds
from rahparvaz.financial_reporting import layouts
from rahparvaz.financial_reporting.classification import (
	DEPRECIATION,
	EMPLOYEE_BENEFITS,
	NATURE_FIELD,
	OTHER_EXPENSES,
)
from rahparvaz.financial_reporting.inheritance import OWN_FIELD
from rahparvaz.financial_reporting.statements import (
	BOOKS,
	TOLERANCE,
	_months,
	_year_earlier,
	run_statement,
	statement_years,
)
from rahparvaz.financial_reporting.test_layouts import _fixture_target
from rahparvaz.rah_parvaz.report.iranian_profit_and_loss_statement import (
	iranian_profit_and_loss_statement as report,
)

REVENUE = "درآمدهای عملیاتی"
ADMIN = "هزینه‌های اداری و عمومی"
FINANCE = "هزینه‌های مالی"
DIMENSION = "voucher_type"  # a GL column standing in for an accounting dimension


def _insert(doc):
	return frappe.get_doc(doc).insert(ignore_permissions=True)


def _setup():
	"""The fixture; returns what the checks need to know about it."""
	year, groups, balancing = _fixture_target()
	company = year.company
	years = statement_years(company, year.name)
	abbr = frappe.get_cached_value("Company", company, "abbr")
	root_cc = frappe.db.get_value(
		"Cost Center", {"company": company, "is_group": 1, "parent_cost_center": ("is", "not set")}, "name"
	)
	group = _insert(
		{
			"doctype": "Cost Center",
			"company": company,
			"cost_center_name": "Filter check group",
			"parent_cost_center": root_cc,
			"is_group": 1,
		}
	)
	centers = {
		key: _insert(
			{
				"doctype": "Cost Center",
				"company": company,
				"cost_center_name": f"Filter check {key}",
				"parent_cost_center": group.name,
				"is_group": 0,
			}
		).name
		for key in ("A", "B")
	}
	centers["G"] = group.name
	project = _insert({"doctype": "Project", "project_name": f"Filter check {abbr}", "company": company}).name
	book = (
		frappe.db.get_value("Finance Book", "Filter check book")
		or _insert({"doctype": "Finance Book", "finance_book_name": "Filter check book"}).name
	)

	def kol(root, name, **values):
		return _insert(
			{
				"doctype": "Account",
				"company": company,
				"parent_account": groups[root],
				"is_group": 1,
				"account_name": f"Filter check {name}",
				OWN_FIELD: 1,
				**values,
			}
		).name

	def leaf(parent, name, **values):
		return _insert(
			{
				"doctype": "Account",
				"company": company,
				"parent_account": parent,
				"is_group": 0,
				"account_name": f"Filter check {name}",
				**values,
			}
		).name

	income_kol = kol("Income", "income Kol", account_category=REVENUE)
	expense_kol = kol("Expense", "expense Kol", account_category=ADMIN, **{NATURE_FIELD: EMPLOYEE_BENEFITS})
	accounts = {
		"revenue": leaf(income_kol, "revenue"),
		"salary": leaf(expense_kol, "salary"),
		"depreciation": leaf(expense_kol, "depreciation", **{NATURE_FIELD: DEPRECIATION}),
		"finance": leaf(expense_kol, "finance", account_category=FINANCE, **{NATURE_FIELD: OTHER_EXPENSES}),
	}

	def post(when, account, amount, voucher_type="Journal Entry", **row):
		"""``amount`` > 0 credits the account (income-like); the balancing account takes the rest."""
		cost_center = row.pop("cost_center", centers["A"])
		finance_book = row.pop("finance_book", None)
		lines = [
			{
				"account": accounts[account],
				"credit_in_account_currency": max(amount, 0),
				"debit_in_account_currency": max(-amount, 0),
				"cost_center": cost_center,
				**row,
			},
			{
				"account": balancing,
				"debit_in_account_currency": max(amount, 0),
				"credit_in_account_currency": max(-amount, 0),
				"cost_center": cost_center,
			},
		]
		journal = _insert(
			{
				"doctype": "Journal Entry",
				"company": company,
				"voucher_type": voucher_type,
				"posting_date": when,
				"accounts": lines,
				"finance_book": finance_book,
				"user_remark": "Filter check",
			}
		)
		journal.submit()

	current, prior = years[0], years[1] if len(years) > 1 else None
	month = lambda index, year=current: _months(year, index, 1)[0]  # noqa: E731
	post(add_days(month(0), 2), "revenue", 10_000_123, cost_center=centers["A"])
	post(add_days(month(1), 3), "salary", -3_000_456, cost_center=centers["B"], project=project)
	post(add_days(month(3), 4), "depreciation", -1_500_789, cost_center=centers["A"], finance_book=book)
	post(add_days(month(6), 5), "finance", -700_111, cost_center=centers["B"])
	post(
		add_days(month(10), 6),
		"revenue",
		5_000_222,
		cost_center=centers["B"],
		project=project,
		finance_book=book,
	)
	post(
		getdate(current.year_end_date),
		"revenue",
		-2_000_000,
		voucher_type="Account Closing Entry",
		cost_center=centers["A"],
	)
	post(
		getdate(current.year_end_date),
		"salary",
		100_000,
		voucher_type="Closing Entry",
		cost_center=centers["B"],
	)
	if prior:
		post(add_days(month(2, prior), 1), "revenue", 4_000_000, cost_center=centers["A"])
		post(add_days(month(8, prior), 1), "salary", -1_250_000, cost_center=centers["B"], project=project)
	return frappe._dict(
		company=company,
		year=current,
		years=years,
		centers=centers,
		project=project,
		book=book,
		accounts=accounts,
	)


def _cost_centers(names):
	found = set()
	for name in names:
		lft, rgt = frappe.db.get_value("Cost Center", name, ["lft", "rgt"])
		found.update(
			frappe.get_all("Cost Center", filters={"lft": (">=", lft), "rgt": ("<=", rgt)}, pluck="name")
		)
	return found


def ledger(company, from_date, to_date, filters, user_cost_centers=None):
	"""Income and expense (credit − debit) from the GL with the statement's filters."""
	conditions, params = [], {"company": company, "from": from_date, "to": to_date}
	if filters.get("cost_center"):
		params["cost_centers"] = tuple(_cost_centers(filters["cost_center"]))
		conditions.append("gle.cost_center in %(cost_centers)s")
	if user_cost_centers:
		params["user_cost_centers"] = tuple(user_cost_centers)
		conditions.append("gle.cost_center in %(user_cost_centers)s")
	if filters.get("project"):
		params["projects"] = tuple(filters["project"])
		conditions.append("gle.project in %(projects)s")
	books = [filters.get("finance_book") or ""]
	if frappe.utils.cint(filters.get("include_default_book_entries", 1)):
		books.append(frappe.get_cached_value("Company", company, "default_finance_book") or "")
	params["books"] = tuple(books)
	conditions.append("(gle.finance_book in %(books)s or gle.finance_book is null)")
	if filters.get(DIMENSION):
		params["dimension"] = tuple(filters[DIMENSION])
		conditions.append(f"gle.{DIMENSION} in %(dimension)s")
	rows = frappe.db.sql(
		f"""select account.root_type, sum(gle.credit - gle.debit)
		from `tabGL Entry` gle inner join tabAccount account on account.name = gle.account
		where gle.company = %(company)s and gle.is_cancelled = 0 and gle.posting_date between %(from)s and %(to)s
			and account.root_type in ('Income', 'Expense') and gle.voucher_type != 'Period Closing Voucher'
			{"".join(" and " + condition for condition in conditions)}{exclusion_sql(flow_excluded_kinds(filters), "gle.")}
		group by account.root_type""",
		params,
	)
	totals = {"Income": 0.0, "Expense": 0.0, **{root: flt(value) for root, value in rows}}
	return totals


def _expected_columns(view, years, filters):
	"""(from, to) of each column, written out independently of statement_columns."""
	current, prior = years[0], (years[1] if len(years) > 1 else None)
	whole = lambda year: (getdate(year.year_start_date), getdate(year.year_end_date))  # noqa: E731
	if view == "Statutory":
		return [whole(year) for year in years]
	if view == "Interim":
		quarter = int(filters["interim_quarter"])
		columns = [_months(year, 3 * (quarter - 1), 3) for year in (current, prior) if year]
		if quarter > 1:
			columns += [
				(getdate(year.year_start_date), _months(year, 0, 3 * quarter)[1])
				for year in (current, prior)
				if year
			]
		return columns
	if view == "Management":
		width = 3 if filters.get("management_periodicity") == "Quarterly" else 1
		columns = [_months(current, index * width, width) for index in range(12 // width)] + [whole(current)]
		return columns + ([whole(prior)] if prior else [])
	start, end = getdate(filters["from_date"]), getdate(filters["to_date"])
	return [(start, end)] + ([(_year_earlier(start), _year_earlier(end))] if prior else [])


def _check_run(run, filters, user_cost_centers=None):
	"""The figures of one run against the ledger, and the printed figures against each other."""
	label = (
		run.basis,
		run.view,
		{key: value for key, value in filters.items() if key not in ("company", "fiscal_year")},
	)
	assert [(column.from_date, column.to_date) for column in run.columns] == [
		(getdate(start), getdate(end)) for start, end in _expected_columns(run.view, run.years, filters)
	], (label, run.columns)
	assert not run.issues, (label, run.issues)
	assert not run.warnings, (label, run.warnings)
	for index, column in enumerate(run.columns):
		expected = ledger(run.company, column.from_date, column.to_date, filters, user_cost_centers)
		result = expected["Income"] + expected["Expense"]
		assert abs(flt(run.exact["NP"][index]) - result) < TOLERANCE, (
			label,
			column.label,
			run.exact["NP"][index],
			result,
		)
		if run.basis == BOOKS:
			assert abs(flt(run.exact["TOTAL_INCOME"][index]) - expected["Income"]) < TOLERANCE, (
				label,
				column.label,
			)
			assert abs(flt(run.exact["TOTAL_EXPENSE"][index]) - expected["Expense"]) < TOLERANCE, (
				label,
				column.label,
			)

	shown = {
		line.reference_code: line.amounts for line in run.lines if line.reference_code and not line.heading
	}
	for code, amounts in shown.items():
		assert all(float(value) == int(float(value)) for value in amounts), (label, code, amounts)
	width = len(run.columns)
	if run.basis == BOOKS:
		books = {
			line.reference_code[4:]: line for line in run.lines if line.reference_code.startswith("ACC:")
		}
		# Down to the Moein every account is shown, so each group is the sum of the rows under it.
		for name, line in books.items() if filters.get("account_detail_level") == "Moein" else ():
			children = [
				child
				for child in books
				if frappe.get_cached_value("Account", child, "parent_account") == name
			]
			if children:
				for index in range(width):
					assert sum(books[child].amounts[index] for child in children) == line.amounts[index], (
						label,
						name,
					)
		roots = [line for line in books.values() if line.indent == 0]
		for index in range(width):
			assert (
				sum(line.amounts[index] for line in roots)
				== shown["TOTAL_INCOME"][index] + shown["TOTAL_EXPENSE"][index]
			)
			assert shown["NP"][index] == shown["TOTAL_INCOME"][index] + shown["TOTAL_EXPENSE"][index], label
	else:
		for row in run.template.rows:
			if (
				row.data_source != "Calculated Amount"
				or row.reference_code not in shown
				or row.reference_code in layouts.CHECK_ROWS
			):
				continue
			for index in range(width):
				context = {code: 0 for code in (r.reference_code for r in run.template.rows) if code}
				context.update({code: values[index] for code, values in shown.items()})
				assert (
					frappe.safe_eval(row.calculation_formula, context) == shown[row.reference_code][index]
				), (label, row.reference_code)
		for line in run.lines:
			if line.accounts and not line.get("drill_only"):
				for index in range(width):
					assert sum(detail.amounts[index] for detail in line.accounts) == line.amounts[index], (
						label,
						line.reference_code,
					)


def _check_report(run, filters):
	"""The report's columns, rows, chart and summary show the run's figures."""
	columns, data, message, chart, summary = report.execute(dict(filters))
	label = (run.basis, run.view)
	periods = [column for column in columns if column["fieldname"].startswith("period_")]
	assert [column["label"].replace(" (تجدید ارائه شده)", "") for column in periods] == [
		column.label for column in run.columns
	], label
	assert all(column["precision"] == 0 for column in periods)
	assert ("note" in [column["fieldname"] for column in columns]) == (
		run.view != "Management" and run.basis != BOOKS
	), label
	assert ("percent" in [column["fieldname"] for column in columns]) == (run.view == "Management"), label
	rows = {row["reference_code"]: row for row in data if row.get("reference_code")}
	for line in run.lines:
		if line.reference_code and not line.heading:
			assert [rows[line.reference_code][f"period_{index}"] for index in range(len(periods))] == list(
				line.amounts
			), (label, line.reference_code)
	# The chart: the main results over the compared columns, expenses drawn positive.
	# Oldest first: the months in order, else each period after its comparative.
	if run.view == "Management":
		compared = [index for index, column in enumerate(run.columns) if column.key.startswith("m")]
	else:
		compared = sorted(
			range(len(run.columns)),
			key=lambda index: (run.columns[index].key.startswith("ytd"), run.columns[index].from_date),
		)
	assert all(
		run.columns[a].from_date <= run.columns[b].from_date
		for a, b in itertools.pairwise(compared)
		if run.columns[a].key.startswith("ytd") == run.columns[b].key.startswith("ytd")
	), label
	chart_labels = chart["data"]["labels"]
	assert chart_labels == [report.chart_label(run, run.columns[index]) for index in compared], label
	# Short enough for the axis, and never two alike.
	assert len(set(chart_labels)) == len(chart_labels) and max(len(text) for text in chart_labels) <= 24, (
		label,
		chart_labels,
	)
	assert chart["type"] == ("line" if run.view == "Management" else "bar")
	codes = report.BOOK_SUMMARY_LINES if run.basis == BOOKS else report.SUMMARY_LINES
	lines = {line.reference_code: line for line in run.lines}
	assert [dataset["name"] for dataset in chart["data"]["datasets"]] == [
		lines[code].label for code in codes if code in lines
	], label
	for dataset in chart["data"]["datasets"]:
		code = next(code for code in codes if code in lines and lines[code].label == dataset["name"])
		expected = [lines[code].amounts[index] for index in compared]
		if code == "TOTAL_EXPENSE":
			expected = [abs(value) for value in expected]
		assert dataset["values"] == expected, (label, code, dataset["values"], expected)
	# The summary: the current period (the year's total in the management view).
	position = next((index for index, column in enumerate(run.columns) if column.key == "total"), 0)
	digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٬", "0123456789,")
	for item in summary:
		code = next(code for code in codes if code in lines and lines[code].label == item["label"])
		value = lines[code].amounts[position]
		text = item["value"].translate(digits)
		if text == "-":
			number = 0
		else:
			number = (
				-int(text.strip("()").replace(",", ""))
				if text.startswith("(")
				else int(text.replace(",", ""))
			)
		assert number == (abs(value) if code == "TOTAL_EXPENSE" else value), (label, code, item, value)
	assert (run.title in message) and ("alert-danger" not in message), label
	# The breakdown under a line of the standard statement adds up to it: Kol rows to the
	# line, and Moein rows to their Kol.
	if run.basis != BOOKS and filters.get("account_detail_level"):
		for position, row in enumerate(data):
			if row.get("is_account") or not row.get("accounts"):
				continue
			kols, moeins, cursor = [], {}, position + 1
			while cursor < len(data) and data[cursor].get("is_account"):
				if data[cursor].get("is_kol"):
					kols.append(data[cursor])
					moeins[len(kols) - 1] = []
				else:
					moeins[len(kols) - 1].append(data[cursor])
				cursor += 1
			assert kols, (label, row["reference_code"])
			for index in range(len(periods)):
				key = f"period_{index}"
				assert sum(kol[key] for kol in kols) == row[key], (label, row["reference_code"], key)
				if filters["account_detail_level"] == "Moein":
					for number, kol in enumerate(kols):
						assert sum(moein[key] for moein in moeins[number]) == kol[key], (
							label,
							kol["label"],
							key,
						)
	return columns, data


VIEWS = (
	{"view": "Statutory"},
	{"view": "Statutory", "comparative": 0},
	{"view": "Interim", "interim_quarter": 1},
	{"view": "Interim", "interim_quarter": 2},
	{"view": "Interim", "interim_quarter": 3},
	{"view": "Interim", "interim_quarter": 4},
	{"view": "Management", "management_periodicity": "Monthly"},
	{"view": "Management", "management_periodicity": "Quarterly"},
	{"view": "Period"},
)


def _filter_sets(fixture):
	centers = fixture.centers
	return (
		{},
		{"cost_center": [centers["A"]]},
		{"cost_center": [centers["B"]]},
		{"cost_center": [centers["G"]]},
		{"project": [fixture.project]},
		{"cost_center": [centers["B"]], "project": [fixture.project]},
		{"finance_book": fixture.book, "include_default_book_entries": 0},
		{"finance_book": fixture.book, "include_default_book_entries": 1},
		{"include_default_book_entries": 0},
		{"include_account_closing_documents": 1},
		{"include_closing_documents": 1},
		{"include_opening_documents": 1},
		{
			"include_opening_documents": 1,
			"include_closing_documents": 1,
			"include_account_closing_documents": 1,
		},
		{"account_detail_level": "Kol"},
		{"account_detail_level": "Moein", "cost_center": [centers["G"]]},
		{"account_detail_level": "Moein", "unit": "Rial"},
		{"unit": "Thousand Rial"},
		{"show_nature_disclosure": 1},
	)


def check_filter_matrix():
	fixture = _setup()
	start, end = _months(fixture.year, 1, 4)
	runs = 0
	for basis in ("Standard", BOOKS):
		for view in VIEWS:
			for extra in _filter_sets(fixture):
				filters = {
					"company": fixture.company,
					"fiscal_year": fixture.year.name,
					"basis": basis,
					**view,
					**extra,
				}
				if view["view"] == "Period":
					filters.update(from_date=str(start), to_date=str(end))
				run = run_statement(filters)
				_check_run(run, filters)
				_check_report(run, filters)
				runs += 1
	return {"company": fixture.company, "runs": runs}


def check_known_amounts():
	"""The fixture's own figures, worked out by hand, so the ledger query is checked too."""
	fixture = _setup()
	base = {"company": fixture.company, "fiscal_year": fixture.year.name, "comparative": 0, "unit": "Rial"}
	a, b, g = ([fixture.centers[key]] for key in ("A", "B", "G"))
	book = {"finance_book": fixture.book}
	# Without a finance book chosen, the entries tagged with the fixture's book (the
	# depreciation and the second revenue) are left out, as ERPNext's statements do.
	untagged_g = 10_000_123 - 3_000_456 - 700_111
	all_g = 10_000_123 - 1_500_789 - 3_000_456 - 700_111 + 5_000_222
	cases = (
		({"cost_center": a}, 10_000_123),
		({"cost_center": b}, -3_000_456 - 700_111),
		({"cost_center": g}, untagged_g),
		({"cost_center": g, "include_default_book_entries": 0}, untagged_g),
		({"cost_center": g, "project": [fixture.project]}, -3_000_456),
		({"cost_center": g, "include_account_closing_documents": 1}, untagged_g - 2_000_000),
		({"cost_center": g, "include_closing_documents": 1}, untagged_g + 100_000),
		({"cost_center": a, **book}, 10_000_123 - 1_500_789),
		({"cost_center": g, **book, "include_default_book_entries": 0}, all_g),
		({"cost_center": g, **book, "project": [fixture.project]}, -3_000_456 + 5_000_222),
	)
	for extra, expected in cases:
		for basis in ("Standard", BOOKS):
			run = run_statement({**base, "basis": basis, **extra})
			assert abs(flt(run.exact["NP"][0]) - expected) < TOLERANCE, (
				basis,
				extra,
				run.exact["NP"][0],
				expected,
			)
			assert next(line for line in run.lines if line.reference_code == "NP").amounts[0] == expected, (
				basis,
				extra,
			)
	# The statement by function places the fixture on its lines, and the disclosure by nature.
	run = run_statement({**base, "cost_center": g, **book, "show_nature_disclosure": 1})
	lines = {line.reference_code: line.amounts[0] for line in run.lines if line.amounts}
	assert lines["REV"] == 15_000_345 and lines["FIN"] == -700_111, lines
	assert lines["SGA"] == -3_000_456 - 1_500_789, lines
	assert lines["NAT_EMP"] == -3_000_456 and lines["NAT_DEP"] == -1_500_789, lines
	# Rounded units round each account and foot from there.
	for unit, divisor in (("Thousand Rial", 1_000), ("Million Rial", 1_000_000)):
		rounded = run_statement({**base, "cost_center": g, **book, "unit": unit})
		shown = {line.reference_code: line.amounts[0] for line in rounded.lines if line.amounts}
		assert shown["REV"] == round(15_000_345 / divisor), (unit, shown)
		books = run_statement(
			{**base, "cost_center": g, **book, "unit": unit, "basis": BOOKS, "account_detail_level": "Moein"}
		)
		revenue = next(
			line for line in books.lines if line.reference_code == f"ACC:{fixture.accounts['revenue']}"
		)
		assert revenue.amounts[0] == round(15_000_345 / divisor), (unit, revenue.amounts)
	# The comparative year: its own postings in the same cost centers.
	if len(fixture.years) > 1:
		run = run_statement({**base, "comparative": 1, "cost_center": g})
		assert abs(flt(run.exact["NP"][1]) - (4_000_000 - 1_250_000)) < TOLERANCE, run.exact["NP"]
	return {"cases": len(cases)}


@contextmanager
def _stand_in_dimension():
	"""An accounting dimension for the duration of the check, on an existing GL column."""
	from erpnext.accounts.doctype.financial_report_template import financial_report_engine

	original = financial_report_engine.get_accounting_dimensions

	def dimensions(as_list=True):
		found = original(as_list=as_list)
		stand_in = DIMENSION if as_list else frappe._dict(fieldname=DIMENSION, document_type="DocType")
		return [*found, stand_in]

	financial_report_engine.get_accounting_dimensions = dimensions
	try:
		yield
	finally:
		financial_report_engine.get_accounting_dimensions = original


def check_dimensions_and_permissions():
	fixture = _setup()
	base = {"company": fixture.company, "fiscal_year": fixture.year.name}
	checked = 0
	with _stand_in_dimension():
		for basis in ("Standard", BOOKS):
			for view in (VIEWS[0], VIEWS[6]):
				filters = {
					**base,
					"basis": basis,
					**view,
					DIMENSION: ["Journal Entry"],
					"cost_center": [fixture.centers["G"]],
				}
				_check_run(run_statement(filters), filters)
				checked += 1
	# A user who may see only one cost center sees only its entries, on both bases.
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": "filter.check@example.com",
			"first_name": "Filter check",
			"send_welcome_email": 0,
			"roles": [{"role": "Accounts User"}],
		}
	).insert(ignore_permissions=True)
	frappe.get_doc(
		{
			"doctype": "User Permission",
			"user": user.name,
			"allow": "Cost Center",
			"for_value": fixture.centers["A"],
			"apply_to_all_doctypes": 1,
		}
	).insert(ignore_permissions=True)
	frappe.get_doc(
		{
			"doctype": "User Permission",
			"user": user.name,
			"allow": "Company",
			"for_value": fixture.company,
			"apply_to_all_doctypes": 1,
		}
	).insert(ignore_permissions=True)
	frappe.set_user(user.name)
	try:
		for basis in ("Standard", BOOKS):
			filters = {**base, "basis": basis, "comparative": 0}
			_check_run(run_statement(filters), filters, user_cost_centers=[fixture.centers["A"]])
			checked += 1
	finally:
		frappe.set_user("Administrator")
	return {"checked": checked}


def _rolled_back(check):
	frappe.db.savepoint("filter_check")
	try:
		return check()
	finally:
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="filter_check")
		frappe.clear_cache()


def run_all():
	return {
		"known_amounts": _rolled_back(check_known_amounts),
		"dimensions_and_permissions": _rolled_back(check_dimensions_and_permissions),
		"matrix": _rolled_back(check_filter_matrix),
	}
