"""The three steps of the year-end close for one Year End Closing document, their checks and their reversal."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from rahparvaz.year_end import STEP_OPENING, STEP_PERMANENT, STEP_SUMMARY, STEP_TEMPORARY, engine

ACCOUNT_CLOSING, CLOSING, OPENING_ENTRY = "Account Closing Entry", "Closing Entry", "Opening Entry"
DRAFT, TEMPORARY_CLOSED, PERMANENT_CLOSED, OPENED, REVERSED = (
	"Draft",
	"Temporary Accounts Closed",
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
	"""Problems that stop any step: accounts, fiscal years, drafts, and whether the books balance."""
	problems = engine.check_accounts(doc.company, accounts(doc))
	start, end, opening = year_dates(doc)
	if opening <= end:
		problems.append(_("The next fiscal year must start after {0}.").format(end))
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
	return problems


def draft_count(doc):
	start, end, _opening = year_dates(doc)
	return frappe.db.sql(
		"select count(*) from `tabJournal Entry` where company = %s and docstatus = 0 and posting_date between %s and %s",
		(doc.company, start, end),
	)[0][0]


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
		except Exception as error:  # noqa: BLE001 - a rule problem is reported, not raised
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
	if doc.status != TEMPORARY_CLOSED:
		frappe.throw(_("Close the temporary accounts first."))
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
	doc.status = PERMANENT_CLOSED


def open_next_year(doc):
	"""Step 3 (افتتاحیه): the closing reversed on the first day of the next year, without the layers that are not carried."""
	if doc.status != PERMANENT_CLOSED:
		frappe.throw(_("Close the permanent accounts first."))
	_start, end, opening = year_dates(doc)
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
	doc.status = OPENED


def reverse(doc):
	"""Cancel every voucher of the run, last first. A final voucher refuses (the register's guard)."""
	if not doc.steps:
		frappe.throw(_("Nothing was posted."))
	for row in reversed(list(doc.steps)):
		if row.voucher_no and frappe.db.get_value("Journal Entry", row.voucher_no, "docstatus") == 1:
			frappe.get_doc("Journal Entry", row.voucher_no).cancel()
	doc.status = REVERSED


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
	_start, end, opening = year_dates(doc)
	expected = {}
	for row in engine.merge_rows(engine.reversal_rows(closed, drop_layers=dropped_layers(doc))):
		expected[_key(row)] = row["_base"]
	actual = {}
	columns = engine.tuple_columns()
	for row in engine.ledger_balances(
		doc.company,
		opening,
		"Balance Sheet",
		exclude_accounts=[doc.closing_opening_account],
		only_vouchers=vouchers_of(doc, STEP_OPENING),
	):
		actual[
			tuple(
				row.get(field) or None
				for field in ("account", "party_type", "party", "cost_center", "project", *columns)
			)
		] = row["balance"]
	return [
		(key[0], expected.get(key, 0), actual.get(key, 0))
		for key in set(expected) | set(actual)
		if abs(expected.get(key, 0) - actual.get(key, 0)) > 0.005
	]


def _key(row):
	columns = engine.tuple_columns()
	return tuple(
		row.get(field) or None
		for field in ("account", "party_type", "party", "cost_center", "project", *columns)
	)
