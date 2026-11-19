"""Checks for the year-end close (phase H2): the three steps, the carry choices, the chunking, the reversal and the register's guard.

Run with ``bench --site <site> execute rahparvaz.year_end.test_year_end.run_all``. Every check runs in a savepoint in the test company.
"""

import frappe
from frappe.utils import add_days, add_years, getdate, nowdate

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number
from rahparvaz.tafsili.test_matrix import World, _payment
from rahparvaz.year_end import closing, engine


def run_all():
	results = {}
	for check in (
		run_closing_steps_check,
		run_carry_and_chunk_check,
		run_reverse_and_register_check,
		run_refusal_check,
	):
		results[check.__name__] = check()
	return results


class YearEndWorld(World):
	"""The matrix world with a profit-and-loss year (income, expense, a receivable partly paid), the next fiscal year and the three accounts."""

	def __init__(self):
		super().__init__()
		# The company also holds the statement test books, whose last year is open, and drafts other checks left behind:
		# the closing refuses both. The check starts from an empty ledger with no drafts, and is rolled back.
		frappe.db.sql("update `tabGL Entry` set is_cancelled = 1 where company = %s", COMPANY)
		for doctype in closing.DRAFT_DOCTYPES:
			if frappe.db.exists("DocType", doctype):
				frappe.db.delete(doctype, {"company": COMPANY, "docstatus": 0})
		parent = frappe.db.get_value("Account", _account_by_number("210101"), "parent_account")
		self.summary = self._account("Zz YE Summary", parent, {})
		self.retained = self._account("Zz YE Retained", parent, {})
		self.closing_account = self._account("Zz YE Closing", parent, {})
		year = frappe.db.get_value(
			"Fiscal Year",
			{"name": ["like", "سال مالی آزمایشی%"]},
			["name", "year_start_date", "year_end_date"],
			as_dict=True,
		)
		self.year = year
		start = add_days(year.year_end_date, 1)
		self.next_year = frappe.get_doc(
			{
				"doctype": "Fiscal Year",
				"year": "Zz Next Year",
				"year_start_date": start,
				"year_end_date": add_days(add_years(start, 1), -1),
				"companies": [{"company": COMPANY}],
			}
		).insert(ignore_permissions=True)

	def activity(self):
		"""Income 1000 and a purchase of 400, a receipt of 600: profit 600, receivable 400, payable 400, cash +600."""
		invoice = self.sales_invoice(rate=1000)
		invoice.submit()
		purchase = self.purchase_invoice(rate=400)
		purchase.submit()
		receipt = _payment(
			self, "Receive", "Customer", self.masters["customer"], "Sales Invoice", invoice.name, 600
		)
		receipt.submit()
		return invoice, purchase, receipt

	def closing(self, **extra):
		return frappe.get_doc(
			{
				"doctype": "Year End Closing",
				"company": COMPANY,
				"fiscal_year": self.year.name,
				"next_fiscal_year": self.next_year.name,
				"profit_loss_summary_account": self.summary,
				"retained_earnings_account": self.retained,
				"closing_opening_account": self.closing_account,
				**extra,
			}
		).insert(ignore_permissions=True)


def balance(account, to_date=None, column=None, leaf=None):
	"""debit - credit of an account over the live ledger (optionally up to a date, optionally on one Tafsili account)."""
	condition = f"and `{column}` = %(leaf)s" if column else ""
	row = frappe.db.sql(
		f"select ifnull(sum(debit - credit), 0) from `tabGL Entry` where account = %(account)s and is_cancelled = 0 "  # nosec B608
		f"and posting_date <= %(to_date)s {condition}",
		{"account": account, "to_date": to_date or "2100-01-01", "leaf": leaf},
	)
	return round(float(row[0][0]), 2)


@_isolated
def run_closing_steps_check():
	w = YearEndWorld()
	w.activity()
	doc = w.closing()
	end = getdate(w.year.year_end_date)
	income_before, expense_before = balance(w.income, end), balance(w.expense, end)
	assert income_before <= -1000 and expense_before >= 400
	preview = doc.preview()
	assert (
		not preview["problems"] and preview["temporary"]["rows"] >= 2 and preview["permanent"]["rows"] >= 3
	), preview
	assert preview["dates"] == {"closing": str(end), "opening": str(getdate(w.next_year.year_start_date))}

	# Step 1: income and expense are closed to the summary, the summary to retained earnings, tuple by tuple.
	assert doc.run_step("temporary") == "Temporary Accounts Closed"
	assert balance(w.income, end) == 0 and balance(w.expense, end) == 0
	assert balance(w.income, end, "tafsili_1", w.center_leaf) == 0, "closed per cost-center Tafsili account"
	assert balance(w.summary, end) == 0, "the summary nets to zero"
	assert balance(w.retained, end) == -600, "the profit is in retained earnings"
	steps = [row.step for row in doc.steps]
	assert steps[0] == "Temporary Accounts" and "Summary to Retained Earnings" in steps
	subtypes = frappe.db.sql_list(
		"select distinct voucher_subtype from `tabGL Entry` where voucher_no in %s",
		(tuple(row.voucher_no for row in doc.steps),),
	)
	assert subtypes == ["Account Closing Entry"], subtypes
	_expect_error(lambda: doc.run_step("temporary"), "already closed")
	_expect_error(lambda: doc.run_step("opening"), "Close the permanent accounts first")

	# Step 2 (اختتامیه): every balance-sheet balance is reversed against the closing/opening account.
	receivable_before = balance(w.receivable, end)
	assert receivable_before == 400
	assert doc.run_step("permanent") == "Permanent Accounts Closed"
	assert balance(w.receivable, end) == 0 and balance(w.payable, end) == 0 and balance(w.retained, end) == 0
	closing_subtypes = frappe.db.sql_list(
		"select distinct voucher_subtype from `tabGL Entry` where voucher_no in %s",
		(tuple(row.voucher_no for row in doc.steps if row.step == "Permanent Accounts"),),
	)
	assert closing_subtypes == ["Closing Entry"], closing_subtypes

	# Step 3 (افتتاحیه): the same balances on the first day of the next year, as Opening Entry vouchers.
	opening = getdate(w.next_year.year_start_date)
	assert doc.run_step("opening") == "Opened"
	assert (
		balance(w.receivable, opening) == 400
		and balance(w.payable, opening) == -400
		and balance(w.retained, opening) == -600
	)
	assert balance(w.receivable, opening, "tafsili_1", w.leaves["customer"]) == 400, "the person is carried"
	opening_vouchers = [row.voucher_no for row in doc.steps if row.step == "Opening"]
	assert all(
		frappe.db.get_value("Journal Entry", v, ["is_opening", "voucher_type"], as_dict=True)
		== {"is_opening": "Yes", "voucher_type": "Opening Entry"}
		for v in opening_vouchers
	)
	# The closing account nets to zero over the whole run.
	assert abs(balance(w.closing_account)) < 0.005, balance(w.closing_account)
	assert abs(balance(w.summary)) < 0.005
	return "ok"


@_isolated
def run_carry_and_chunk_check():
	"""A layer that is not carried is left out of the opening (rows merge); the steps are chunked; the closing account nets to zero."""
	w = YearEndWorld()
	w.activity()
	# A second customer on the same receivable gives two rows that differ only in their person.
	other = w.sales_invoice(customer=w.masters["customer_b"], rate=300)
	other.submit()
	old_chunk = engine.CHUNK
	import rahparvaz.year_end as package

	engine.CHUNK = 2
	package.CHUNK = 2
	try:
		doc = w.closing()
		for row in doc.carry_layers:
			if row.layer_number == 2:
				row.carry = 0
		doc.save()
		doc.run_step("temporary")
		doc.run_step("permanent")
		permanent = [row for row in doc.steps if row.step == "Permanent Accounts"]
		assert len(permanent) >= 2, "a chunk holds at most two rows (and a balancing row)"
		doc.run_step("opening")
	finally:
		engine.CHUNK = old_chunk
		package.CHUNK = old_chunk
	end = getdate(w.year.year_end_date)
	opening = getdate(w.next_year.year_start_date)
	# Layer 2 (the cost center on the receivable) is not carried: the opening rows of a customer have only the person.
	rows = frappe.db.sql(
		"select tafsili_1, ifnull(tafsili_2, ''), sum(debit - credit) from `tabGL Entry` where account = %s and posting_date = %s and is_cancelled = 0 group by tafsili_1, tafsili_2",
		(w.receivable, opening),
	)
	assert {(r[0], r[1]): round(float(r[2]), 2) for r in rows} == {
		(w.leaves["customer"], ""): 400.0,
		(w.leaves["customer_b"], ""): 300.0,
	}, rows
	assert abs(balance(w.closing_account)) < 0.005, (
		"the closing/opening account nets to zero across every chunk"
	)
	assert balance(w.receivable, end) == 0
	return "ok"


@_isolated
def run_reverse_and_register_check():
	"""Reversing cancels every voucher; once the register has made the year final the closing cannot be reversed."""
	from rahparvaz.register import status
	from rahparvaz.register.test_register import _switch

	w = YearEndWorld()
	w.activity()
	_switch()
	doc = w.closing()
	end = getdate(w.year.year_end_date)
	before = {
		account: balance(account)
		for account in (w.income, w.expense, w.receivable, w.payable, w.retained, w.closing_account)
	}
	for step in ("temporary", "permanent", "opening"):
		doc.run_step(step)
	assert balance(w.income, end) == 0
	assert doc.reverse() == "Reversed"
	after = {account: balance(account) for account in before}
	assert after == before, "reversing puts the ledger back"
	assert all(frappe.db.get_value("Journal Entry", row.voucher_no, "docstatus") == 2 for row in doc.steps)

	second = w.closing()
	second.run_step("temporary")
	year = frappe.db.get_value(
		"Voucher Register Entry", {"voucher_no": second.steps[0].voucher_no}, "fiscal_year"
	)
	status.make_permanent(COMPANY, year, end)
	status.make_final(COMPANY, year)
	message = _expect_error(lambda: second.reverse(), "closed")
	assert "System Manager must reopen" in message, message
	return "ok"


@_isolated
def run_refusal_check():
	w = YearEndWorld()
	_expect_error(lambda: w.closing(retained_earnings_account=w.summary), "must be different")
	empty = w.closing()
	_expect_error(lambda: empty.run_step("permanent"), "Close the temporary accounts first")
	# A fiscal year that is not the company's is refused.
	own_years = frappe.get_all("Fiscal Year Company", filters={"company": COMPANY}, pluck="parent")
	other_year = frappe.db.get_value("Fiscal Year Company", {"parent": ["not in", own_years]}, "parent")
	if other_year:
		_expect_error(lambda: w.closing(fiscal_year=other_year), "is not a fiscal year of")
	return "ok"
