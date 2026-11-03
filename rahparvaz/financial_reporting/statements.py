"""Iranian statements: run a company's layout and present it.

The figures come from the app's Jalali Financial Report Template engine over the company's
layout (Financial Reporting Profile). This module turns the engine's rows into the statement
as Iranian auditors expect it (Audit Organization model statements; Iranian Accounting
Standard 1): current year first, the comparative year, a note column, a stated unit with
lines that foot, and checks that make any account missing from the statement visible.
The performance statements present a year's flows; the statement of financial position
(``kind="balance_sheet"``) presents the balances at each year end.
"""

import math

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate

from rahparvaz.accounting.document_kinds import exclusion_sql, flow_excluded_kinds
from rahparvaz.financial_reporting import layouts
from rahparvaz.financial_reporting.classification import NATURE_FIELD
from rahparvaz.localization.calendar import MONTH_NAMES, _next_bucket, format_jalali, from_jalali, to_jalali
from rahparvaz.localization.standard_reports import (
	FLOW_STATEMENT,
	REMAINING_FIELD,
	SCOPE_FIELD,
	JalaliFinancialReportEngine,
)
from rahparvaz.rah_parvaz.doctype.financial_reporting_profile.financial_reporting_profile import (
	get_reporting_profile,
)
from rahparvaz.utils.permissions import and_match_condition

UNITS = {"Rial": 1, "Thousand Rial": 1_000, "Million Rial": 1_000_000}
UNIT_LABELS = {"Rial": "ریال", "Thousand Rial": "هزار ریال", "Million Rial": "میلیون ریال"}
FOOTER = "یادداشت‌های توضیحی، بخش جدایی‌ناپذیر صورت‌های مالی است."
# The statement must equal all income less all expense to within this many Rials.
TOLERANCE = 0.5


class StatementRun(frappe._dict):
	"""Everything a statement needs to be shown, printed or checked."""


STATUTORY, INTERIM, MANAGEMENT, PERIOD = "Statutory", "Interim", "Management", "Period"
BALANCE_SHEET = "balance_sheet"
# What the lines are: the standard statement's lines, or the chart of accounts as in the books.
STANDARD, BOOKS = "Standard", "Books"
# How far an account breakdown goes: the Kol (a ledger account's parent), or down to the Moein.
KOL, MOEIN = "Kol", "Moein"


def detail_level(filters):
	"""The account breakdown asked for; the older check box means the full breakdown."""
	filters = filters or {}
	level = filters.get("account_detail_level")
	if level in (KOL, MOEIN):
		return level
	return MOEIN if frappe.utils.cint(filters.get("show_account_details")) else ""


def run_statement(filters, kind="profit_and_loss"):
	filters = frappe._dict(filters or {})
	company = filters.get("company")
	if not company:
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", company).check_permission("read")
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)
	# A company without a profile is reported with the defaults (the model statement).
	profile = get_reporting_profile(company)

	balance = kind == BALANCE_SHEET
	# The financial position is presented at the year ends only; its books basis is the
	# report's own account tree.
	view = STATUTORY if balance else filters.get("view") or STATUTORY
	basis = BOOKS if kind == "profit_and_loss" and filters.get("basis") == BOOKS else STANDARD
	fiscal_year = filters.get("fiscal_year")
	if view == PERIOD:
		fiscal_year = _resolve_period(company, filters)
	years = statement_years(
		company, fiscal_year, comparative=frappe.utils.cint(filters.get("comparative", 1))
	)
	columns = balance_sheet_columns(years) if balance else statement_columns(view, years, filters)
	template = frappe.get_doc("Financial Report Template", layouts.profile_layout(profile, kind))
	engine_filters = frappe._dict(filters)
	engine_filters.update(
		filter_based_on="Date Range",
		period_start_date=str(min(column.from_date for column in columns)),
		period_end_date=str(max(column.to_date for column in columns)),
		from_fiscal_year=years[-1].name,
		to_fiscal_year=years[0].name,
		periodicity="Yearly",
		# Balances accumulate from the first posting; flows are each period's own.
		accumulated_values=1 if balance else 0,
		include_default_book_entries=frappe.utils.cint(filters.get("include_default_book_entries", 1)),
		report_template=template.name,
	)
	if not balance:
		engine_filters[FLOW_STATEMENT] = 1
	engine = JalaliFinancialReportEngine()
	context = engine._initialize_context(engine_filters)
	# The engine needs its periods in date order; each column is one engine period, read
	# back by its key, so columns may overlap (a quarter and its year-to-date).
	context.period_list = [
		frappe._dict(
			key=column.key,
			label=column.label,
			from_date=column.from_date,
			to_date=column.to_date,
			year_start_date=column.year_start_date,
			year_end_date=column.year_end_date,
		)
		for column in sorted(columns, key=lambda column: (column.from_date, column.to_date))
	]
	context.raw_data["period_keys"] = [period.key for period in context.period_list]
	engine.collect_financial_data(context)
	restated = {} if balance else _apply_restatements(company, years[0], columns, context)
	engine.process_calculations(context)

	unit = filters.get("unit") or profile.reporting_unit or "Million Rial"
	run = StatementRun(
		kind=kind,
		view=view,
		company=company,
		profile=profile,
		template=template,
		years=years,
		columns=columns,
		periods=columns,
		unit=unit,
		divisor=UNITS[unit],
		filters=engine_filters,
		restated=restated,
		basis=basis,
		title=layouts.statement_title(profile, "books" if basis == BOOKS else kind),
		revenue_code="TOTAL_INCOME" if basis == BOOKS else "REV",
	)
	position = {period.key: index for index, period in enumerate(context.period_list)}
	run.exact = {
		row.row.reference_code: [
			row.values[position[column.key]] if position[column.key] < len(row.values) else ""
			for column in columns
		]
		for row in context.processed_rows
		if row.row.reference_code
	}
	if basis == BOOKS:
		# The books need no classification, so they are complete by construction.
		run.lines = _book_lines(run, context, detail_level(filters) == MOEIN)
		run.issues, run.warnings = [], []
		return _finish(run)
	run.lines = _present(run, context)
	if balance:
		run.issues = balance_sheet_issues(run, context)
		run.warnings = integrity_warnings(run, context)
		return run
	run.issues = integrity_issues(run, context)
	run.warnings = integrity_warnings(run, context)
	if profile.statement_scope == "Consolidated":
		_add_attribution(run)
	if (
		kind == "profit_and_loss"
		and view != MANAGEMENT
		and frappe.utils.cint(filters.get("show_nature_disclosure"))
	):
		run.lines.extend(_nature_disclosure(run, context))
	if (
		kind == "profit_and_loss"
		and view != MANAGEMENT
		and profile.present_eps
		and profile.entity_type != layouts.NON_PROFIT
	):
		from rahparvaz.financial_reporting.eps import eps_lines

		run.lines.extend(eps_lines(run))
	return _finish(run)


def _finish(run):
	if run.view == MANAGEMENT:
		_add_revenue_percentages(run)
		_add_changes(run)
	return run


def _book_lines(run, context, show_moein):
	"""Income and expense as the chart of accounts holds them: each group, Kol and (when asked)
	Moein with an amount, the total income, the total expense and the result.

	The amounts are the control rows' accounts, so the same filters, document kinds and
	restatements apply as in the statement. In a rounded unit the Moein amounts are rounded
	and every account above them is their sum, so each level foots.
	"""
	keys = [column.key for column in run.columns]
	width = len(keys)
	details = context.raw_data.get("account_details") or {}
	balance_types = {
		row.reference_code: row.balance_type for row in context.template.rows if row.reference_code
	}
	exact = {}
	for code in ("ACT_INCOME", "ACT_EXPENSE"):
		for account, data in (details.get(code) or {}).items():
			exact[account] = [flt(value) for value in data.get_ordered_values(keys, balance_types[code])]
	fields = ["name", "parent_account", "is_group", "account_number", "account_name", "root_type"]
	if frappe.get_meta("Account").has_field("is_memorandum"):
		fields.append("is_memorandum")
	accounts = [
		account
		for account in frappe.get_all(
			"Account",
			filters={"company": run.company, "root_type": ("in", ("Income", "Expense"))},
			fields=fields,
			order_by="lft",
		)
		if not frappe.utils.cint(account.get("is_memorandum"))
	]
	by_name = {account.name: account for account in accounts}
	shown, total, leaves = {}, {}, {}
	# Children come after their parent in tree order, so in reverse each account is complete
	# before it is added to its parent.
	for account in reversed(accounts):
		shown.setdefault(account.name, [0.0] * width)
		total.setdefault(account.name, [0.0] * width)
		leaves.setdefault(account.name, [])
		if not account.is_group and account.name in exact:
			shown[account.name] = [_scale(value, run.divisor) for value in exact[account.name]]
			total[account.name] = list(exact[account.name])
			leaves[account.name] = [account.name]
		parent = account.parent_account
		if parent in by_name:
			for target, source in ((shown, shown[account.name]), (total, total[account.name])):
				values = target.setdefault(parent, [0.0] * width)
				for index, value in enumerate(source):
					values[index] += value
			leaves.setdefault(parent, []).extend(leaves[account.name])
	depth = {}
	for account in accounts:
		depth[account.name] = depth.get(account.parent_account, -1) + 1

	labels = layouts.line_labels(run.profile, run.template)
	lines = []
	sections = (("Income", "TOTAL_INCOME", "جمع درآمدها"), ("Expense", "TOTAL_EXPENSE", "جمع هزینه‌ها"))
	section_totals = {}
	for root_type, code, label in sections:
		roots = [
			account
			for account in accounts
			if account.root_type == root_type and account.parent_account not in by_name
		]
		section_totals[code] = (
			[sum(shown[root.name][index] for root in roots) for index in range(width)],
			[sum(total[root.name][index] for root in roots) for index in range(width)],
		)
		for account in accounts:
			if account.root_type != root_type or not any(
				abs(value) > TOLERANCE for value in total[account.name]
			):
				continue
			if not account.is_group and not show_moein:
				continue
			line_code = f"ACC:{account.name}"
			run.exact[line_code] = total[account.name]
			lines.append(
				frappe._dict(
					reference_code=line_code,
					note="",
					amounts=shown[account.name],
					bold=depth[account.name] == 0,
					label=f"{account.account_number.strip()} - {account.account_name.strip()}"
					if (account.account_number or "").strip()
					else (account.account_name or "").strip(),
					indent=depth[account.name],
					heading=False,
					content=True,
					drill_only=True,
					accounts=[frappe._dict(account=leaf) for leaf in leaves[account.name]],
					# A group's amount is its whole subtree, as the Kol ledger of that group shows it.
					group_account=account.name if account.is_group else "",
				)
			)
		run.exact[code] = section_totals[code][1]
		lines.append(
			frappe._dict(
				reference_code=code,
				label=label,
				note="",
				amounts=section_totals[code][0],
				bold=True,
				indent=0,
				heading=False,
				accounts=[],
			)
		)
	income, expense = section_totals["TOTAL_INCOME"], section_totals["TOTAL_EXPENSE"]
	run.exact["NP"] = [income[1][index] + expense[1][index] for index in range(width)]
	lines.append(
		frappe._dict(
			reference_code="NP",
			label=labels.get("NP", "سود (زیان) خالص"),
			note="",
			bold=True,
			amounts=[income[0][index] + expense[0][index] for index in range(width)],
			indent=0,
			heading=False,
			accounts=[],
		)
	)
	return lines


def statement_columns(view, years, filters=None):
	"""The amount columns of a view, current period first."""
	filters = filters or {}
	current, prior = years[0], (years[1] if len(years) > 1 else None)
	if view == STATUTORY:
		return [
			_column(f"y{index}", period_heading(year), year.year_start_date, year.year_end_date, year)
			for index, year in enumerate(years)
		]
	if view == INTERIM:
		quarter = frappe.utils.cint(filters.get("interim_quarter")) or latest_ended_quarter(current)
		if not 1 <= quarter <= 4:
			frappe.throw(_("The interim period must be quarter 1 to 4."))
		columns = []
		for key, year in (("q", current), ("qp", prior)):
			if year:
				start, end = _months(year, 3 * (quarter - 1), 3)
				columns.append(_column(key, f"سه‌ماهه منتهی به {_jalali(end)}", start, end, year))
		if quarter > 1:
			# Year-to-date, each with its comparative (Iranian Accounting Standard 22).
			for key, year in (("ytd", current), ("ytdp", prior)):
				if year:
					start, end = _months(year, 0, 3 * quarter)
					columns.append(
						_column(
							key,
							f"دوره {_persian(3 * quarter)} ماهه منتهی به {_jalali(end)}",
							start,
							end,
							year,
						)
					)
		return columns
	if view == PERIOD:
		start, end = getdate(filters.get("from_date")), getdate(filters.get("to_date"))
		columns = [_column("p", period_range_heading(start, end), start, end, current)]
		if prior:
			# The same Jalali dates a year earlier.
			start, end = _year_earlier(start), _year_earlier(end)
			columns.append(_column("pp", period_range_heading(start, end), start, end, prior))
		return columns
	if view == MANAGEMENT:
		width = 3 if filters.get("management_periodicity") == "Quarterly" else 1
		columns = []
		for index in range(12 // width):
			start, end = _months(current, index * width, width)
			jalali = to_jalali(start)
			label = (
				(MONTH_NAMES[jalali.month - 1] + " " + _persian(jalali.year))
				if width == 1
				else f"سه‌ماهه {_persian(index + 1)}"
			)
			columns.append(_column(f"m{index}", label, start, end, current))
		columns.append(
			_column(
				"total",
				"جمع " + period_heading(current),
				current.year_start_date,
				current.year_end_date,
				current,
			)
		)
		if prior:
			columns.append(
				_column("prior", period_heading(prior), prior.year_start_date, prior.year_end_date, prior)
			)
		return columns
	frappe.throw(_("Unknown statement view {0}.").format(view))


def balance_sheet_columns(years):
	"""The columns of the financial position: the balances at each year end, current year
	first, each headed by its date («۱۴۰۳/۱۲/۳۰»)."""
	return [
		_column(f"y{index}", _jalali(year.year_end_date), year.year_start_date, year.year_end_date, year)
		for index, year in enumerate(years)
	]


def _resolve_period(company, filters):
	"""Check the dates of a period statement; it is reported in the fiscal year of its end."""
	from erpnext.accounts.utils import get_fiscal_year

	if not filters.get("from_date") or not filters.get("to_date"):
		frappe.throw(_("A statement for a period needs its start and end dates."))
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("The period starts after it ends."))
	return get_fiscal_year(filters.to_date, company=company)[0]


def _year_earlier(value):
	"""The same Jalali day a year earlier. The last day of a month stays the last day of that
	month, so a period to 29 Esfand is compared with one to 30 Esfand of a leap year, and back."""
	date = to_jalali(value)
	following = _next_bucket(date.year, date.month, 1)
	if add_days(from_jalali(following[0], following[1], 1), -1) == getdate(value):
		earlier = _next_bucket(date.year - 1, date.month, 1)
		return add_days(from_jalali(earlier[0], earlier[1], 1), -1)
	return from_jalali(date.year - 1, date.month, date.day)


def period_range_heading(from_date, to_date):
	"""«دوره از ۱۴۰۴/۰۱/۰۱ تا ۱۴۰۴/۰۶/۳۱»."""
	return _persian(f"دوره از {format_jalali(from_date)} تا {format_jalali(to_date)}")


def _column(key, label, from_date, to_date, year):
	return frappe._dict(
		key=key,
		label=label,
		from_date=getdate(from_date),
		to_date=getdate(to_date),
		fiscal_year=year.name,
		year_start_date=getdate(year.year_start_date),
		year_end_date=getdate(year.year_end_date),
		full_year=getdate(from_date) == getdate(year.year_start_date)
		and getdate(to_date) == getdate(year.year_end_date),
	)


def _months(year, offset, count):
	"""Dates of ``count`` Jalali months starting ``offset`` months into a fiscal year.

	A year that does not start on the first of a month has a shorter first month, and its
	twelfth month (so its fourth quarter) runs to the year end, so the months always add up
	to the year.
	"""
	start = to_jalali(year.year_start_date)
	first = _next_bucket(start.year, start.month, offset)
	after = _next_bucket(start.year, start.month, offset + count)
	end = (
		getdate(year.year_end_date)
		if offset + count >= 12
		else min(add_days(from_jalali(after[0], after[1], 1), -1), getdate(year.year_end_date))
	)
	return max(from_jalali(first[0], first[1], 1), getdate(year.year_start_date)), end


def latest_ended_quarter(year):
	"""The last fiscal quarter of a year that has ended by today (1 when none has)."""
	today = getdate()
	for quarter in (4, 3, 2, 1):
		if _months(year, 3 * (quarter - 1), 3)[1] < today:
			return quarter
	return 1


def _jalali(value):
	return _persian(format_jalali(value))


def _persian(value):
	return str(value).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def _apply_restatements(company, current_year, columns, context):
	"""Add the approved restatements of earlier years to their full-year columns.

	Iranian Accounting Standard 34: a comparative year is presented restated. The effect
	goes to the line that holds the account (a continuing line before a discontinued one),
	to the account's own detail, and to the control rows, so the statement still reconciles.
	Returns {fiscal year: total effect} of the years restated.
	"""
	from rahparvaz.rah_parvaz.doctype.comparative_restatement.comparative_restatement import (
		approved_restatements,
	)

	summary, details = context.raw_data["summary"], context.raw_data["account_details"]
	rows = {row.reference_code: row for row in context.template.rows if row.reference_code}
	position = {period.key: index for index, period in enumerate(context.period_list)}
	restated = {}
	for column in columns:
		if not column.full_year or column.fiscal_year == current_year.name:
			continue
		effects = approved_restatements(company, column.fiscal_year)
		if not effects:
			continue
		index = position[column.key]
		for account, amount in effects.items():
			root = frappe.get_cached_value("Account", account, "root_type")
			codes = [
				code
				for code, accounts in details.items()
				if account in accounts and code not in layouts.CHECK_ROWS
			]
			codes.sort(key=lambda code: (rows[code].get(SCOPE_FIELD) or "") == "Discontinued")
			for code in [*codes[:1], "ACT_INCOME" if root == "Income" else "ACT_EXPENSE"]:
				if code not in summary:
					continue
				summary[code][index] += amount
				if account in details.get(code, {}):
					details[code][account].get_period(column.key).movement += amount
		restated[column.fiscal_year] = sum(effects.values())
	return restated


def statement_years(company, fiscal_year=None, comparative=True):
	"""The selected fiscal year of the company and, when asked for and present, the one before it."""
	from erpnext.accounts.utils import get_fiscal_year

	if fiscal_year:
		current = frappe.db.get_value(
			"Fiscal Year", fiscal_year, ["name", "year_start_date", "year_end_date"], as_dict=True
		)
		if not current:
			frappe.throw(_("Fiscal Year {0} does not exist.").format(fiscal_year))
		if get_fiscal_year(current.year_end_date, company=company)[0] != current.name:
			frappe.throw(_("Fiscal Year {0} is not a fiscal year of {1}.").format(fiscal_year, company))
	else:
		name, start, end = get_fiscal_year(getdate(), company=company)
		current = frappe._dict(name=name, year_start_date=start, year_end_date=end)
	years = [current]
	if comparative:
		day_before = add_days(current.year_start_date, -1)
		prior = get_fiscal_year(day_before, company=company, raise_on_missing=False)
		# Only a year that ends the day before this one is its comparative; a differently
		# anchored year that merely covers that day (another company's, or a global one) is not.
		if prior and getdate(prior[2]) == getdate(day_before):
			years.append(frappe._dict(name=prior[0], year_start_date=prior[1], year_end_date=prior[2]))
	return years


def _present(run, context):
	"""The visible lines, with titles, notes and amounts in the statement unit that foot."""
	labels = layouts.line_labels(run.profile, run.template)
	notes = {(row.fiscal_year, row.reference_code): row.note_number for row in run.profile.notes}
	account_amounts = _account_amounts(run, context)
	rounded = _rounded_values(run, context, account_amounts)
	parents = dict(
		frappe.get_all(
			"Account",
			filters={"company": run.company, "is_group": 0},
			fields=["name", "parent_account"],
			as_list=True,
		)
	)
	lines = []
	for processed in sorted(context.processed_rows, key=lambda row: row.row.idx):
		row = processed.row
		code = row.reference_code or ""
		if (
			row.hidden_calculation
			or code in layouts.CHECK_ROWS
			or row.data_source in ("Column Break", "Section Break")
		):
			continue
		heading = row.data_source == "Blank Line"
		values = rounded.get(code, [0.0] * len(run.periods)) if not heading else []
		if row.hide_when_empty and not heading and not any(run.exact.get(code, [])):
			continue
		line = frappe._dict(
			reference_code=code,
			label=labels.get(code, row.display_name) if code else (row.display_name or ""),
			note=notes.get((run.years[0].name, code), "") if code and run.view != MANAGEMENT else "",
			amounts=values,
			bold=bool(row.bold_text),
			indent=row.indentation_level or 0,
			heading=heading,
			accounts=[],
			content=row.data_source == "Account Data",
		)
		if processed.account_details and not heading:
			for account, data in processed.account_details.items():
				line.accounts.append(
					frappe._dict(
						account=account,
						account_number=data.account_number or "",
						account_name=data.account_name or "",
						parent_account=parents.get(account) or "",
						amounts=account_amounts[code][account],
					)
				)
			line.accounts.sort(key=lambda detail: (detail.account_number, detail.account_name))
		lines.append(line)
	return [line for index, line in enumerate(lines) if not line.heading or _has_content(lines, index)]


def _nature_disclosure(run, context):
	"""Employee benefits, depreciation and amortisation included in the lines above.

	Iranian Accounting Standard 1, para 98: a statement by function discloses these
	natures. A statement by nature already shows them on its face.
	"""
	from rahparvaz.financial_reporting.classification import AMORTISATION, DEPRECIATION, EMPLOYEE_BENEFITS

	if run.profile.expense_analysis == "By Nature":
		return []
	natures = dict(
		frappe.get_all(
			"Account",
			filters={"company": run.company, "root_type": "Expense", "is_group": 0},
			fields=["name", NATURE_FIELD],
			as_list=True,
		)
	)
	keys = [column.key for column in run.columns]
	totals = {nature: [0.0] * len(keys) for nature in (EMPLOYEE_BENEFITS, DEPRECIATION, AMORTISATION)}
	accounts = {nature: [] for nature in totals}
	without_nature = []
	for processed in context.processed_rows:
		row = processed.row
		if (
			row.data_source != "Account Data"
			or row.hidden_calculation
			or row.reference_code in layouts.CHECK_ROWS
			or (row.get(SCOPE_FIELD) or "") == "Discontinued"
		):
			continue
		for account, data in (processed.account_details or {}).items():
			nature = natures.get(account)
			values = data.get_ordered_values(keys, row.balance_type)
			if nature in totals:
				for index, value in enumerate(values):
					totals[nature][index] += flt(value)
				accounts[nature].append(account)
			elif account in natures and not nature and any(abs(flt(value)) > TOLERANCE for value in values):
				without_nature.append(account)
	if without_nature:
		run.warnings.append(
			_(
				"Expense accounts with postings but no expense nature are left out of the disclosure by nature: {0}"
			).format("، ".join(sorted(without_nature)[:20]))
		)
	lines = [
		frappe._dict(
			reference_code="H_NATURE",
			label="اقلام منظورشده در سطرهای فوق بر حسب ماهیت (بند ۹۸ استاندارد حسابداری ۱)",
			note="",
			amounts=[],
			bold=False,
			indent=0,
			heading=True,
			accounts=[],
		)
	]
	for code, nature, label in (
		("NAT_EMP", EMPLOYEE_BENEFITS, "هزینه مزایای کارکنان"),
		("NAT_DEP", DEPRECIATION, "استهلاک دارایی‌های ثابت مشهود"),
		("NAT_AMORT", AMORTISATION, "استهلاک دارایی‌های نامشهود"),
	):
		lines.append(
			frappe._dict(
				reference_code=code,
				label=label,
				note="",
				indent=1,
				bold=False,
				heading=False,
				amounts=[_scale(value, run.divisor) for value in totals[nature]],
				content=True,
				drill_only=True,
				accounts=[
					frappe._dict(account=account, account_number="", account_name=account, amounts=[])
					for account in sorted(set(accounts[nature]))
				],
			)
		)
	return lines


def _add_attribution(run):
	"""Attribute the result to owners of the parent and non-controlling interests.

	Iranian Accounting Standard 39 and Standard 1 paras 83 and 100: a consolidated statement
	shows who the period's result (or comprehensive income) belongs to. The figures come from
	the consolidation module, through the hook named in the Financial Reporting Profile
	doctype; they must add up to the result of each column.
	"""
	from rahparvaz.rah_parvaz.doctype.financial_reporting_profile.financial_reporting_profile import (
		CONSOLIDATION_HOOK,
	)

	hooks = frappe.get_hooks(CONSOLIDATION_HOOK)
	if not hooks:
		run.issues.append(
			_("The consolidated statement needs a consolidation module, which is not installed.")
		)
		return
	attribution = frappe.get_attr(hooks[-1])(run=run)
	result_code = "CI" if run.kind == "comprehensive_income" else "NP"
	owners, nci = attribution.get("owners") or [], attribution.get("nci") or []
	if len(owners) != len(run.columns) or len(nci) != len(run.columns):
		frappe.throw(
			_("The consolidation module returned an attribution that does not match the statement columns.")
		)
	for index, column in enumerate(run.columns):
		result = flt(run.exact.get(result_code, [0] * len(run.columns))[index])
		if abs(flt(owners[index]) + flt(nci[index]) - result) > TOLERANCE:
			run.issues.append(
				_("{0}: owners' and non-controlling shares ({1}) do not add up to the result ({2}).").format(
					column.label, f"{flt(owners[index]) + flt(nci[index]):,.0f}", f"{result:,.0f}"
				)
			)
	run.attribution = frappe._dict(owners=[flt(value) for value in owners], nci=[flt(value) for value in nci])
	position = (
		next(
			(index for index, line in enumerate(run.lines) if line.reference_code == result_code),
			len(run.lines) - 1,
		)
		+ 1
	)
	run.lines[position:position] = [
		frappe._dict(
			reference_code="H_ATTR",
			label="قابل انتساب به:",
			note="",
			amounts=[],
			bold=False,
			indent=0,
			heading=True,
			accounts=[],
		),
		frappe._dict(
			reference_code="ATTR_OWN",
			label="مالکان شرکت اصلی",
			note="",
			indent=1,
			bold=False,
			heading=False,
			amounts=[_scale(value, run.divisor) for value in run.attribution.owners],
			accounts=[],
			content=True,
		),
		frappe._dict(
			reference_code="ATTR_NCI",
			label="منافع فاقد حق کنترل",
			note="",
			indent=1,
			bold=False,
			heading=False,
			amounts=[_scale(value, run.divisor) for value in run.attribution.nci],
			accounts=[],
			content=True,
		),
	]


def _add_revenue_percentages(run):
	"""Each line of the year's total as a percentage of operating revenue (management view)."""
	keys = [column.key for column in run.columns]
	code = run.get("revenue_code") or "REV"
	if "total" not in keys or code not in run.exact:
		return
	index = keys.index("total")
	revenue = flt(run.exact[code][index])
	for line in run.lines:
		if line.heading or line.get("per_share") or not revenue or line.reference_code not in run.exact:
			continue
		line.percent = round(flt(run.exact[line.reference_code][index]) / revenue * 100)


def _add_changes(run):
	"""The change of the year's total from the year before, in percent (management view)."""
	keys = [column.key for column in run.columns]
	if "total" not in keys or "prior" not in keys:
		return
	current, prior = keys.index("total"), keys.index("prior")
	for line in run.lines:
		if line.heading or line.get("per_share") or line.reference_code not in run.exact:
			continue
		before = flt(run.exact[line.reference_code][prior])
		if before:
			line.change = round((flt(run.exact[line.reference_code][current]) - before) / abs(before) * 100)


def _has_content(lines, index):
	"""A heading is shown when an account line (or a deeper heading that is shown) sits under
	it, before the next heading of its level or a line indented less than it. Sub-totals alone
	do not keep a heading."""
	heading = lines[index]
	for position in range(index + 1, len(lines)):
		later = lines[position]
		if later.heading:
			if later.indent <= heading.indent:
				return False
			if _has_content(lines, position):
				return True
		elif later.indent < heading.indent:
			return False
		elif later.get("content") or later.get("per_share"):
			return True
	return False


def _scale(value, divisor):
	"""An amount in the statement unit, as a whole number: Iranian statements show no fractions."""
	return round(flt(value) / divisor)


def _account_amounts(run, context):
	"""{line: {account: amounts in the statement unit}}: each account of a line, rounded to the unit.

	The statement of financial position must also balance in every unit, so there the
	accounts of all its shown lines are rounded together, column by column (``_apportion``):
	their rounded balances add up to the rounded ledger, as their exact balances do.
	"""
	keys = [column.key for column in run.columns]
	exact, together = {}, []
	for processed in context.processed_rows:
		row = processed.row
		if not row.reference_code or not processed.account_details:
			continue
		exact[row.reference_code] = {
			account: data.get_ordered_values(keys, row.balance_type)
			for account, data in processed.account_details.items()
		}
		if (
			run.kind == BALANCE_SHEET
			and not row.hidden_calculation
			and row.reference_code not in layouts.CHECK_ROWS
		):
			together.append(row)
	amounts = {
		code: {
			account: [_scale(value, run.divisor) for value in values] for account, values in accounts.items()
		}
		for code, accounts in exact.items()
	}
	if not together:
		return amounts
	# Debit balances positive, so that every account is rounded in the same direction.
	items = [
		(row.reference_code, account, -1 if row.reverse_sign else 1)
		for row in together
		for account in exact[row.reference_code]
	]
	for index in range(len(keys)):
		rounded = _apportion(
			[flt(exact[code][account][index]) * sign / run.divisor for code, account, sign in items]
		)
		for (code, account, sign), value in zip(items, rounded, strict=True):
			amounts[code][account][index] = value * sign
	return amounts


def _apportion(values):
	"""Whole numbers, each less than one from its value, that add up to the rounded sum of the
	values (largest remainder): rounding each value alone could leave the sum off by several."""
	floors = [math.floor(value) for value in values]
	short = round(math.fsum(values)) - sum(floors)
	by_remainder = sorted(range(len(values)), key=lambda index: (floors[index] - values[index], index))
	for index in by_remainder[:short]:
		floors[index] += 1
	return floors


def _rounded_values(run, context, account_amounts=None):
	"""Accounts rounded to the unit; every amount above them is a sum of rounded amounts.

	The printed statement must foot in every unit, including its account breakdown, so an
	account line is the sum of its rounded accounts and a sub-total is computed from the
	printed lines above it, not rounded from the exact sub-total.
	"""
	from erpnext.accounts.doctype.financial_report_template.financial_report_engine import DependencyResolver

	if account_amounts is None:
		account_amounts = _account_amounts(run, context)
	by_code = {row.row.reference_code: row for row in context.processed_rows if row.row.reference_code}
	values = {}
	for row in DependencyResolver(run.template).get_processing_order():
		code = row.reference_code
		if not code or code not in by_code:
			continue
		if row.data_source == "Calculated Amount":
			values[code] = [
				_formula_value(row.calculation_formula, {key: value[index] for key, value in values.items()})
				* (-1 if row.reverse_sign else 1)
				for index in range(len(run.periods))
			]
		elif by_code[code].account_details:
			rounded = account_amounts[code].values()
			values[code] = [sum(amounts[index] for amounts in rounded) for index in range(len(run.columns))]
		else:
			values[code] = [_scale(value, run.divisor) for value in run.exact.get(code, [])]
	return values


def _formula_value(formula, lines):
	"""A layout formula on the rounded lines, evaluated as ERPNext's engine evaluates it.

	The engine has already evaluated it on the exact amounts and logged any error; like the
	engine, a formula that cannot be evaluated (such as a division by a zero line) gives 0.
	"""
	from erpnext.accounts.doctype.financial_report_template.financial_report_validation import (
		FORMULA_FUNCTIONS,
	)

	try:
		return flt(frappe.safe_eval(formula, eval_globals=None, eval_locals={**lines, **FORMULA_FUNCTIONS}))
	except Exception:
		return 0.0


def integrity_issues(run, context):
	"""What makes the statement wrong; shown with the statement, never ignored."""
	covered = _placed_accounts(context)
	issues = _counted_twice(covered)
	if not {"ACT_INCOME", "ACT_EXPENSE"} <= set(run.exact):
		issues.append(
			_(
				"The layout {0} has no control rows ACT_INCOME and ACT_EXPENSE, so the statement cannot be checked against the ledger."
			).format(run.template.name)
		)
		return issues
	# The discontinued line takes every account by design, so it does not place one.
	placed = {
		account for account, uses in covered.items() if any(scope != "Discontinued" for scope, _code in uses)
	}
	for index, column in enumerate(run.columns):
		# The control rows hold all income and expense under the statement's own filters
		# (cost center, project, finance book, dimensions) and restatements.
		ledger = flt(run.exact["ACT_INCOME"][index]) + flt(run.exact["ACT_EXPENSE"][index])
		statement = flt(run.exact.get("NP", [0] * len(run.columns))[index])
		if abs(statement - ledger) > TOLERANCE:
			missing = _unplaced_accounts(run, context, placed, index)
			detail = "، ".join(f"{account} ({flt(amount):,.0f})" for account, amount in missing[:20])
			issues.append(
				_(
					"Fiscal Year {0}: the statement result {1} differs from the ledger {2} by {3}. Accounts not placed in any line: {4}"
				).format(
					column.label,
					f"{statement:,.0f}",
					f"{ledger:,.0f}",
					f"{statement - ledger:,.0f}",
					detail or "-",
				)
			)
	return issues


def _counted_twice(covered):
	issues = []
	for account, uses in sorted(covered.items()):
		# An account belongs to one line per operation scope; a line for all operations
		# overlaps every scoped line.
		scopes = [scope for scope, _code in uses]
		if len(scopes) != len(set(scopes)) or ("" in scopes and len(scopes) > 1):
			issues.append(
				_("Account {0} is counted in more than one line: {1}.").format(
					account, ", ".join(code for _scope, code in uses)
				)
			)
	return issues


def balance_sheet_issues(run, context):
	"""What makes a financial position wrong: an account in no line or in two, or totals that
	do not balance. Checked on the exact balances of each column, before rounding.

	The ledger's balances by root type (the layout's control rows) must equal the statement's
	totals: all assets the total assets; all liabilities and equity, with the income and
	expense not yet closed into equity, the total equity and liabilities.
	"""
	covered = _placed_accounts(context)
	issues = _counted_twice(covered)
	required = {*layouts.BALANCE_CHECK_ROWS, "TA", "TLE"}
	if not required <= set(run.exact):
		issues.append(
			_(
				"The layout {0} lacks the rows {1}, so the statement cannot be checked against the ledger."
			).format(run.template.name, ", ".join(sorted(required - set(run.exact))))
		)
		return issues
	placed = set(covered)
	for index, column in enumerate(run.columns):
		amount = {code: flt(values[index]) for code, values in run.exact.items() if index < len(values)}
		sides = (
			(_("Total assets"), amount["TA"], ("ACT_ASSET",)),
			(_("Total equity and liabilities"), amount["TLE"], ("ACT_LIABILITY", "ACT_EQUITY", "ACT_RESULT")),
		)
		complete = True
		for label, statement, controls in sides:
			ledger = sum(amount[code] for code in controls)
			if abs(statement - ledger) <= TOLERANCE:
				continue
			complete = False
			missing = _unplaced_accounts(run, context, placed, index, controls)
			issues.append(
				_(
					"{0}: {1} {2} differ from the ledger {3} by {4}. Accounts not placed in any line: {5}"
				).format(
					column.label,
					label,
					f"{statement:,.0f}",
					f"{ledger:,.0f}",
					f"{statement - ledger:,.0f}",
					"، ".join(f"{account} ({flt(value):,.0f})" for account, value in missing[:20]) or "-",
				)
			)
		difference = amount["TA"] - amount["TLE"]
		if abs(difference) > TOLERANCE:
			issue = _(
				"{0}: total assets {1} do not equal total equity and liabilities {2} (difference {3})."
			).format(column.label, f"{amount['TA']:,.0f}", f"{amount['TLE']:,.0f}", f"{difference:,.0f}")
			if complete:
				issue += " " + _(
					"The ledger itself does not balance with these filters: a cost center, project or dimension filter can take only part of a document."
				)
			issues.append(issue)
	return issues


def integrity_warnings(run, context):
	"""What the statement includes but does not yet present as the standard asks."""
	warnings = []
	labels = layouts.line_labels(run.profile, run.template)
	keys = [column.key for column in run.columns]
	for processed in context.processed_rows:
		row = processed.row
		if row.data_source != "Account Data" or not row.get(REMAINING_FIELD) or row.hidden_calculation:
			continue
		used = []
		for account, data in (processed.account_details or {}).items():
			values = data.get_ordered_values(keys, row.balance_type)
			if any(abs(flt(value)) > TOLERANCE for value in values):
				used.append((account, values))
		if used:
			used.sort(key=lambda item: [-abs(flt(value)) for value in item[1]])
			# Each account with its amount in every column, current period first.
			detail = "، ".join(
				f"{account} ({' / '.join(f'{flt(value):,.0f}' for value in values)})"
				for account, values in used[:20]
			)
			warnings.append(
				_(
					"{0} accounts with postings are not classified for any line of this layout; until they are, they are shown as «{1}»: {2}"
				).format(len(used), labels.get(row.reference_code, row.display_name), detail)
			)
	return warnings


def _placed_accounts(context):
	"""{account: [(operation scope, line)]} of the shown account lines."""
	covered = {}
	for processed in context.processed_rows:
		row = processed.row
		if (
			row.data_source == "Account Data"
			and not row.hidden_calculation
			and row.reference_code not in layouts.CHECK_ROWS
		):
			for account in processed.account_details or {}:
				covered.setdefault(account, []).append((row.get(SCOPE_FIELD) or "", row.reference_code))
	return covered


def gl_result(company, from_date, to_date, filters=None):
	"""Income less expense straight from the GL, as a flow statement counts it."""
	return flt(
		frappe.db.sql(
			f"""select sum(gle.credit - gle.debit)
		from `tabGL Entry` gle inner join tabAccount account on account.name = gle.account
		where gle.company = %s and gle.is_cancelled = 0 and gle.posting_date between %s and %s
			and account.root_type in ('Income', 'Expense'){exclusion_sql(flow_excluded_kinds(filters or {}), "gle.")}{and_match_condition("GL Entry", "gle")}""",
			(company, from_date, to_date),
		)[0][0]
	)


def _unplaced_accounts(run, context, placed, index, controls=("ACT_INCOME", "ACT_EXPENSE")):
	"""Accounts of the control rows that no line places, with their amounts."""
	keys = [column.key for column in run.columns]
	details = context.raw_data.get("account_details") or {}
	amounts = {}
	for code in controls:
		row = next((row for row in context.template.rows if row.reference_code == code), None)
		for account, data in (details.get(code) or {}).items():
			if account not in placed:
				amounts[account] = flt(data.get_ordered_values(keys, row.balance_type)[index])
	return sorted(
		((account, amount) for account, amount in amounts.items() if abs(amount) > TOLERANCE),
		key=lambda item: -abs(item[1]),
	)


@frappe.whitelist()
def default_fiscal_year(company):
	"""The company's latest fiscal year that has ended, or else its current one."""
	from erpnext.accounts.utils import get_fiscal_year

	frappe.get_doc("Company", company).check_permission("read")
	today = getdate()
	for name, end in frappe.get_all(
		"Fiscal Year",
		filters={"disabled": 0, "year_end_date": ("<", today)},
		fields=["name", "year_end_date"],
		order_by="year_end_date desc",
		as_list=True,
	):
		# The company's own year for that date, as ERPNext resolves it.
		if (get_fiscal_year(end, company=company, raise_on_missing=False) or [None])[0] == name:
			return name
	current = get_fiscal_year(today, company=company, raise_on_missing=False)
	return current[0] if current else None


def period_heading(year):
	"""«سال مالی منتهی به ۱۴۰۴/۰۳/۳۱»."""
	return f"سال مالی منتهی به {format_jalali(year.year_end_date)}".translate(
		str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
	)
