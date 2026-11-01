"""Advisory checks of the register: gaps, vouchers without a number, numbers without a voucher, counters that drifted."""

import frappe
from frappe import _

from rahparvaz.register.core import COUNTER, ENTRY, LEDGERS, ledger_rows

ERROR, WARNING = "Error", "Warning"
LIMIT = 500


def run(company, fiscal_year=None):
	if not company:
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", company).check_permission("read")
	rows = []
	year = "and fiscal_year = %(fiscal_year)s" if fiscal_year else ""
	year_e = "and e.fiscal_year = %(fiscal_year)s" if fiscal_year else ""
	year_c = "and c.fiscal_year = %(fiscal_year)s" if fiscal_year else ""
	values = {"company": company, "fiscal_year": fiscal_year}

	for fy, first in frappe.db.sql(
		f"select fiscal_year, min(register_number) from `tab{ENTRY}` where company = %(company)s {year} group by fiscal_year",
		values,  # nosec B608
	):
		if first and first > 1:
			rows.append(_row(ERROR, "gap", _("{0}: numbers 1 to {1} are missing.").format(fy, first - 1), fy))
	for fy, start, end in frappe.db.sql(
		f"""select fiscal_year, register_number + 1, next_number - 1 from (
		select fiscal_year, register_number, lead(register_number) over (partition by fiscal_year order by register_number) as next_number
		from `tab{ENTRY}` where company = %(company)s {year}) t where next_number > register_number + 1 limit {LIMIT}""",  # nosec B608
		values,
	):
		rows.append(
			_row(
				ERROR,
				"gap",
				_("{0}: numbers {1} to {2} are missing.").format(fy, start, end)
				if end > start
				else _("{0}: number {1} is missing.").format(fy, start),
				fy,
			)
		)

	for voucher_type, voucher_no, date in frappe.db.sql(
		f"""select gl.voucher_type, gl.voucher_no, min(gl.posting_date) from ({ledger_rows("company = %(company)s")}) gl
		left join `tab{ENTRY}` e on e.voucher_type = gl.voucher_type and e.voucher_no = gl.voucher_no
		where e.name is null group by gl.voucher_type, gl.voucher_no limit {LIMIT}""",  # nosec B608
		values,
	):
		rows.append(
			_row(
				ERROR,
				"unnumbered",
				_("{0} {1} of {2} has no document number.").format(_(voucher_type), voucher_no, date),
				None,
				voucher_type,
				voucher_no,
			)
		)

	for voucher_type, voucher_no, number, fy in frappe.db.sql(
		f"""select e.voucher_type, e.voucher_no, e.register_number, e.fiscal_year from `tab{ENTRY}` e
		where e.company = %(company)s {year_e} and {
			" and ".join(
				f"not exists (select 1 from `tab{ledger}` gl where gl.voucher_type = e.voucher_type and gl.voucher_no = e.voucher_no)"
				for ledger in LEDGERS
			)
		} limit {LIMIT}""",  # nosec B608
		values,
	):
		rows.append(
			_row(
				WARNING,
				"orphan",
				_("Number {0} of {1} belongs to {2} {3}, which has no ledger rows.").format(
					number, fy, _(voucher_type), voucher_no
				),
				fy,
				voucher_type,
				voucher_no,
			)
		)

	for fy, last, highest in frappe.db.sql(
		f"""select c.fiscal_year, c.last_number, ifnull(max(e.register_number), 0) from `tab{COUNTER}` c
		left join `tab{ENTRY}` e on e.company = c.company and e.fiscal_year = c.fiscal_year
		where c.company = %(company)s {year_c} group by c.fiscal_year, c.last_number
		having c.last_number != ifnull(max(e.register_number), 0)""",  # nosec B608
		values,
	):
		rows.append(
			_row(
				WARNING,
				"counter",
				_("{0}: the counter says {1} but the highest number is {2}.").format(fy, last, highest),
				fy,
			)
		)
	return rows


def _row(severity, check, detail, fiscal_year, voucher_type=None, voucher_no=None):
	return {
		"severity": severity,
		"check": check,
		"fiscal_year": fiscal_year,
		"voucher_type": voucher_type,
		"voucher_no": voucher_no,
		"detail": detail,
	}


def report(filters):
	rows = run(filters.get("company"), filters.get("fiscal_year"))
	for row in rows:
		row["severity_label"] = _(row["severity"])
	columns = [
		{"fieldname": "severity_label", "label": _("Severity"), "fieldtype": "Data", "width": 90},
		{
			"fieldname": "fiscal_year",
			"label": _("Fiscal Year"),
			"fieldtype": "Link",
			"options": "Fiscal Year",
			"width": 130,
		},
		{
			"fieldname": "voucher_no",
			"label": _("Voucher"),
			"fieldtype": "Dynamic Link",
			"options": "voucher_type",
			"width": 190,
		},
		{"fieldname": "detail", "label": _("Finding"), "fieldtype": "Data", "width": 600},
		{"fieldname": "voucher_type", "label": _("Voucher Type"), "fieldtype": "Data", "hidden": 1},
	]
	return columns, rows
