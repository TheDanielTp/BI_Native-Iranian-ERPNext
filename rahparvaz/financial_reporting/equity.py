"""صورت تغییرات در حقوق مالکانه: the statement of changes in equity (Iranian Accounting Standard 1; the Audit Organization's
model statements). HK-A24 in docs/hamkaran_gap_analysis.md.

Columns are the equity components, rows the year's movements:

* **Components** are the Equity account categories: capital, capital increase in progress, share premium, treasury shares, legal
  reserve, other reserves and retained earnings, and each other-comprehensive-income category (revaluation surplus and the rest).
  An equity account without one goes to an "unclassified" column, and the statement says so. Of ERPNext's own two equity
  categories, Share Capital is capital; Reserves and Surplus holds several components at once, so it keeps a column of its own
  and the statement names its accounts.
* **Balances** follow the Statement of Financial Position: a closing document (اختتامیه) counts from the company's next opening
  document on, the documents that close income and expense never count, and memorandum accounts never reach the ledger. The
  retained-earnings column adds every year's income and expense, so a closed and an unclosed year show the same figures.
* **Rows**: each equity movement of a year is placed by its voucher (``row_of``). The restatement of the comparative year comes from
  Comparative Restatement. "Other changes" holds whatever is left, so every column's opening plus its rows is its closing.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from rahparvaz.accounting.document_kinds import (
	ACCOUNT_CLOSING_ENTRY,
	CLOSING_ENTRY,
	PERIOD_CLOSING_VOUCHER,
	reopening_dates,
)
from rahparvaz.financial_reporting import layouts
from rahparvaz.financial_reporting.classification import shipped_categories
from rahparvaz.financial_reporting.statements import TOLERANCE, UNITS, _scale, statement_years
from rahparvaz.localization.calendar import format_jalali
from rahparvaz.rah_parvaz.doctype.financial_reporting_profile.financial_reporting_profile import (
	get_reporting_profile,
)

CAPITAL, CAPITAL_IN_PROGRESS, PREMIUM, TREASURY = "سرمایه", "افزایش سرمایه در جریان", "صرف سهام", "سهام خزانه"
LEGAL_RESERVE, OTHER_RESERVES, RETAINED = "اندوخته قانونی", "سایر اندوخته‌ها", "سود (زیان) انباشته"
# The model statement's order; the other-comprehensive-income components come between the reserves and retained earnings.
LEADING = (CAPITAL, CAPITAL_IN_PROGRESS, PREMIUM, TREASURY, LEGAL_RESERVE, OTHER_RESERVES)
UNCLASSIFIED = "unclassified"
UNCLASSIFIED_LABEL = "اقلام طبقه‌بندی‌نشده"
# ERPNext's own equity categories, which its charts and many companies use. The second mixes share premium, the reserves and
# retained earnings, which Standard 1 shows apart.
ERPNEXT_CAPITAL, ERPNEXT_RESERVES = "Share Capital", "Reserves and Surplus"
ERPNEXT_RESERVES_LABEL = "اندوخته‌ها و سود انباشته (تفکیک‌نشده)"
COMPONENT_LABELS = {UNCLASSIFIED: UNCLASSIFIED_LABEL, ERPNEXT_RESERVES: ERPNEXT_RESERVES_LABEL}
# Credits to these from outside equity are shareholders' resources: a capital issue.
ISSUE_COMPONENTS = (CAPITAL, CAPITAL_IN_PROGRESS, PREMIUM)

OPENING, RESTATED, CLOSING = "opening", "restated", "closing"
PROFIT, OCI, COMPREHENSIVE = "profit", "oci", "comprehensive"
ISSUE, TREASURY_ROW, DIVIDENDS, TRANSFERS, OTHER = "issue", "treasury", "dividends", "transfers", "other"
MOVEMENTS = (PROFIT, OCI, ISSUE, TREASURY_ROW, DIVIDENDS, TRANSFERS, OTHER)
LABELS = {
	PROFIT: "سود (زیان) خالص",
	OCI: "سایر اقلام سود و زیان جامع پس از کسر مالیات",
	COMPREHENSIVE: "سود (زیان) جامع",
	ISSUE: "افزایش سرمایه",
	TREASURY_ROW: "خرید و فروش سهام خزانه",
	DIVIDENDS: "سود سهام مصوب",
	TRANSFERS: "انتقال بین اقلام حقوق مالکانه",
	OTHER: "سایر تغییرات",
}
RESTATEMENT_LABELS = {
	"Correction of an Error": "اصلاح اشتباهات",
	"Change in Accounting Policy": "تغییر در رویه حسابداری",
	"Reclassification": "تجدید طبقه‌بندی",
}
TITLE = "صورت تغییرات در حقوق مالکانه"
# Share Capital Movement types that say what an entry is; the others are placed by their rows. A bonus issue is a capital
# increase from reserves or retained earnings: the model statement shows it on the capital increase row.
SHARE_MOVEMENT_ROWS = {
	"Issue": ISSUE,
	"Bonus Issue": ISSUE,
	"Treasury Purchase": TREASURY_ROW,
	"Treasury Sale": TREASURY_ROW,
}

# Rows of the documents that close income and expense never count; neither do opening and closing documents as activity.
NOT_ACCOUNT_CLOSING_SQL = f"coalesce(gle.voucher_subtype, '') != '{ACCOUNT_CLOSING_ENTRY}' and gle.voucher_type != '{PERIOD_CLOSING_VOUCHER}'"
ACTIVITY_SQL = (
	f"{NOT_ACCOUNT_CLOSING_SQL} and coalesce(gle.is_opening, 'No') != 'Yes'"
	f" and coalesce(gle.voucher_subtype, '') != '{CLOSING_ENTRY}'"
)


# --- Components -------------------------------------------------------------------------------------------------------------


def oci_components():
	"""The shipped other-comprehensive-income categories, in their shipped order."""
	return [
		row["account_category_name"]
		for row in shipped_categories()
		if row["root_type"] == "Equity" and row["account_category_name"] not in (*LEADING, RETAINED)
	]


def component_order(found):
	"""The model statement's column order for the components in ``found``: a company's own categories before retained
	earnings, unclassified last."""
	known = [*LEADING, *oci_components()]
	own = sorted(component for component in found if component not in (*known, RETAINED, UNCLASSIFIED))
	order = [*known, *own, RETAINED, UNCLASSIFIED]
	return [component for component in order if component in found]


def equity_components(company):
	"""{account: component} of the company's equity ledger accounts."""
	categories = {
		name: CAPITAL if name == ERPNEXT_CAPITAL else name
		for name in frappe.get_all("Account Category", filters={"root_type": "Equity"}, pluck="name")
	}
	return {
		row.name: categories.get(row.account_category, UNCLASSIFIED)
		for row in frappe.get_all(
			"Account",
			filters={"company": company, "root_type": "Equity", "is_group": 0},
			fields=["name", "account_category", "is_memorandum"],
		)
		if not cint(row.is_memorandum)
	}


def _component(account, root_type, components):
	if root_type == "Equity":
		return components.get(account)
	# Income and expense accumulate in retained earnings, closed or not.
	return RETAINED if root_type in ("Income", "Expense") else None


def _add(target, component, amount):
	if component is not None:
		target[component] = target.get(component, 0.0) + flt(amount)


# --- Balances and movements -------------------------------------------------------------------------------------------------


def latest_reopening(company, day):
	dates = [date for date in reopening_dates(company) if date <= getdate(day)]
	return dates[-1] if dates else getdate("1900-01-01")


def balances(company, day, components, start=False):
	"""{component: credit - debit} at the end of ``day``, or at its start after its opening documents (``start``).

	As on the Statement of Financial Position, a closing document counts from the company's next opening document on, so a
	year-end balance is the balance before the closing."""
	day = getdate(day)
	dated = (
		"(gle.posting_date < %(day)s or (gle.posting_date = %(day)s and gle.is_opening = 'Yes'))"
		if start
		else "gle.posting_date <= %(day)s"
	)
	rows = frappe.db.sql(
		f"""select gle.account, account.root_type, sum(gle.credit - gle.debit)
		from `tabGL Entry` gle inner join `tabAccount` account on account.name = gle.account
		where gle.company = %(company)s and gle.is_cancelled = 0 and account.root_type in ('Equity', 'Income', 'Expense')
			and {dated} and {NOT_ACCOUNT_CLOSING_SQL}
			and (coalesce(gle.voucher_subtype, '') != '{CLOSING_ENTRY}' or gle.posting_date <= %(reopened)s)
		group by gle.account, account.root_type""",
		{"company": company, "day": day, "reopened": latest_reopening(company, day)},
	)
	out = {}
	for account, root_type, amount in rows:
		_add(out, _component(account, root_type, components), amount)
	return out


def profit(company, from_date, to_date):
	"""The year's income less expense, from its own activity."""
	return flt(
		frappe.db.sql(
			f"""select sum(gle.credit - gle.debit)
			from `tabGL Entry` gle inner join `tabAccount` account on account.name = gle.account
			where gle.company = %(company)s and gle.is_cancelled = 0 and account.root_type in ('Income', 'Expense')
				and gle.posting_date between %(from_date)s and %(to_date)s and {ACTIVITY_SQL}""",
			{"company": company, "from_date": from_date, "to_date": to_date},
		)[0][0]
	)


def equity_vouchers(company, from_date, to_date):
	"""{(voucher_type, voucher_no): [(account, root_type, credit - debit)]} of the year's own vouchers that move equity, with all
	their rows."""
	rows = frappe.db.sql(
		f"""select gle.voucher_type, gle.voucher_no, gle.account, account.root_type, sum(gle.credit - gle.debit)
		from `tabGL Entry` gle inner join `tabAccount` account on account.name = gle.account
		inner join (
			select distinct gle.voucher_type, gle.voucher_no
			from `tabGL Entry` gle inner join `tabAccount` account on account.name = gle.account
			where gle.company = %(company)s and gle.is_cancelled = 0 and account.root_type = 'Equity'
				and gle.posting_date between %(from_date)s and %(to_date)s and {ACTIVITY_SQL}
		) moved on moved.voucher_type = gle.voucher_type and moved.voucher_no = gle.voucher_no
		where gle.company = %(company)s and gle.is_cancelled = 0 and gle.posting_date between %(from_date)s and %(to_date)s
			and {ACTIVITY_SQL}
		group by gle.voucher_type, gle.voucher_no, gle.account, account.root_type""",
		{"company": company, "from_date": from_date, "to_date": to_date},
	)
	vouchers = {}
	for voucher_type, voucher_no, account, root_type, amount in rows:
		vouchers.setdefault((voucher_type, voucher_no), []).append((account, root_type, flt(amount)))
	return vouchers


def share_movement_rows(company):
	"""{Journal Entry: row} of the entries a Share Capital Movement names as an issue or a treasury-share movement."""
	return {
		row.reference_journal_entry: SHARE_MOVEMENT_ROWS[row.movement_type]
		for row in frappe.get_all(
			"Share Capital Movement",
			filters={"company": company, "reference_journal_entry": ("is", "set")},
			fields=["reference_journal_entry", "movement_type"],
		)
		if row.movement_type in SHARE_MOVEMENT_ROWS
	}


def row_of(component, amount, outside, named=None):
	"""The row an equity amount of a voucher goes to.

	``outside`` holds the voucher's other rows by root type, ``named`` the row a Share Capital Movement gives the voucher."""
	if named:
		return named
	outside = {root: value for root, value in outside.items() if abs(value) >= TOLERANCE}
	if not outside:
		return TRANSFERS
	if component in oci_components():
		return OCI
	if component == TREASURY:
		return TREASURY_ROW
	if component in ISSUE_COMPONENTS and amount > 0:
		return ISSUE
	if amount < 0 and set(outside) == {"Liability"}:
		return DIVIDENDS
	return OTHER


def _credits_capital_from_equity(rows, outside, components):
	"""Capital credited from other equity (capital increase in progress registered, reserves or retained earnings capitalised):
	a capital increase, not a transfer."""
	if any(abs(amount) >= TOLERANCE for amount in outside.values()):
		return False
	return any(
		root_type == "Equity" and components.get(account) == CAPITAL and amount >= TOLERANCE
		for account, root_type, amount in rows
	)


def movements(company, year, components, skip=()):
	"""{row: {component: amount}} of a year's own movements, and the vouchers placed on "other changes"."""
	named = share_movement_rows(company)
	out = {row: {} for row in MOVEMENTS}
	_add(out[PROFIT], RETAINED, profit(company, year.year_start_date, year.year_end_date))
	unplaced = []
	for voucher, rows in equity_vouchers(company, year.year_start_date, year.year_end_date).items():
		if voucher in skip:
			continue
		outside = {}
		for _account, root_type, amount in rows:
			if root_type != "Equity":
				outside[root_type] = outside.get(root_type, 0.0) + amount
		given = named.get(voucher[1]) if voucher[0] == "Journal Entry" else None
		if not given and _credits_capital_from_equity(rows, outside, components):
			given = ISSUE
		for account, root_type, amount in rows:
			if root_type != "Equity" or account not in components:
				continue
			component = components[account]
			row = row_of(component, amount, outside, given)
			_add(out[row], component, amount)
			if row == OTHER and voucher not in unplaced:
				unplaced.append(voucher)
	return out, unplaced


# --- Restatement ------------------------------------------------------------------------------------------------------------


def restatements(company, restated_year, following_year, components):
	"""The submitted Comparative Restatements of ``restated_year``: their effect on its result (the lines), and their correction
	entries' effect on equity, recorded in ``following_year``."""
	out = []
	for doc in frappe.get_all(
		"Comparative Restatement",
		filters={"company": company, "fiscal_year": restated_year.name, "docstatus": 1},
		fields=["name", "reason", "correction_journal_entry"],
		order_by="name",
	):
		result = flt(
			frappe.db.sql(
				"select sum(amount) from `tabComparative Restatement Line` where parent = %s and parenttype = %s",
				(doc.name, "Comparative Restatement"),
			)[0][0]
		)
		effect, recorded = {}, False
		if doc.correction_journal_entry:
			for account, amount in frappe.db.sql(
				"""select gle.account, sum(gle.credit - gle.debit)
				from `tabGL Entry` gle inner join `tabAccount` account on account.name = gle.account
				where gle.voucher_type = 'Journal Entry' and gle.voucher_no = %s and gle.is_cancelled = 0
					and gle.posting_date between %s and %s and account.root_type = 'Equity'
				group by gle.account""",
				(doc.correction_journal_entry, following_year.year_start_date, following_year.year_end_date),
			):
				recorded = True
				_add(effect, components.get(account), amount)
		out.append(
			frappe._dict(
				name=doc.name,
				reason=doc.reason,
				result=result,
				effect=effect,
				voucher=("Journal Entry", doc.correction_journal_entry) if recorded else None,
			)
		)
	return out


# --- The statement ----------------------------------------------------------------------------------------------------------


def _sum(*parts):
	out = {}
	for part in parts:
		for component, amount in part.items():
			_add(out, component, amount)
	return out


def _difference(closing, opening, rows):
	return _sum(closing, {component: -amount for component, amount in _sum(opening, *rows).items()})


def _row(key, label, figures, bold=False, year=None):
	return frappe._dict(key=key, label=label, figures=figures, bold=bold, year=year)


def _date_label(day):
	return f"مانده در {format_jalali(day)}"


def _year_rows(company, year, components, opening, fixes=(), split_result=False, skip=()):
	"""The rows of one year: opening, restatement, the movements and closing, and the vouchers on "other changes".

	``split_result``: the year is the restated comparative, so each restatement's lines go to its result row and the rest of the
	correction restates its opening."""
	rows = [_row(OPENING, _date_label(year.year_start_date), opening, bold=True, year=year.name)]
	moved, unplaced = movements(company, year, components, skip)
	effects = []
	for fix in fixes:
		effect = dict(fix.effect)
		if split_result:
			_add(effect, RETAINED, -fix.result)
			_add(moved[PROFIT], RETAINED, fix.result)
		label = RESTATEMENT_LABELS.get(fix.reason, fix.reason or "")
		rows.append(_row(f"restatement:{fix.name}", label, effect, year=year.name))
		effects.append(effect)
	start = _sum(opening, *effects)
	if effects:
		rows.append(
			_row(
				RESTATED,
				f"مانده تجدید ارائه‌شده در {format_jalali(year.year_start_date)}",
				start,
				True,
				year.name,
			)
		)
	closing = balances(company, year.year_end_date, components)
	if split_result:
		# The books record the correction in the following year; the restated comparative closes as if it had been made.
		closing = _sum(closing, *(fix.effect for fix in fixes))
	moved[OTHER] = _sum(moved[OTHER], _difference(closing, start, [moved[row] for row in MOVEMENTS]))
	for key in MOVEMENTS:
		if key == OCI:
			rows.append(_row(OCI, LABELS[OCI], moved[OCI], year=year.name))
			rows.append(
				_row(
					COMPREHENSIVE,
					LABELS[COMPREHENSIVE],
					_sum(moved[PROFIT], moved[OCI]),
					bold=True,
					year=year.name,
				)
			)
		else:
			rows.append(_row(key, LABELS[key], moved[key], year=year.name))
	rows.append(_row(CLOSING, _date_label(year.year_end_date), closing, bold=True, year=year.name))
	return rows, unplaced


def build(filters):
	"""The statement for ``filters`` (company, fiscal_year, comparative, unit): its columns, rows and what needs attention."""
	filters = frappe._dict(filters or {})
	company = filters.get("company")
	if not company:
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", company).check_permission("read")
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)
	profile = get_reporting_profile(company)
	every = statement_years(company, filters.get("fiscal_year"), comparative=True)
	current = every[0]
	prior = every[1] if len(every) > 1 else None
	comparative = bool(prior) and cint(filters.get("comparative", 1))
	components = equity_components(company)
	fixes = restatements(company, prior, current, components) if prior else []
	skip = {fix.voucher for fix in fixes if fix.voucher}

	rows, unplaced = [], []
	if comparative:
		block, other = _year_rows(
			company,
			prior,
			components,
			balances(company, prior.year_start_date, components, start=True),
			fixes,
			split_result=True,
		)
		rows += block
		unplaced += other
		block, other = _year_rows(company, current, components, block[-1].figures, skip=skip)
		rows += block[1:]  # the comparative closing is the current year's opening
	else:
		block, other = _year_rows(
			company,
			current,
			components,
			balances(company, current.year_start_date, components, start=True),
			fixes,
			skip=skip,
		)
		rows += block
	unplaced += other

	if profile.entity_type == layouts.NON_PROFIT:
		for row in rows:
			if row.key == PROFIT:
				row.label = layouts.NON_PROFIT_LABELS["NP"]
	unit = filters.get("unit") or profile.reporting_unit or "Million Rial"
	return _present(
		frappe._dict(
			company=company,
			profile=profile,
			title=TITLE,
			years=[current, prior] if comparative else [current],
			unit=unit,
			divisor=UNITS[unit],
			rows=rows,
			unplaced=unplaced,
			fixes=fixes,
			components=components,
		)
	)


def _present(run):
	"""Drop empty rows and columns, scale to the unit, and foot each closing as the sum of its rounded rows."""
	found = {
		component for row in run.rows for component, amount in row.figures.items() if abs(amount) >= TOLERANCE
	}
	found.add(RETAINED)
	run.columns = component_order(found)
	keep_always = {OPENING, RESTATED, CLOSING, PROFIT}
	shown = {
		row.key
		for row in run.rows
		if row.key in keep_always or any(abs(amount) >= TOLERANCE for amount in row.figures.values())
	}
	if OCI in shown:
		shown.add(COMPREHENSIVE)
	else:
		shown.discard(COMPREHENSIVE)

	running, last, out = None, {}, []
	for row in run.rows:
		row.exact = {component: flt(row.figures.get(component)) for component in run.columns}
		if row.key in (RESTATED, CLOSING) or (row.key == OPENING and running is not None):
			values = dict(running)
		elif row.key == COMPREHENSIVE:
			values = {component: last[PROFIT][component] + last[OCI][component] for component in run.columns}
		else:
			values = {component: _scale(row.exact[component], run.divisor) for component in run.columns}
			running = (
				dict(values)
				if running is None
				else {component: running[component] + values[component] for component in run.columns}
			)
		last[row.key] = values
		row.amounts, row.total = values, sum(values.values())
		if row.key in shown or row.key.startswith("restatement:"):
			out.append(row)
	run.rows = out
	run.warnings = _warnings(run)
	return run


def _warnings(run):
	warnings = []
	mixed = [account for account, component in run.components.items() if component == ERPNEXT_RESERVES]
	if ERPNEXT_RESERVES in run.columns and mixed:
		warnings.append(
			"دسته‌بندی این حساب‌ها صرف سهام، اندوخته‌ها و سود انباشته را با هم دارد و در ستون «{0}» آمده‌اند؛ برای نمایش جداگانه، "
			"«دسته‌بندی حساب» هر یک را در فرم همان حساب تعیین کنید: {1}".format(
				ERPNEXT_RESERVES_LABEL, "، ".join(mixed[:10])
			)
		)
	accounts = [account for account, component in run.components.items() if component == UNCLASSIFIED]
	if UNCLASSIFIED in run.columns and accounts:
		warnings.append(
			"این حساب‌های حقوق مالکانه طبقه‌بندی نشده‌اند و در ستون «{0}» آمده‌اند: {1}".format(
				UNCLASSIFIED_LABEL, "، ".join(accounts[:10])
			)
		)
	for fix in run.fixes:
		if not fix.voucher:
			warnings.append(
				"تجدید ارائه {0} سند اصلاحی در سال جاری ندارد؛ سود سال مقایسه‌ای تجدید ارائه شده و مانده ابتدای آن به همان اندازه "
				"اصلاح شده است.".format(fix.name)
			)
	if run.unplaced:
		names = "، ".join(voucher_no for _type, voucher_no in run.unplaced[:5])
		warnings.append(f"این اسناد در سطر مشخصی جای نگرفتند و در «{LABELS[OTHER]}» آمده‌اند: {names}")
	return warnings
