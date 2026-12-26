"""Numbering the vouchers that already posted: once per company and fiscal year, in (posting date, creation, name) order.

A fiscal year with a closing document is Permanent, and locked like any permanent range (``lock.fill_missing_locks``); the others
are Temporary. Nothing is written to the vouchers; a
company that already has some entries continues from its counters, so the run can be repeated. The fiscal year of each posting
date comes from ERPNext's own lookup, so a company with its own fiscal years (the fund's July year) is numbered by them. A
voucher is any document with GL rows or memorandum ledger rows (a memorandum-only Journal Entry has only the latter).

The run holds the company's counters locked, so a voucher posted meanwhile waits for it instead of taking a number twice.
"""

import frappe
from frappe import _
from frappe.utils import now_datetime

from rahparvaz.register import PERMANENT, TEMPORARY
from rahparvaz.register.core import COUNTER, ENTRY, latest_committed, ledger_rows
from rahparvaz.register.lock import fill_missing_locks


def backfill(company=None):
	"""Number every posting voucher that has no entry. Returns {company: {"numbered": n, "without_fiscal_year": [dates]}}."""
	result = {}
	for name in [company] if company else frappe.get_all("Company", pluck="name"):
		result[name] = _backfill_company(name)
	return result


def unnumbered_dates(company):
	return [
		row[0]
		for row in frappe.db.sql(
			f"""select distinct gl.posting_date from ({ledger_rows("company = %(company)s")}) gl where not exists (
			select 1 from `tab{ENTRY}` e where e.voucher_type = gl.voucher_type and e.voucher_no = gl.voucher_no)""",  # nosec B608
			{"company": company},
		)
	]


def _backfill_company(company):
	with latest_committed():
		return _number_company(company)


def _number_company(company):
	from rahparvaz.register.core import fiscal_year_of

	dates = unnumbered_dates(company)
	if not dates:
		return {"numbered": 0, "without_fiscal_year": []}
	# A fiscal year is closed when it has a closing document: ERPNext's Period Closing Voucher or the account-closing entry
	# (اختتامیه) an imported or hand-made year-end leaves. Its numbers are then Permanent; the others stay Temporary.
	closed = {
		fiscal_year_of(company, row[0])
		for row in frappe.db.sql(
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
	# The site's time, not the database's clock (which may run in another time zone, as here: UTC).
	now = now_datetime()
	_lock_counters(company, {fiscal_year for _date, fiscal_year, _status in rows}, now)
	# The posting date -> fiscal year map, as a derived table (a temporary table would be DDL inside the transaction).
	params = {"company": company, "now": now}
	terms = []
	for index, (date, fiscal_year, status) in enumerate(rows):
		params[f"d{index}"], params[f"f{index}"], params[f"s{index}"] = date, fiscal_year, status
		alias = " as posting_date" if index == 0 else ""
		terms.append(
			f"select %(d{index})s{alias}, %(f{index})s{' as fiscal_year' if index == 0 else ''}, %(s{index})s{' as status' if index == 0 else ''}"
		)
	derived = " union all ".join(terms)
	before = _entries(company)
	frappe.db.sql(
		f"""insert into `tab{ENTRY}` (name, creation, modified, modified_by, owner, docstatus, idx, company, fiscal_year, voucher_type,
		voucher_no, register_number, daily_number, posting_date, status, state, numbered_on)
		select concat('VR', uuid_short()), %(now)s, %(now)s, 'Administrator', 'Administrator', 0, 0, v.company, d.fiscal_year, v.voucher_type,
		v.voucher_no,
		ifnull(c.last_number, 0) + row_number() over (partition by d.fiscal_year order by v.posting_date, v.first_created, v.voucher_no),
		ifnull(x.entries, 0) + row_number() over (partition by v.posting_date order by v.first_created, v.voucher_no),
		v.posting_date, d.status, if(v.live = 0, 'Cancelled', 'Live'), %(now)s
		from (
			select gl.voucher_type, gl.voucher_no, gl.company, min(gl.posting_date) as posting_date, min(gl.creation) as first_created,
			max(gl.is_cancelled = 0) as live
			from ({ledger_rows("company = %(company)s")}) gl where not exists (
				select 1 from `tab{ENTRY}` e where e.voucher_type = gl.voucher_type and e.voucher_no = gl.voucher_no)
			group by gl.voucher_type, gl.voucher_no, gl.company
		) v
		join ({derived}) d on d.posting_date = v.posting_date
		left join `tab{COUNTER}` c on c.company = v.company and c.fiscal_year = d.fiscal_year
		left join (select posting_date, count(*) as entries from `tab{ENTRY}` where company = %(company)s group by posting_date) x
			on x.posting_date = v.posting_date""",  # nosec B608 - fixed text, values bound
		params,
	)
	numbered = _entries(company) - before
	frappe.db.sql(
		f"""insert into `tab{COUNTER}` (name, creation, modified, modified_by, owner, docstatus, idx, company, fiscal_year, last_number)
		select concat('VC', uuid_short()), %(now)s, %(now)s, 'Administrator', 'Administrator', 0, 0, company, fiscal_year, max(register_number)
		from `tab{ENTRY}` where company = %(company)s group by company, fiscal_year
		on duplicate key update last_number = values(last_number)""",  # nosec B608
		params,
	)
	_references(company)
	# A year numbered as Permanent is a locked range like one made permanent by hand.
	fill_missing_locks(company)
	return {"numbered": numbered, "without_fiscal_year": missing}


def _lock_counters(company, fiscal_years, now):
	"""Create the missing counters of these fiscal years and lock every counter of the company until the run commits."""
	for fiscal_year in fiscal_years:
		frappe.db.sql(
			f"""insert ignore into `tab{COUNTER}` (name, creation, modified, modified_by, owner, docstatus, idx, company, fiscal_year,
			last_number) values (concat('VC', uuid_short()), %s, %s, 'Administrator', 'Administrator', 0, 0, %s, %s, 0)""",  # nosec B608
			(now, now, company, fiscal_year),
		)
	frappe.db.sql(f"select name from `tab{COUNTER}` where company = %s for update", (company,))  # nosec B608


def _entries(company):
	return frappe.db.sql(
		f"select count(*) from `tab{ENTRY}` where company = %s lock in share mode",
		(company,),  # nosec B608
	)[0][0]


def _references(company):
	"""Reference numbers of the entries that have none: the voucher an amendment, a return or a reversal refers to, and, when the
	setting asks for it, the number an imported voucher had in the old system."""
	from rahparvaz.register import REFERENCE_FIELDS

	for voucher_type in frappe.db.sql_list(
		f"select distinct voucher_type from `tab{ENTRY}` where company = %s", (company,)
	):  # nosec B608
		meta = frappe.get_meta(voucher_type)
		for field in REFERENCE_FIELDS:
			if not meta.has_field(field):
				continue
			frappe.db.sql(
				f"""update `tab{ENTRY}` e inner join `tab{voucher_type}` d on d.name = e.voucher_no
				inner join `tab{ENTRY}` o on o.voucher_type = e.voucher_type and o.voucher_no = d.`{field}`
				set e.reference_voucher_type = o.voucher_type, e.reference_voucher_no = o.voucher_no, e.reference_number = o.register_number
				where e.company = %s and e.voucher_type = %s and e.reference_voucher_no is null""",  # nosec B608 - names come from metadata
				(company, voucher_type),
			)
		if frappe.db.get_single_value(
			"Voucher Register Settings", "source_number_as_reference"
		) and meta.has_field("accounting_import_voucher_number"):
			frappe.db.sql(
				f"""update `tab{ENTRY}` e inner join `tab{voucher_type}` d on d.name = e.voucher_no
				set e.reference_number = cast(d.accounting_import_voucher_number as unsigned)
				where e.company = %s and e.voucher_type = %s and e.reference_voucher_no is null and e.reference_number is null
				and d.accounting_import_voucher_number regexp '^[0-9]+$'""",  # nosec B608
				(company, voucher_type),
			)


def switch_on():
	"""Turn the register on once every company is numbered (the migration does this after the backfill)."""
	frappe.db.set_single_value("Voucher Register Settings", "enabled", 1)


@frappe.whitelist()
def number_existing_vouchers(company=None):
	"""The button of the settings form: number the vouchers that posted before the register existed (System Manager)."""
	if "System Manager" not in frappe.get_roles() or not frappe.has_permission(
		"Voucher Register Settings", "write"
	):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	result = backfill(company)
	switch_on()
	return result
