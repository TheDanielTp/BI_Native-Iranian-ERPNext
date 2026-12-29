"""The three steps of the year-end close for one Year End Closing document, their checks and their reversal."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate

from rahparvaz.register.lock import year_end_voucher
from rahparvaz.year_end import (
	STEP_NATURE,
	STEP_NATURE_OPENING,
	STEP_OPENING,
	STEP_PERMANENT,
	STEP_SUMMARY,
	STEP_TEMPORARY,
	engine,
)

ACCOUNT_CLOSING, CLOSING, OPENING_ENTRY = "Account Closing Entry", "Closing Entry", "Opening Entry"
# The vouchers that must not wait as drafts in a year being closed (those that exist on the site and have a posting date).
DRAFT_DOCTYPES = (
	"Journal Entry",
	"Payment Entry",
	"Sales Invoice",
	"Purchase Invoice",
	"Expense Claim",
	"Stock Entry",
	"Delivery Note",
	"Purchase Receipt",
)
# Other apps' checks before every step: dotted paths in their hooks.py, each called as ``check(doc)`` with this Year End
# Closing and returning problem texts (see ``hooked_problems``).
YEAR_END_CHECKS_HOOK = "rahparvaz_year_end_checks"
DRAFT, TEMPORARY_CLOSED, NATURE_ADJUSTED, PERMANENT_CLOSED, OPENED, REVERSED = (
	"Draft",
	"Temporary Accounts Closed",
	"Nature Adjusted",
	"Permanent Accounts Closed",
	"Opened",
	"Reversed",
)


def accounts(doc):
	return {
		"Profit and Loss Summary": doc.profit_loss_summary_account,
		"Retained Earnings": doc.retained_earnings_account,
		"Closing and Opening": doc.closing_opening_account,
	}


def vouchers_of(doc, *steps):
	return [row.voucher_no for row in doc.steps if row.step in steps and row.voucher_no]


def dropped_layers(doc):
	return tuple(row.layer_number for row in doc.carry_layers if not row.carry)


def year_dates(doc):
	year = frappe.get_cached_doc("Fiscal Year", doc.fiscal_year)
	nxt = frappe.get_cached_doc("Fiscal Year", doc.next_fiscal_year)
	return getdate(year.year_start_date), getdate(year.year_end_date), getdate(nxt.year_start_date)


# --- Checks and preview ------------------------------------------------------------------------------------------------------


def before_problems(doc):
	"""Problems that stop any step: accounts, fiscal years, drafts, whether the books balance, an earlier open year, what
	ERPNext's own ledgers would refuse or misreport (stock, registered assets, a Period Closing Voucher, foreign-currency
	residues), and other apps' checks (``hooked_problems``). An undo is never stopped."""
	problems = engine.check_accounts(doc.company, accounts(doc))
	_start, end, opening = year_dates(doc)
	problems += clearing_problems(doc, end)
	if opening <= end:
		problems.append(_("The next fiscal year must start after {0}.").format(end))
	drafts = draft_vouchers(doc)
	if drafts:
		problems.append(
			_("Submit or delete the draft vouchers of {0} first: {1}.").format(
				doc.fiscal_year, ", ".join(f"{_(doctype)} ({count})" for doctype, count in drafts)
			)
		)
	problems += earlier_year_problems(doc) + erpnext_ledger_problems(doc) + currency_problems(doc)
	debit, credit = frappe.db.sql(
		"select ifnull(sum(debit), 0), ifnull(sum(credit), 0) from `tabGL Entry` where company = %s and is_cancelled = 0 and posting_date <= %s",
		(doc.company, end),
	)[0]
	if abs(flt(debit) - flt(credit)) >= 0.5:
		problems.append(
			_("The books do not balance up to {0}: debit {1}, credit {2}.").format(
				end, flt(debit), flt(credit)
			)
		)
	return problems + hooked_problems(doc)


def year_end_check_paths():
	return frappe.get_hooks(YEAR_END_CHECKS_HOOK)


def hooked_problems(doc):
	"""Problems other apps report through the ``rahparvaz_year_end_checks`` hook, each shown under the title of the app that
	registered it (the app of the path's first part), so the user knows where to go. A check gets this Year End Closing
	(company, fiscal year, dates) and returns a list of texts, or nothing. A check that fails is itself a problem: a close
	must not go ahead because another app's check could not run."""
	problems = []
	for path in year_end_check_paths():
		app = path.split(".", 1)[0]
		title = _((frappe.get_hooks("app_title", app_name=app) or [app])[0])
		try:
			found = frappe.get_attr(path)(doc) or []
		except Exception:
			frappe.log_error(title=f"Year-end check {path}")
			found = [_("The check {0} could not run; see the Error Log.").format(path)]
		if isinstance(found, str):
			found = [found]
		problems += [f"{title}: {problem}" for problem in found]
	return problems


def draft_vouchers(doc):
	"""[(doctype, count)] of the draft vouchers dated in the year: submitted after the close, they would land in a closed year."""
	start, end, _opening = year_dates(doc)
	out = []
	for doctype in DRAFT_DOCTYPES:
		if not frappe.db.exists("DocType", doctype):
			continue
		meta = frappe.get_meta(doctype)
		if not (meta.has_field("posting_date") and meta.has_field("company")):
			continue
		count = frappe.db.count(
			doctype, {"company": doc.company, "docstatus": 0, "posting_date": ["between", [start, end]]}
		)
		if count:
			out.append((doctype, count))
	return out


def draft_count(doc):
	return sum(count for _doctype, count in draft_vouchers(doc))


def earlier_year_problems(doc):
	"""An earlier year whose income and expense were never closed: its profit would stay behind and the closing of the
	permanent accounts could not tie out."""
	start, _end, _opening = year_dates(doc)
	if not _open_profit_and_loss(doc.company, None, add_days(start, -1)):
		return []
	year = next(
		(
			year
			for year in _earlier_years(doc.company, start)
			if _open_profit_and_loss(doc.company, year.year_start_date, year.year_end_date)
		),
		None,
	)
	if year:
		return [_("The income and expense of {0} are not closed: close that year first.").format(year.name)]
	return [
		_(
			"The income and expense accounts hold a balance from before {0} that is not closed: close the earlier years first."
		).format(start)
	]


def _open_profit_and_loss(company, from_date, to_date):
	conditions = ["gl.company = %(company)s", "gl.is_cancelled = 0", "gl.posting_date <= %(to_date)s"]
	if from_date:
		conditions.append("gl.posting_date >= %(from_date)s")
	return bool(
		frappe.db.sql(
			f"""select 1 from `tabGL Entry` gl inner join `tabAccount` acc on acc.name = gl.account
			where {" and ".join(conditions)} and acc.report_type = 'Profit and Loss'
			group by gl.account having round(sum(gl.debit) - sum(gl.credit), 6) != 0 limit 1""",  # nosec B608 - fixed text
			{"company": company, "from_date": from_date, "to_date": to_date},
		)
	)


def _earlier_years(company, before):
	"""The company's fiscal years that end before ``before``, oldest first. A year of the company wins over a year for every
	company that overlaps it, as in ERPNext's own lookup."""
	years = frappe.db.sql(
		"""select year.name, year.year_start_date, year.year_end_date,
			exists(select 1 from `tabFiscal Year Company` link where link.parent = year.name) as restricted
		from `tabFiscal Year` year
		where year.disabled = 0 and year.year_end_date < %(before)s
			and (not exists(select 1 from `tabFiscal Year Company` link where link.parent = year.name)
				or exists(select 1 from `tabFiscal Year Company` link where link.parent = year.name and link.company = %(company)s))
		order by year.year_start_date""",
		{"company": company, "before": before},
		as_dict=True,
	)
	own = [year for year in years if year.restricted]
	return [
		year
		for year in years
		if year.restricted
		or not any(
			other.year_start_date <= year.year_end_date and year.year_start_date <= other.year_end_date
			for other in own
		)
	]


def erpnext_ledger_problems(doc):
	"""What ERPNext keeps in ledgers of its own, which a closing by Journal Entry cannot follow (audit H-7, Q4)."""
	import erpnext

	_start, end, _opening = year_dates(doc)
	problems = []
	if frappe.db.exists("Period Closing Voucher", {"company": doc.company, "docstatus": 1}):
		problems.append(
			_(
				"{0} has a Period Closing Voucher: ERPNext refuses opening entries after one, so this closing cannot open the next year."
			).format(doc.company)
		)
	if erpnext.is_perpetual_inventory_enabled(doc.company):
		stock = frappe.db.sql(
			"""select gl.account from `tabGL Entry` gl inner join `tabAccount` acc on acc.name = gl.account
			where gl.company = %(company)s and gl.is_cancelled = 0 and gl.posting_date <= %(end)s
				and (acc.account_type = 'Stock'
					or gl.account in (select account from `tabWarehouse` where company = %(company)s and ifnull(account, '') != ''))
			group by gl.account having round(sum(gl.debit) - sum(gl.credit), 6) != 0 limit 5""",
			{"company": doc.company, "end": end},
		)
		if stock:
			problems.append(
				_(
					"The stock accounts hold a balance ({0}): ERPNext lets only stock transactions post to them, so a company with stock cannot be closed by journal entries yet."
				).format(", ".join(row[0] for row in stock))
			)
	if frappe.db.exists(
		"Asset", {"company": doc.company, "docstatus": 1, "status": ["not in", ("Sold", "Scrapped")]}
	):
		problems.append(
			_(
				"{0} has assets registered as ERPNext Asset documents, whose values and depreciation ERPNext keeps itself: the closing refuses them for now."
			).format(doc.company)
		)
	return problems


def currency_problems(doc):
	"""Foreign-currency balances that are zero in one currency and not in the other: they are revalued first."""
	_start, end, _opening = year_dates(doc)
	rows = engine.ledger_balances(doc.company, end, "Balance Sheet", foreign_residues=True)
	if not rows:
		return []
	currency = frappe.get_cached_value("Company", doc.company, "default_currency")
	return [
		_(
			"Revalue the foreign-currency accounts first (ERPNext's Exchange Rate Revaluation): {0} holds {1} {2} against {3} {4}."
		).format(
			row["account"],
			flt(row["debit"]) - flt(row["credit"]),
			currency,
			flt(row["balance_in_account_currency"]),
			row["account_currency"],
		)
		for row in rows[:5]
	]


def preview(doc):
	"""What each step would post now: rows, totals and the rows the current Tafsili rules would refuse."""
	start, end, opening = year_dates(doc)
	problems = before_problems(doc)
	temporary = engine.ledger_balances(doc.company, end, "Profit and Loss", from_date=start)
	permanent = engine.ledger_balances(
		doc.company, end, "Balance Sheet", exclude_accounts=[doc.closing_opening_account]
	)
	return {
		"problems": problems,
		"drafts": draft_count(doc),
		"temporary": {"rows": len(temporary), "net": round(sum(row["balance"] for row in temporary), 6)},
		"permanent": {
			"rows": len(permanent),
			"debit": round(sum(row["balance"] for row in permanent if row["balance"] > 0), 6),
		},
		"dates": {"closing": str(end), "opening": str(opening)},
		"refused": refused_rows(doc, engine.reversal_rows(temporary) + engine.reversal_rows(permanent)),
		"nature": nature_preview(doc),
	}


def refused_rows(doc, rows):
	"""The rows whose Tafsili values the current rules of their account would refuse (the company fixes the rules or corrects them first)."""
	from rahparvaz.tafsili import layers as rules

	out = []
	columns = engine.tuple_columns()
	for row in rows:
		values = {number: row[column] for number, column in enumerate(columns, start=1) if row.get(column)}
		try:
			problem = rules.check_values(doc.company, row["account"], values)
		except Exception as error:  # a rule problem is reported, not raised
			problem = str(error)
		if problem:
			out.append({"account": row["account"], "problem": str(problem)})
	return out[:50]


# --- Steps ---------------------------------------------------------------------------------------------------------------------


def _record(doc, step, made):
	for voucher, count, amount in made:
		doc.append(
			"steps",
			{
				"step": step,
				"voucher_type": "Journal Entry",
				"voucher_no": voucher,
				"rows": count,
				"amount": amount,
			},
		)


def close_temporary(doc):
	"""Step 1: income and expense to the profit and loss summary, then the summary to retained earnings."""
	if doc.status != DRAFT:
		frappe.throw(_("The temporary accounts of this closing are already closed."))
	problems = before_problems(doc)
	if problems:
		frappe.throw("<br>".join(problems))
	start, end, _opening = year_dates(doc)
	balances = engine.ledger_balances(doc.company, end, "Profit and Loss", from_date=start)
	if not balances:
		frappe.throw(
			_("There is nothing to close: the income and expense accounts of {0} have no balance.").format(
				doc.fiscal_year
			)
		)
	remark = _("Closing of the temporary accounts of {0}").format(doc.fiscal_year)
	made = engine.post(
		doc.company,
		engine.reversal_rows(balances),
		end,
		ACCOUNT_CLOSING,
		doc.profit_loss_summary_account,
		remark,
	)
	_record(doc, STEP_TEMPORARY, made)
	summary = engine.ledger_balances(doc.company, end, None, only_vouchers=vouchers_of(doc, STEP_TEMPORARY))
	own = [row for row in summary if row["account"] == doc.profit_loss_summary_account]
	rows = engine.reversal_rows(own)
	if rows:
		made = engine.post(
			doc.company,
			rows,
			end,
			ACCOUNT_CLOSING,
			doc.retained_earnings_account,
			_("Transfer of the profit and loss summary of {0} to retained earnings").format(doc.fiscal_year),
		)
		_record(doc, STEP_SUMMARY, made)
	tie = tie_out_temporary(doc)
	if tie:
		frappe.throw(_("The income and expense accounts are not zero after the closing: {0}").format(tie[:5]))
	doc.status = TEMPORARY_CLOSED


def close_permanent(doc):
	"""Step 2 (اختتامیه): every balance-sheet balance reversed against the closing/opening account."""
	if doc.status not in (TEMPORARY_CLOSED, NATURE_ADJUSTED):
		frappe.throw(_("Close the temporary accounts first."))
	problems = before_problems(doc)
	if problems:
		frappe.throw("<br>".join(problems))
	if cint(doc.get("refuse_contrary_balances")):
		left = contrary_buckets(doc)
		if left:
			frappe.throw(
				_("These balances are still on the wrong side of their account's nature: {0}").format(
					", ".join(_bucket_label(bucket) for bucket in left[:10])
				)
			)
	_start, end, _opening = year_dates(doc)
	balances = engine.ledger_balances(
		doc.company, end, "Balance Sheet", exclude_accounts=[doc.closing_opening_account]
	)
	if not balances:
		frappe.throw(_("There is nothing to close: the balance-sheet accounts have no balance."))
	made = engine.post(
		doc.company,
		engine.reversal_rows(balances),
		end,
		CLOSING,
		doc.closing_opening_account,
		_("Closing of the permanent accounts of {0}").format(doc.fiscal_year),
	)
	_record(doc, STEP_PERMANENT, made)
	tie = tie_out_permanent(doc)
	if tie:
		frappe.throw(_("The balance-sheet accounts are not zero after the closing: {0}").format(tie[:5]))
	# The memorandum (انتظامی) accounts are cleared by the closing too, in a memorandum-only voucher.
	memorandum = engine.memorandum_rows(engine.memorandum_balances(doc.company, end))
	made = engine.post_memorandum(
		doc.company,
		memorandum,
		end,
		CLOSING,
		_("Closing of the memorandum accounts of {0}").format(doc.fiscal_year),
	)
	_record(doc, STEP_PERMANENT, made)
	if engine.memorandum_balances(doc.company, end):
		frappe.throw(_("The memorandum accounts are not zero after the closing."))
	doc.status = PERMANENT_CLOSED


def open_next_year(doc):
	"""Step 3 (افتتاحیه): the closing reversed on the first day of the next year, without the layers that are not carried."""
	if doc.status != PERMANENT_CLOSED:
		frappe.throw(_("Close the permanent accounts first."))
	problems = before_problems(doc)
	_start, end, opening = year_dates(doc)
	if cint(doc.get("make_year_final")) and (problem := _review_problem(doc, end)):
		problems = [*problems, problem]
	if problems:
		frappe.throw("<br>".join(problems))
	closed = engine.ledger_balances(
		doc.company,
		end,
		"Balance Sheet",
		exclude_accounts=[doc.closing_opening_account],
		only_vouchers=vouchers_of(doc, STEP_PERMANENT),
	)
	rows = engine.merge_rows(engine.reversal_rows(closed, drop_layers=dropped_layers(doc)))
	made = engine.post(
		doc.company,
		rows,
		opening,
		OPENING_ENTRY,
		doc.closing_opening_account,
		_("Opening balances of {0}").format(doc.next_fiscal_year),
		opening=True,
	)
	_record(doc, STEP_OPENING, made)
	tie = tie_out_opening(doc, closed)
	if tie:
		frappe.throw(_("The opening does not reproduce the closing balances: {0}").format(tie[:5]))
	_open_memorandum(doc, end, opening)
	if cint(doc.get("reverse_nature_adjustment")) and vouchers_of(doc, STEP_NATURE):
		_reverse_nature_adjustment(doc, end, opening)
	if cint(doc.get("make_year_final")):
		_make_year_final(doc, end)
	doc.status = OPENED


# --- Account nature (accounting/nature.py) ---------------------------------------------------------------------------------


def _nature_accounts(company):
	"""{account: (nature, adjustment account, layer)} of the company's balance-sheet ledger accounts with a nature."""
	from rahparvaz.accounting import nature

	if not frappe.get_meta("Account").has_field(nature.NATURE_FIELD):
		return {}
	rows = frappe.get_all(
		"Account",
		filters={
			"company": company,
			"is_group": 0,
			"report_type": "Balance Sheet",
			nature.NATURE_FIELD: ("in", nature.NATURES),
		},
		fields=["name", nature.NATURE_FIELD, nature.GROUP_FIELD, nature.COUNTER_FIELD],
	)
	return {
		row.name: frappe._dict(
			nature=row.get(nature.NATURE_FIELD),
			counter=row.get(nature.COUNTER_FIELD),
			layer=nature.group_layer(row.name, row.get(nature.GROUP_FIELD))
			if row.get(nature.GROUP_FIELD)
			else None,
		)
		for row in rows
	}


def contrary_buckets(doc):
	"""The balances on the wrong side of their account's nature at year end, per account (or account and leaf of the
	account's nature group). Each bucket keeps the ledger balances (party, dimensions, tuple) it is made of."""
	from rahparvaz.accounting import nature

	accounts = _nature_accounts(doc.company)
	if not accounts:
		return []
	_start, end, _opening = year_dates(doc)
	buckets = {}
	for row in engine.ledger_balances(
		doc.company, end, "Balance Sheet", exclude_accounts=[doc.closing_opening_account]
	):
		info = accounts.get(row["account"])
		if not info:
			continue
		leaf = (row.get(f"tafsili_{info.layer}") or "") if info.layer else ""
		bucket = buckets.setdefault(
			(row["account"], leaf),
			frappe._dict(account=row["account"], leaf=leaf, info=info, balance=0.0, rows=[]),
		)
		bucket.balance = round(bucket.balance + flt(row["balance"]), 6)
		bucket.rows.append(row)
	precision = nature._precision(doc.company)
	return [
		bucket
		for bucket in buckets.values()
		if nature.is_contrary(bucket.info.nature, bucket.balance, precision)
	]


def _bucket_label(bucket):
	return f"{bucket.account} / {bucket.leaf}" if bucket.leaf else bucket.account


def _counter_row(source, amount, counter):
	"""The row that takes a moved balance on the adjustment account: the same party (on a receivable or payable account),
	dimensions and finance book; each Tafsili account in the layer of ``counter`` that takes its group, or dropped."""
	from rahparvaz.accounting import nature

	row = engine.row_for(source, amount, account=counter)
	columns = engine.tuple_columns()
	leaves = [source.get(column) for column in columns if source.get(column)]
	for column in columns:
		row.pop(column, None)
	for leaf in leaves:
		layer = nature.group_layer(counter, frappe.db.get_value("Tafsili Leaf", leaf, "tafsili_group"))
		if layer:
			row[f"tafsili_{layer}"] = leaf
	if frappe.get_cached_value("Account", counter, "account_type") not in ("Receivable", "Payable"):
		row.pop("party_type", None)
		row.pop("party", None)
	return row


def nature_rows(doc):
	"""(rows, problems): pairs of rows that move each contrary bucket to its account's adjustment account, and the buckets
	that cannot be moved (no adjustment account, or a foreign-currency account)."""
	rows, problems = [], []
	for bucket in contrary_buckets(doc):
		counter = bucket.info.counter
		if not counter:
			problems.append(_("{0} has no nature adjustment account.").format(_bucket_label(bucket)))
			continue
		if engine._is_foreign({"account": bucket.account}) or engine._is_foreign({"account": counter}):
			problems.append(
				_("{0} is kept in another currency: revalue and move it by hand.").format(
					_bucket_label(bucket)
				)
			)
			continue
		for source in bucket.rows:
			# Each pair balances, and CHUNK is even, so a voucher never splits a pair.
			rows.append(engine.row_for(source, -source["balance"]))
			rows.append(_counter_row(source, source["balance"], counter))
	return rows, problems


def nature_preview(doc):
	buckets = contrary_buckets(doc)
	_rows, problems = nature_rows(doc)
	return {"buckets": len(buckets), "problems": problems[:20]}


def adjust_nature(doc):
	"""Optional step between closing the temporary accounts and the closing (اختتامیه): every balance on the wrong side of
	its account's nature moves to the account's nature adjustment account, so the year-end statements show it where it
	belongs (a customer's credit balance as an advance received). An ordinary voucher, so the statements include it."""
	if doc.status != TEMPORARY_CLOSED:
		frappe.throw(_("Close the temporary accounts first, and adjust the nature only once."))
	problems = before_problems(doc)
	if problems:
		frappe.throw("<br>".join(problems))
	rows, not_moved = nature_rows(doc)
	if not rows:
		frappe.throw(
			"<br>".join(
				[_("There is no balance on the wrong side of its account's nature to move."), *not_moved[:10]]
			)
		)
	_start, end, _opening = year_dates(doc)
	moved = {(bucket.account, bucket.leaf) for bucket in contrary_buckets(doc) if bucket.info.counter}
	made = engine.post(
		doc.company,
		rows,
		end,
		"Journal Entry",
		doc.closing_opening_account,
		_("Nature adjustment at the end of {0}").format(doc.fiscal_year),
	)
	_record(doc, STEP_NATURE, made)
	left = [bucket for bucket in contrary_buckets(doc) if (bucket.account, bucket.leaf) in moved]
	if left:
		frappe.throw(
			_("The nature adjustment left these balances: {0}").format(
				", ".join(_bucket_label(bucket) for bucket in left[:5])
			)
		)
	doc.status = NATURE_ADJUSTED


def _reverse_nature_adjustment(doc, end, opening):
	"""After the opening: the moved balances go back to their accounts on the first day, without the layers not carried."""
	moved = engine.ledger_balances(doc.company, end, None, only_vouchers=vouchers_of(doc, STEP_NATURE))
	rows = engine.merge_rows(engine.reversal_rows(moved, drop_layers=dropped_layers(doc)))
	if not rows:
		return
	made = engine.post(
		doc.company,
		rows,
		opening,
		"Journal Entry",
		doc.closing_opening_account,
		_("Reversal of the nature adjustment of {0}").format(doc.fiscal_year),
	)
	_record(doc, STEP_NATURE_OPENING, made)


# --- Memorandum, the register's Final status, clearing accounts, undoing a step ------------------------------------------------


def _open_memorandum(doc, end, opening):
	"""The memorandum balances the closing cleared are opened on the first day, without the layers not carried."""
	closed = engine.memorandum_balances(doc.company, end, only_vouchers=vouchers_of(doc, STEP_PERMANENT))
	rows = engine.memorandum_rows(closed, reverse=True, drop_layers=dropped_layers(doc))
	made = engine.post_memorandum(
		doc.company,
		rows,
		opening,
		OPENING_ENTRY,
		_("Opening of the memorandum accounts of {0}").format(doc.next_fiscal_year),
		opening=True,
	)
	_record(doc, STEP_OPENING, made)


def _review_problem(doc, end):
	"""A company that requires the review has the year's documents reviewed, the closing's own among them, before the year is
	made final."""
	from rahparvaz.register.core import enabled
	from rahparvaz.register.status import review_problem

	return review_problem(doc.company, doc.fiscal_year, end) if enabled() else None


def _make_year_final(doc, end):
	"""Every document of the closed year permanent, then the year final: nothing more is posted into it."""
	from rahparvaz.register import OPEN
	from rahparvaz.register.core import enabled
	from rahparvaz.register.status import make_final, make_permanent

	if not enabled():
		return
	if frappe.db.count(
		"Voucher Register Entry",
		{"company": doc.company, "fiscal_year": doc.fiscal_year, "status": ("in", OPEN)},
	):
		make_permanent(doc.company, doc.fiscal_year, end)
	make_final(doc.company, doc.fiscal_year)
	doc.year_made_final = 1


def _reopen_year(doc):
	"""Before undoing the opening: a year this closing made final goes back to Permanent (a System Manager only)."""
	if not cint(doc.get("year_made_final")):
		return
	from rahparvaz.register.status import reopen

	reopen(
		doc.company,
		doc.fiscal_year,
		"Permanent",
		_("Year-end closing {0} undone").format(doc.name),
	)
	doc.year_made_final = 0


def clearing_problems(doc, end):
	"""The clearing accounts that still have a balance at year end."""
	problems = []
	for row in doc.get("clearing_accounts") or []:
		if not row.account:
			continue
		amount = flt(
			frappe.db.sql(
				"""select ifnull(sum(debit - credit), 0) from `tabGL Entry`
				where company = %s and account = %s and is_cancelled = 0 and posting_date <= %s""",
				(doc.company, row.account, end),
			)[0][0]
		)
		if abs(amount) >= 0.005:
			problems.append(
				_("Clearing account {0} has a balance of {1} at the year end: clear it first.").format(
					row.account, frappe.format_value(amount, {"fieldtype": "Currency"})
				)
			)
	return problems


# Each status, the steps its last action posted, and the status undoing them returns to.
_UNDO = {
	OPENED: ((STEP_NATURE_OPENING, STEP_OPENING), PERMANENT_CLOSED),
	PERMANENT_CLOSED: ((STEP_PERMANENT,), None),
	NATURE_ADJUSTED: ((STEP_NATURE,), TEMPORARY_CLOSED),
	TEMPORARY_CLOSED: ((STEP_SUMMARY, STEP_TEMPORARY), DRAFT),
}


def undo_last_step(doc):
	"""Undo the last step only, so the steps are undone in reverse order: its vouchers are cancelled and the status goes back."""
	if doc.status not in _UNDO:
		frappe.throw(_("There is no step to undo."))
	steps, back = _UNDO[doc.status]
	if doc.status == OPENED:
		_reopen_year(doc)
	if back is None:
		back = NATURE_ADJUSTED if vouchers_of(doc, STEP_NATURE) else TEMPORARY_CLOSED
	for row in reversed([row for row in doc.steps if row.step in steps]):
		_cancel_voucher(doc, row.voucher_no)
	doc.set("steps", [row for row in doc.steps if row.step not in steps])
	doc.status = back


def _cancel_voucher(doc, voucher_no):
	"""Cancel one of the run's vouchers. It may be Permanent (the year was made permanent by the run), so the reason the register
	asks for is the closing's undoing; the user is the closing's writer, a changer."""
	if not voucher_no or frappe.db.get_value("Journal Entry", voucher_no, "docstatus") != 1:
		return
	voucher = frappe.get_doc("Journal Entry", voucher_no)
	voucher.flags.from_year_end = True
	frappe.flags.register_reason = _("Year-end closing {0} undone").format(doc.name)
	try:
		with year_end_voucher(voucher.name):
			voucher.cancel()
	finally:
		frappe.flags.register_reason = None
	engine.hide_from_party_ledger(voucher.name)


def reverse(doc):
	"""Cancel every voucher of the run, last first. A final voucher refuses (the register's guard)."""
	if not doc.steps:
		frappe.throw(_("Nothing was posted."))
	_reopen_year(doc)
	for row in reversed(list(doc.steps)):
		_cancel_voucher(doc, row.voucher_no)
	doc.status = REVERSED


def refuse_linked_cancel(doc, method=None):
	"""Journal Entry ``before_cancel``: a voucher of a year-end closing is cancelled by reversing the closing.

	Cancelling it on its own form would leave the closing's status and steps pointing at a cancelled voucher.
	"""
	if doc.flags.get("from_year_end"):
		return
	closing = frappe.db.get_value(
		"Year End Step", {"voucher_no": doc.name, "parenttype": "Year End Closing"}, "parent"
	)
	if closing and frappe.db.get_value("Year End Closing", closing, "status") != REVERSED:
		frappe.throw(
			_(
				"Journal Entry {0} is a step of the year-end closing {1}: reverse the closing there instead."
			).format(doc.name, closing)
		)


# --- Tie-outs ------------------------------------------------------------------------------------------------------------------


def tie_out_temporary(doc):
	start, end, _opening = year_dates(doc)
	return [
		(row["account"], row["balance"])
		for row in engine.ledger_balances(doc.company, end, "Profit and Loss", from_date=start)
	] + [
		(row["account"], row["balance"])
		for row in engine.ledger_balances(doc.company, end, None)
		if row["account"] == doc.profit_loss_summary_account
	]


def tie_out_permanent(doc):
	_start, end, _opening = year_dates(doc)
	left = [
		(row["account"], row["balance"])
		for row in engine.ledger_balances(
			doc.company, end, "Balance Sheet", exclude_accounts=[doc.closing_opening_account]
		)
	]
	net = flt(
		frappe.db.sql(
			"select ifnull(sum(debit - credit), 0) from `tabGL Entry` where company = %s and is_cancelled = 0 and account = %s and posting_date <= %s",
			(doc.company, doc.closing_opening_account, end),
		)[0][0]
	)
	return left + ([("closing/opening account", net)] if abs(net) >= 0.005 else [])


def tie_out_opening(doc, closed):
	"""The opening must hold, per account, party and carried tuple, exactly what the closing reversed."""
	_start, _end, opening = year_dates(doc)
	expected = {}
	for row in engine.merge_rows(engine.reversal_rows(closed, drop_layers=dropped_layers(doc))):
		expected[engine.balance_key(row)] = row["_base"]
	actual = {}
	for row in engine.ledger_balances(
		doc.company,
		opening,
		"Balance Sheet",
		exclude_accounts=[doc.closing_opening_account],
		only_vouchers=vouchers_of(doc, STEP_OPENING),
	):
		actual[engine.balance_key(row)] = row["balance"]
	return [
		(key[0], expected.get(key, 0), actual.get(key, 0))
		for key in set(expected) | set(actual)
		if abs(expected.get(key, 0) - actual.get(key, 0)) > 0.005
	]
