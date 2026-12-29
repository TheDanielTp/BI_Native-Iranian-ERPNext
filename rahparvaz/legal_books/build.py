"""Building a Legal Books Run: its summary entries, the journal and ledger lines, page and line numbers."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from rahparvaz.register import LOCKED, OPEN

ENTRY = "Voucher Register Entry"
DAY, VOUCHER = "Day", "Voucher"


def check_period(doc):
	"""The dates fall in the fiscal year, every live voucher of the period is locked, and no submitted run overlaps."""
	start, end = frappe.get_cached_value("Fiscal Year", doc.fiscal_year, ["year_start_date", "year_end_date"])
	from_date, to_date = getdate(doc.from_date), getdate(doc.to_date)
	if from_date > to_date:
		frappe.throw(_("From Date cannot be after To Date."))
	if from_date < getdate(start) or to_date > getdate(end):
		frappe.throw(_("The period must fall inside fiscal year {0}.").format(doc.fiscal_year))
	still_open = frappe.db.count(
		ENTRY,
		{
			"company": doc.company,
			"fiscal_year": doc.fiscal_year,
			"state": "Live",
			"status": ("in", OPEN),
			"posting_date": ("between", [from_date, to_date]),
		},
	)
	if still_open:
		frappe.throw(
			_("{0} documents of the period are not permanent yet: make the period permanent first.").format(
				still_open
			),
			title=_("Legal Books"),
		)
	overlap = frappe.db.get_value(
		"Legal Books Run",
		{
			"company": doc.company,
			"docstatus": 1,
			"name": ("!=", doc.name or ""),
			"from_date": ("<=", to_date),
			"to_date": (">=", from_date),
		},
	)
	if overlap:
		frappe.throw(
			_("Legal books run {0} already covers part of this period.").format(overlap),
			title=_("Legal Books"),
		)


def continue_numbers(doc):
	"""A new run continues the entry and page numbers of the year's last submitted run."""
	previous = frappe.get_all(
		"Legal Books Run",
		filters={
			"company": doc.company,
			"fiscal_year": doc.fiscal_year,
			"docstatus": 1,
			"to_date": ("<", doc.from_date),
		},
		fields=["first_entry", "entries", "last_journal_page", "last_ledger_page"],
		order_by="to_date desc",
		limit=1,
	)
	if previous:
		last = previous[0]
		doc.first_entry = cint(last.first_entry) + cint(last.entries)
		doc.first_journal_page = cint(last.last_journal_page) + 1
		doc.first_ledger_page = cint(last.last_ledger_page) + 1


def _structure(company):
	from rahparvaz.rah_parvaz.report.iranian_trial_balance.iranian_trial_balance import get_account_structure

	return get_account_structure(company)


def _movements(doc):
	"""[(register number, posting date, Moein, debit, credit)] of the period's locked live vouchers."""
	return frappe.db.sql(
		f"""select e.register_number, e.posting_date, gl.account, sum(gl.debit) as debit, sum(gl.credit) as credit
		from `tab{ENTRY}` e
		inner join `tabGL Entry` gl on gl.voucher_type = e.voucher_type and gl.voucher_no = e.voucher_no
			and gl.company = e.company and gl.is_cancelled = 0
		where e.company = %(company)s and e.fiscal_year = %(fiscal_year)s and e.state = 'Live'
			and e.status in %(locked)s and e.posting_date between %(from_date)s and %(to_date)s
		group by e.register_number, e.posting_date, gl.account""",  # nosec B608 - fixed table names, values bound
		{
			"company": doc.company,
			"fiscal_year": doc.fiscal_year,
			"locked": LOCKED,
			"from_date": getdate(doc.from_date),
			"to_date": getdate(doc.to_date),
		},
		as_dict=True,
	)


def _kol_of(structure, accounts):
	missing = sorted(account for account in accounts if account not in structure.leaf_to_kol)
	if missing:
		frappe.throw(
			_("These accounts have no Kol account above them: {0}").format(", ".join(missing[:10])),
			title=_("Legal Books"),
		)
	return structure.leaf_to_kol


def _sort_key(structure, account):
	row = structure.by_name.get(account)
	return (row.account_number or "", row.lft) if row else ("", 0)


def build(doc):
	"""Fill the run's journal and ledger lines from the ledger."""
	structure = _structure(doc.company)
	movements = _movements(doc)
	kol_of = _kol_of(structure, {row.account for row in movements})
	# Entries: one per day, or one per voucher in the register's order.
	entries = defaultdict(lambda: {"numbers": set(), "kols": defaultdict(lambda: [0.0, 0.0])})
	for row in movements:
		key = getdate(row.posting_date) if doc.basis == DAY else cint(row.register_number)
		entry = entries[key]
		entry["date"] = getdate(row.posting_date)
		entry["numbers"].add(cint(row.register_number))
		totals = entry["kols"][kol_of[row.account]]
		totals[0] += flt(row.debit)
		totals[1] += flt(row.credit)
	per_page = max(cint(doc.lines_per_page), 5)
	doc.set("journal_lines", [])
	line_index = 0
	documents = set()
	number = cint(doc.first_entry) or 1
	first_page = cint(doc.first_journal_page) or 1
	ledger_moves = defaultdict(list)
	for key in sorted(entries):
		entry = entries[key]
		documents |= entry["numbers"]
		kols = sorted(entry["kols"], key=lambda account: _sort_key(structure, account))
		debit_lines = [(kol, entry["kols"][kol][0], 0.0) for kol in kols if round(entry["kols"][kol][0], 6)]
		credit_lines = [(kol, 0.0, entry["kols"][kol][1]) for kol in kols if round(entry["kols"][kol][1], 6)]
		for kol, debit, credit in debit_lines + credit_lines:
			doc.append(
				"journal_lines",
				{
					"entry_no": number,
					"posting_date": entry["date"],
					"register_from": min(entry["numbers"]),
					"register_to": max(entry["numbers"]),
					"account": kol,
					"debit": debit,
					"credit": credit,
					"page": first_page + line_index // per_page,
					"line": line_index % per_page + 1,
				},
			)
			ledger_moves[kol].append((entry["date"], number, debit, credit))
			line_index += 1
		number += 1
	doc.entries = number - (cint(doc.first_entry) or 1)
	doc.documents = len(documents)
	doc.total_debit = round(sum(flt(row.debit) for row in doc.journal_lines), 6)
	doc.total_credit = round(sum(flt(row.credit) for row in doc.journal_lines), 6)
	if abs(doc.total_debit - doc.total_credit) > 0.005:
		frappe.throw(
			_("The period does not balance: debit {0}, credit {1}.").format(
				doc.total_debit, doc.total_credit
			),
			title=_("Legal Books"),
		)
	doc.last_journal_page = first_page + (line_index - 1) // per_page if line_index else first_page - 1
	_build_ledger(doc, structure, ledger_moves, per_page)


def _opening_balances(doc, structure, kols):
	"""Each Kol account's balance before the period (its whole subtree, every year before)."""
	if not kols:
		return {}
	leaves = defaultdict(list)
	for leaf, kol in structure.leaf_to_kol.items():
		if kol in kols:
			leaves[kol].append(leaf)
	accounts = [leaf for group in leaves.values() for leaf in group]
	sums = dict(
		frappe.db.sql(
			"""select account, sum(debit) - sum(credit) from `tabGL Entry`
			where company = %s and is_cancelled = 0 and posting_date < %s and account in %s
			group by account""",
			(doc.company, getdate(doc.from_date), tuple(accounts)),
		)
	)
	return {kol: round(sum(flt(sums.get(leaf)) for leaf in group), 6) for kol, group in leaves.items()}


def _build_ledger(doc, structure, ledger_moves, per_page):
	"""Each Kol account on pages of its own: its opening balance, then its lines with a running balance."""
	doc.set("ledger_lines", [])
	kols = sorted(ledger_moves, key=lambda account: _sort_key(structure, account))
	openings = _opening_balances(doc, structure, set(kols))
	page = (cint(doc.first_ledger_page) or 1) - 1
	for kol in kols:
		page += 1
		line = 0
		balance = openings.get(kol, 0.0)
		rows = [("Opening", getdate(doc.from_date), None, 0.0, 0.0)] + [
			("Movement", date, number, debit, credit) for date, number, debit, credit in ledger_moves[kol]
		]
		for row_type, date, number, debit, credit in rows:
			if line == per_page:
				page += 1
				line = 0
			line += 1
			balance = round(balance + debit - credit, 6)
			doc.append(
				"ledger_lines",
				{
					"account": kol,
					"row_type": row_type,
					"posting_date": date,
					"entry_no": number,
					"debit": debit,
					"credit": credit,
					"balance": balance,
					"page": page,
					"line": line,
				},
			)
	doc.last_ledger_page = page
