"""صورت سود و زیان / صورت درآمد و هزینه in the Iranian statutory layout."""

from urllib.parse import quote

import frappe
from erpnext.accounts.doctype.financial_report_template.financial_report_engine import (
	get_xlsx_styles,  # Frappe report export hook
)
from frappe import _
from frappe.utils import escape_html, flt

from rahparvaz.financial_reporting import layouts
from rahparvaz.financial_reporting.statements import (
	BALANCE_SHEET,
	BOOKS,
	FOOTER,
	INTERIM,
	KOL,
	MANAGEMENT,
	MOEIN,
	PERIOD,
	UNIT_LABELS,
	_persian,
	detail_level,
	period_heading,
	run_statement,
)
from rahparvaz.localization.calendar import MONTH_NAMES, format_jalali, to_jalali

# Lines summarised above the statement and drawn in its chart, when the layout has them.
SUMMARY_LINES = ("REV", "GP", "OP", "NP")
BOOK_SUMMARY_LINES = ("TOTAL_INCOME", "TOTAL_EXPENSE", "NP")


def execute(filters=None):
	run = run_statement(filters, "profit_and_loss")
	return get_columns(run), get_data(run, filters), get_message(run), get_chart(run), get_summary(run)


def get_columns(run):
	columns = [{"fieldname": "label", "label": "شرح", "fieldtype": "Data", "width": 420}]
	if run.view != MANAGEMENT and run.get("basis") != BOOKS:
		columns.append(
			{"fieldname": "note", "label": "یادداشت", "fieldtype": "Data", "width": 80, "align": "center"}
		)
	for index, column in enumerate(run.columns):
		restated = (
			column.full_year
			and column.fiscal_year != run.years[0].name
			and column.fiscal_year in run.restated
		)
		columns.append(
			{
				"fieldname": f"period_{index}",
				"label": column.label + (" (تجدید ارائه شده)" if restated else ""),
				"fieldtype": "Float",
				"precision": 0,
				"width": 130 if run.view == MANAGEMENT else 190,
				"from_date": str(column.from_date),
				"to_date": str(column.to_date),
			}
		)
	if run.view == MANAGEMENT:
		columns.append(
			{"fieldname": "percent", "label": "درصد از درآمد", "fieldtype": "Percent", "width": 110}
		)
		if any(column.key == "prior" for column in run.columns):
			columns.append(
				{"fieldname": "change", "label": "درصد تغییر", "fieldtype": "Percent", "width": 110}
			)
	return columns


def get_data(run, filters=None):
	level = detail_level(filters)
	data = []
	for line in run.lines:
		row = {
			"label": line.label,
			"note": line.note,
			"reference_code": line.reference_code,
			"indent": line.indent,
			"bold": 1 if line.bold else 0,
			"is_heading": 1 if line.heading else 0,
			"per_share": 1 if line.get("per_share") else 0,
			"percent": line.get("percent"),
			"change": line.get("change"),
			"accounts": [detail.account for detail in line.accounts],
			"group_account": line.get("group_account") or "",
		}
		for index, value in enumerate(line.amounts):
			row[f"period_{index}"] = value
		data.append(row)
		if level and not line.get("drill_only"):
			data.extend(_account_rows(line, level, len(line.amounts)))
	return data


def _account_rows(line, level, width):
	"""The line's accounts under their Kol: the Kol totals, and with them the Moein accounts."""
	groups = {}
	for detail in line.accounts:
		groups.setdefault(detail.parent_account or "", []).append(detail)
	rows = []
	for parent in sorted(groups, key=_account_sort_key):
		details = groups[parent]
		kol = {
			"label": _account_label(parent) if parent else "-",
			"indent": line.indent + 1,
			"is_account": 1,
			"is_kol": 1,
			"accounts": [detail.account for detail in details],
		}
		for index in range(width):
			kol[f"period_{index}"] = sum(
				flt(detail.amounts[index]) for detail in details if index < len(detail.amounts)
			)
		rows.append(kol)
		if level == MOEIN:
			for detail in details:
				moein = {
					"label": _account_title(detail.account_number, detail.account_name),
					"indent": line.indent + 2,
					"is_account": 1,
					"accounts": [detail.account],
				}
				for index, value in enumerate(detail.amounts):
					moein[f"period_{index}"] = value
				rows.append(moein)
	return rows


def _account_sort_key(name):
	number = frappe.get_cached_value("Account", name, "account_number") if name else ""
	return (number or "", name)


def _account_label(name):
	number, title = frappe.get_cached_value("Account", name, ["account_number", "account_name"]) or ("", name)
	return _account_title(number, title or name)


def _account_title(number, name):
	"""«number - name», without the stray spaces account names are often entered with."""
	name = (name or "").strip()
	return f"{number.strip()} - {name}" if (number or "").strip() else name


def get_message(run):
	"""The statement heading (as on the printed statement), and what needs attention."""
	phrase = "برای " + period_heading(run.years[0])
	if run.kind == BALANCE_SHEET:
		phrase = "به تاریخ " + run.columns[0].label
	elif run.view == INTERIM:
		latest = next((column for column in run.columns if column.key == "ytd"), run.columns[0])
		phrase = "صورت میان‌دوره‌ای – برای " + latest.label
	elif run.view == MANAGEMENT:
		phrase = "گزارش مدیریتی – " + period_heading(run.years[0])
	elif run.view == PERIOD:
		phrase = "برای " + run.columns[0].label
	parts = [
		'<div class="rahparvaz-statement-heading" style="text-align:center;line-height:1.9">',
		f"<div><b>{escape_html(run.company)}</b></div>",
		f"<div><b>{escape_html(run.title)}</b></div>",
		f"<div>{escape_html(phrase)}</div>",
		f"<div>(مبالغ به {escape_html(UNIT_LABELS[run.unit])})</div>",
		"</div>",
	]
	if run.profile.get("is_default") and run.get("basis") != BOOKS:
		link = f"/app/financial-reporting-profile/new?company={quote(run.company)}"
		profile = run.profile
		unit = UNIT_LABELS[profile.reporting_unit or "Million Rial"]
		settings = (
			_("This statement uses the default settings: amounts in {0}.").format(unit)
			if run.kind == BALANCE_SHEET
			else _("This statement uses the default settings: {0}, expenses {1}, amounts in {2}.").format(
				_(profile.entity_type or layouts.FOR_PROFIT).lower(),
				_(profile.expense_analysis or "By Function").lower(),
				unit,
			)
		)
		parts.append(
			f'<div class="text-muted" style="text-align:center">{escape_html(settings)}'
			f' <a href="{link}">{escape_html(_("Create a Financial Reporting Profile to change them."))}</a></div>'
		)
	if len(run.years) < 2 and frappe.utils.cint(run.filters.get("comparative", 1)):
		parts.append(
			f'<div class="text-muted">{escape_html(_("No previous fiscal year exists for this company; the comparative column is not shown."))}</div>'
		)
	if run.issues:
		parts.append('<div class="alert alert-danger" style="margin-top:8px">')
		parts.append(f"<b>{escape_html(_('This statement is incomplete'))}</b><ul>")
		parts.extend(f"<li>{escape_html(issue)}</li>" for issue in run.issues)
		parts.append("</ul></div>")
	if run.get("warnings"):
		# The review covers the performance statements; balance-sheet accounts are classified
		# in the chart of accounts.
		link = (
			f"/app/account/view/tree?company={quote(run.company)}"
			if run.kind == BALANCE_SHEET
			else f"/app/query-report/Account Classification Review?company={quote(run.company)}&level={KOL}&only_issues=1"
		)
		parts.append('<div class="alert alert-warning" style="margin-top:8px">')
		parts.append(f"<b>{escape_html(_('This statement needs attention'))}</b><ul>")
		parts.extend(f"<li>{escape_html(warning)}</li>" for warning in run.warnings)
		parts.append(
			f'</ul><a href="{escape_html(link)}">{escape_html(_("Review the classification of accounts"))}</a></div>'
		)
	parts.append(f'<div class="text-muted" style="text-align:center">{escape_html(FOOTER)}</div>')
	return "".join(parts)


def _summary_lines(run):
	lines = {line.reference_code: line for line in run.lines if line.reference_code and not line.heading}
	codes = run.get("summary_codes") or (BOOK_SUMMARY_LINES if run.get("basis") == BOOKS else SUMMARY_LINES)
	return [lines[code] for code in codes if code in lines]


def _chart_columns(run):
	"""The columns a chart compares, oldest first: the months or quarters of the management
	view, else each period after its comparative (and the year-to-date after the quarter)."""
	if run.view == MANAGEMENT:
		return [index for index, column in enumerate(run.columns) if column.key.startswith("m")]
	return sorted(
		range(len(run.columns)),
		key=lambda index: (run.columns[index].key.startswith("ytd"), run.columns[index].from_date),
	)


def chart_label(run, column):
	"""A short name for a column on the chart's axis, which has room for a few letters per
	column: the headings would be cut to the same few words."""
	start, end = to_jalali(column.from_date), to_jalali(column.to_date)
	if run.view == MANAGEMENT:
		return (
			column.label
			if column.to_date != column.from_date and (end.month - start.month) % 12 > 0
			else MONTH_NAMES[start.month - 1]
		)
	ending = _persian(format_jalali(column.to_date))
	if run.view == INTERIM:
		months = (end.year * 12 + end.month) - (start.year * 12 + start.month) + 1
		return f"{_persian(months)} ماهه {ending}"
	if run.view == PERIOD:
		return f"{_persian(format_jalali(column.from_date))} تا {ending}"
	return ending


def get_chart(run):
	lines, indexes = _summary_lines(run), _chart_columns(run)
	if not lines or not indexes:
		return None
	return {
		"data": {
			"labels": [chart_label(run, run.columns[index]) for index in indexes],
			# Expenses are drawn as an amount, above the axis, beside income and the result.
			"datasets": [
				{
					"name": line.label,
					"values": [
						round(
							abs(flt(line.amounts[index]))
							if line.reference_code == "TOTAL_EXPENSE"
							else flt(line.amounts[index])
						)
						for index in indexes
					],
				}
				for line in lines
			],
		},
		"type": "line" if run.view == MANAGEMENT else "bar",
		"fieldtype": "Float",
	}


def get_summary(run):
	"""The current period's main results, in the statement unit."""
	index = next((index for index, column in enumerate(run.columns) if column.key == "total"), 0)
	summary = []
	for line in _summary_lines(run):
		value = flt(line.amounts[index]) if index < len(line.amounts) else 0
		# Zero is a dash, as in the statement.
		text = _persian(f"{abs(value):,.0f}".replace(",", "٬")) if round(value) else "-"
		summary.append(
			{
				"label": line.label,
				"datatype": "Data",
				"value": f"({text})" if value < 0 else text,
				"indicator": "Red" if value < 0 else ("Green" if line.reference_code == "NP" else "Blue"),
			}
			if line.reference_code != "TOTAL_EXPENSE"
			else {
				# Expenses are shown as an amount, not as a loss.
				"label": line.label,
				"datatype": "Data",
				"value": text,
				"indicator": "Orange",
			}
		)
	return summary
