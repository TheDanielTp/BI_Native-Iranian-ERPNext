"""Numbering the vouchers that already posted: once per company and fiscal year, in (posting date, creation, name) order.

A fiscal year with a submitted Period Closing Voucher is Permanent, the others Temporary. Nothing is written to the vouchers; a
company that already has some entries continues from its counters, so the run can be repeated. The fiscal year of each posting
date comes from ERPNext's own lookup, so a company with its own fiscal years (the fund's July year) is numbered by them.
"""

import frappe
from frappe import _

from rahparvaz.register import PERMANENT, TEMPORARY
from rahparvaz.register.core import COUNTER, ENTRY


def backfill(company=None):
	"""Number every posting voucher that has no entry. Returns {company: {"numbered": n, "without_fiscal_year": [dates]}}."""
	result = {}
	for name in [company] if company else frappe.get_all("Company", pluck="name"):
		result[name] = _backfill_company(name)
	return result


def unnumbered_dates(company):
	return [
		row[0] for row in frappe.db.sql(
			f"""select distinct gl.posting_date from `tabGL Entry` gl where gl.company = %s and not exists (
			select 1 from `tab{ENTRY}` e where e.voucher_type = gl.voucher_type and e.voucher_no = gl.voucher_no)""",  # nosec B608
			(company,),
		)
	]


def _backfill_company(company):
	from rahparvaz.register.core import fiscal_year_of

	dates = unnumbered_dates(company)
	if not dates:
		return {"numbered": 0, "without_fiscal_year": []}
	# A fiscal year is closed when it has a closing document: ERPNext's Period Closing Voucher or the account-closing entry
	# (اختتامیه) an imported or hand-made year-end leaves. Its numbers are then Permanent; the others stay Temporary.
	closed = {
		fiscal_year_of(company, row[0]) for row in frappe.db.sql(
			"""select distinct posting_date from `tabGL Entry` where company = %s and is_cancelled = 0
			and (voucher_type = 'Period Closing Voucher' or voucher_subtype = 'Account Closing Entry')""",
			(company,),
		)
	} - {None}
	missing, rows = [], []
	for date in dates:
		fiscal_year = fiscal_year_of(company, date)
		if not fiscal_year:
			missing.append(str(date))
			continue
		rows.append((date, fiscal_year, PERMANENT if fiscal_year in closed else TEMPORARY))
	if not rows:
		return {"numbered": 0, "without_fiscal_year": missing}
	# The posting date -> fiscal year map, as a derived table (a temporary table would be DDL inside the transaction).
	params = {"company": company}
	terms = []
	for index, (date, fiscal_year, status) in enumerate(rows):
		params[f"d{index}"], params[f"f{index}"], params[f"s{index}"] = date, fiscal_year, status
		alias = " as posting_date" if index == 0 else ""
		terms.append(f"select %(d{index})s{alias}, %(f{index})s{' as fiscal_year' if index == 0 else ''}, %(s{index})s{' as status' if index == 0 else ''}")
	derived = " union all ".join(terms)
	before = frappe.db.count(ENTRY, {"company": company})
	frappe.db.sql(
		f"""insert into `tab{ENTRY}` (name, creation, modified, modified_by, owner, docstatus, idx, company, fiscal_year, voucher_type,
		voucher_no, register_number, daily_number, posting_date, status, state, numbered_on)
		select concat('VR', uuid_short()), now(6), now(6), 'Administrator', 'Administrator', 0, 0, v.company, d.fiscal_year, v.voucher_type,
		v.voucher_no,
		ifnull(c.last_number, 0) + row_number() over (partition by d.fiscal_year order by v.posting_date, v.first_created, v.voucher_no),
		ifnull(x.entries, 0) + row_number() over (partition by v.posting_date order by v.first_created, v.voucher_no),
		v.posting_date, d.status, if(v.live = 0, 'Cancelled', 'Live'), now(6)
		from (
			select gl.voucher_type, gl.voucher_no, gl.company, min(gl.posting_date) as posting_date, min(gl.creation) as first_created,
			max(gl.is_cancelled = 0) as live
			from `tabGL Entry` gl where gl.company = %(company)s and not exists (
				select 1 from `tab{ENTRY}` e where e.voucher_type = gl.voucher_type and e.voucher_no = gl.voucher_no)
			group by gl.voucher_type, gl.voucher_no, gl.company
		) v
		join ({derived}) d on d.posting_date = v.posting_date
		left join `tab{COUNTER}` c on c.company = v.company and c.fiscal_year = d.fiscal_year
		left join (select posting_date, count(*) as entries from `tab{ENTRY}` where company = %(company)s group by posting_date) x
			on x.posting_date = v.posting_date""",  # nosec B608 - fixed text, values bound
		params,
	)
	numbered = frappe.db.count(ENTRY, {"company": company}) - before
	frappe.db.sql(
		f"""insert into `tab{COUNTER}` (name, creation, modified, modified_by, owner, docstatus, idx, company, fiscal_year, last_number)
		select concat('VC', uuid_short()), now(6), now(6), 'Administrator', 'Administrator', 0, 0, company, fiscal_year, max(register_number)
		from `tab{ENTRY}` where company = %s group by company, fiscal_year
		on duplicate key update last_number = values(last_number)""",  # nosec B608
		(company,),
	)
	return {"numbered": numbered, "without_fiscal_year": missing}


def switch_on():
	"""Turn the register on once every company is numbered (the migration does this after the backfill)."""
	frappe.db.set_single_value("Voucher Register Settings", "enabled", 1)


@frappe.whitelist()
def number_existing_vouchers(company=None):
	"""The button of the settings form: number the vouchers that posted before the register existed."""
	if not frappe.has_permission("Voucher Register Settings", "write"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	result = backfill(company)
	switch_on()
	return result
