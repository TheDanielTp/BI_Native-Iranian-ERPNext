"""صورت جریان‌های نقدی (Iranian Accounting Standard 2): built by ``financial_reporting/cash_flow.py``."""

from frappe.utils import escape_html

from rahparvaz.financial_reporting.cash_flow import build
from rahparvaz.financial_reporting.statements import FOOTER, UNIT_LABELS, period_heading


def execute(filters=None):
	run = build(filters)
	return get_columns(run), get_data(run), get_message(run)


def get_columns(run):
	columns = [{"fieldname": "label", "label": "شرح", "fieldtype": "Data", "width": 420}]
	for index, year in enumerate(run.years):
		columns.append(
			{
				"fieldname": f"period_{index}",
				"label": period_heading(year),
				"fieldtype": "Float",
				"precision": 0,
				"width": 180,
			}
		)
	return columns


def get_data(run):
	data = []
	for row in run.rows:
		item = {"label": row.label, "bold": 1 if row.bold else 0, "is_heading": 1 if row.is_heading else 0}
		for index, amount in enumerate(row.amounts):
			item[f"period_{index}"] = amount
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
