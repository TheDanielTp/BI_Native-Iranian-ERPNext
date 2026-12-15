"""صورت تغییرات در حقوق مالکانه (Iranian Accounting Standard 1): built by ``financial_reporting/equity.py``."""

from frappe.utils import escape_html

from rahparvaz.financial_reporting.equity import PROFIT, UNCLASSIFIED, UNCLASSIFIED_LABEL, build
from rahparvaz.financial_reporting.statements import FOOTER, UNIT_LABELS, period_heading


def execute(filters=None):
	run = build(filters)
	return get_columns(run), get_data(run), get_message(run)


def get_columns(run):
	columns = [{"fieldname": "label", "label": "شرح", "fieldtype": "Data", "width": 320}]
	for index, component in enumerate(run.columns):
		columns.append(
			{
				"fieldname": f"component_{index}",
				"label": UNCLASSIFIED_LABEL if component == UNCLASSIFIED else component,
				"fieldtype": "Float",
				"precision": 0,
				"width": 150,
			}
		)
	columns.append(
		{"fieldname": "total", "label": "جمع کل", "fieldtype": "Float", "precision": 0, "width": 160}
	)
	return columns


def get_data(run):
	years = {year.name: year for year in run.years}
	data = []
	for row in run.rows:
		if row.key == PROFIT:
			# The model statement heads each year's changes.
			data.append(
				{"label": f"تغییرات حقوق مالکانه در {period_heading(years[row.year])}", "is_heading": 1}
			)
		item = {"label": row.label, "bold": 1 if row.bold else 0, "total": row.total, "row_key": row.key}
		for index, component in enumerate(run.columns):
			item[f"component_{index}"] = row.amounts[component]
		data.append(item)
	return data


def get_message(run):
	"""The heading as on the printed statement, and what needs attention."""
	parts = [
		'<div class="rahparvaz-statement-heading" style="text-align:center;line-height:1.9">',
		f"<div><b>{escape_html(run.company)}</b></div>",
		f"<div><b>{escape_html(run.title)}</b></div>",
		f"<div>{escape_html('برای ' + period_heading(run.years[0]))}</div>",
		f"<div>(مبالغ به {escape_html(UNIT_LABELS[run.unit])})</div>",
		"</div>",
	]
	if run.warnings:
		parts.append('<div class="alert alert-warning" style="margin-top:8px"><ul>')
		parts.extend(f"<li>{escape_html(warning)}</li>" for warning in run.warnings)
		parts.append("</ul></div>")
	parts.append(f'<div class="text-muted" style="text-align:center">{escape_html(FOOTER)}</div>')
	return "".join(parts)
