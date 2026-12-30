"""Account Posting Sources (منابع ثبت حساب‌ها): where the postings of each account came from in a period.

Two views, on the rule of ``accounting/posting_sources.py``:

* ``Accounts``: for each ledger account, the sources it takes and how many vouchers each source posted to it. A company reads it
  before it restricts an account, to see what the restriction would stop;
* ``Outside the Sources``: the vouchers on a restricted account from a source it doesn't take: posted before the account was
  restricted, imported another way, or with the changer's reason.

User permissions on GL Entry apply (H-10).
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, getdate, today

from rahparvaz.accounting import posting_sources
from rahparvaz.utils.permissions import and_match_condition

ACCOUNTS, OUTSIDE = "Accounts", "Outside the Sources"
COUNTED = (*posting_sources.SOURCES, *posting_sources.ALWAYS)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not (filters.company and filters.from_date and filters.to_date):
		frappe.throw(_("Choose the company and the period."))
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date cannot be after To Date."))
	vouchers = _vouchers(filters)
	limits = posting_sources.restrictions(row.account for row in vouchers)
	if filters.view == OUTSIDE:
		return _outside_columns(), _outside(vouchers, limits)
	present = {row.source for row in vouchers}
	return _account_columns([source for source in COUNTED if source in present]), _accounts(vouchers, limits)


@frappe.whitelist()
def opening_period(company):
	"""The period the report opens on: the fiscal year of the company's last posting, up to today.

	That is this year, or for a company with nothing in it yet its latest year with postings. None without a fiscal year.
	"""
	from erpnext.accounts.utils import get_fiscal_year

	frappe.get_doc("Company", company).check_permission("read")
	now = getdate(today())
	# The newest row by the date's index: max() reads the whole ledger.
	last = frappe.db.sql(
		f"""select gl.posting_date from `tabGL Entry` gl
		where gl.company = %s and gl.is_cancelled = 0 and gl.posting_date <= %s{and_match_condition("GL Entry", "gl")}
		order by gl.posting_date desc limit 1""",  # nosec B608 - fixed conditions, values bound
		(company, now),
	)
	year = get_fiscal_year(last[0][0] if last else now, company=company, raise_on_missing=False)
	return [year[1], min(year[2], now)] if year else None


def _vouchers(filters):
	"""One row per account and voucher of the period, with the voucher's source."""
	conditions = [
		"gl.company = %(company)s",
		"gl.is_cancelled = 0",
		"gl.posting_date between %(from_date)s and %(to_date)s",
	]
	values = {
		"company": filters.company,
		"from_date": getdate(filters.from_date),
		"to_date": getdate(filters.to_date),
	}
	if filters.account:
		values["lft"], values["rgt"] = frappe.db.get_value("Account", filters.account, ["lft", "rgt"])
		conditions.append(
			"gl.account in (select name from `tabAccount` where company = %(company)s and lft >= %(lft)s and rgt <= %(rgt)s)"
		)
	rows = frappe.db.sql(
		f"""select gl.account, gl.voucher_type, gl.voucher_no, min(gl.posting_date) as posting_date,
			sum(gl.debit) as debit, sum(gl.credit) as credit
		from `tabGL Entry` gl
		where {" and ".join(conditions)}{and_match_condition("GL Entry", "gl")}
		group by gl.account, gl.voucher_type, gl.voucher_no
		order by gl.account, posting_date, gl.voucher_no""",  # nosec B608 - fixed conditions, values bound
		values,
		as_dict=True,
	)
	journals = posting_sources.journal_sources(
		row.voucher_no for row in rows if row.voucher_type == posting_sources.JOURNAL
	)
	others = {
		doctype: posting_sources.doctype_source(doctype)
		for doctype in {row.voucher_type for row in rows} - {posting_sources.JOURNAL}
	}
	for row in rows:
		row.source = (
			journals.get(row.voucher_no, posting_sources.MANUAL)
			if row.voucher_type == posting_sources.JOURNAL
			else others[row.voucher_type]
		)
	return rows


def _is_outside(row, limits):
	return row.account in limits and posting_sources.is_outside(row.source, limits[row.account])


def _accounts(vouchers, limits):
	counts = defaultdict(lambda: dict.fromkeys((*COUNTED, "outside"), 0))
	for row in vouchers:
		count = counts[row.account]
		count[row.source] += 1
		count["outside"] += _is_outside(row, limits)
	return [
		{
			"account": account,
			"takes": posting_sources.sources_text(limits[account]) if account in limits else _("All sources"),
			**count,
		}
		for account, count in counts.items()
	]


def _outside(vouchers, limits):
	return [
		{
			"account": row.account,
			"takes": posting_sources.sources_text(limits[row.account]),
			"posting_date": row.posting_date,
			"voucher_type": row.voucher_type,
			"voucher_no": row.voucher_no,
			"source": posting_sources.label(row.source),
			"debit": flt(row.debit),
			"credit": flt(row.credit),
		}
		for row in vouchers
		if _is_outside(row, limits)
	]


def _account_columns(sources):
	"""``sources``: those that posted anything; a column of zeros says nothing."""
	return [
		_link("account", _("Account"), "Account", 260),
		{"fieldname": "takes", "label": _("Takes Postings From"), "fieldtype": "Data", "width": 220},
		{"fieldname": "outside", "label": _("Outside the Sources"), "fieldtype": "Int", "width": 130},
		*(
			{
				"fieldname": source,
				"label": posting_sources.label(source),
				"fieldtype": "Int",
				"width": 130,
			}
			for source in sources
		),
	]


def _outside_columns():
	return [
		_link("account", _("Account"), "Account", 260),
		{"fieldname": "takes", "label": _("Takes Postings From"), "fieldtype": "Data", "width": 220},
		{"fieldname": "posting_date", "label": _("Posting Date"), "fieldtype": "Date", "width": 110},
		_link("voucher_type", _("Voucher Type"), "DocType", 130),
		{
			"fieldname": "voucher_no",
			"label": _("Voucher No"),
			"fieldtype": "Dynamic Link",
			"options": "voucher_type",
			"width": 170,
		},
		{"fieldname": "source", "label": _("Posting Source"), "fieldtype": "Data", "width": 180},
		{"fieldname": "debit", "label": _("Debit"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "credit", "label": _("Credit"), "fieldtype": "Currency", "width": 140},
	]


def _link(fieldname, label, options, width):
	return {"fieldname": fieldname, "label": label, "fieldtype": "Link", "options": options, "width": width}
