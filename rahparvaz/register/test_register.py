"""Checks for the voucher register (slice T1a): numbering across voucher types, rollback, cancellation and amendment, repost, fiscal
year boundaries, the backfill, the checks and the report.

Run with ``bench --site <site> execute rahparvaz.register.test_register.run_all``. Every check runs in a savepoint in the test
company.
"""

import functools

import frappe
from frappe.utils import add_days, add_years, nowdate

from rahparvaz.memorandum.test_memorandum import _isolated
from rahparvaz.register import backfill, check, core, reports
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_matrix import World, _payment

ENTRY = "Voucher Register Entry"


def run_all():
	results = {}
	for function in (
		run_numbering_check,
		run_rollback_check,
		run_cancel_and_amend_check,
		run_repost_check,
		run_fiscal_year_check,
		run_backfill_check,
		run_check_and_report,
		run_reference_and_source_check,
	):
		results[function.__name__] = function()
	return results


def _empty_register(function):
	"""Run a check in a savepoint, starting from an empty register for the test company.

	The checks count from 1, but the company may already have numbered vouchers (the backfill
	patch numbers the saved test vouchers on migrate); they are set aside until the rollback.
	"""

	@functools.wraps(function)
	def wrapper(*args, **kwargs):
		frappe.db.delete(ENTRY, {"company": COMPANY})
		frappe.db.delete("Voucher Register Counter", {"company": COMPANY})
		return function(*args, **kwargs)

	return _isolated(wrapper)


def _switch(on=True):
	frappe.db.set_single_value("Voucher Register Settings", "enabled", 1 if on else 0)


def _number(voucher_type, voucher_no):
	entry = core.entry_of(voucher_type, voucher_no)
	return entry.register_number if entry else None


def _invoice(w, posting_date=None, rate=100):
	extra = (
		{"set_posting_time": 1, "posting_date": posting_date, "due_date": posting_date}
		if posting_date
		else {}
	)
	doc = w.sales_invoice(rate=rate, **extra)
	doc.submit()
	return doc


def _fiscal_years(company):
	return frappe.get_all("Fiscal Year", pluck="name", limit=1)


@_empty_register
def run_numbering_check():
	w = World()
	_switch()
	first = _invoice(w)
	purchase = w.purchase_invoice(rate=50)
	purchase.submit()
	receipt = _payment(w, "Receive", "Customer", w.masters["customer"], amount=70)
	receipt.submit()
	numbers = [
		_number("Sales Invoice", first.name),
		_number("Purchase Invoice", purchase.name),
		_number("Payment Entry", receipt.name),
	]
	assert numbers == [1, 2, 3], f"one sequence across voucher types: {numbers}"
	entries = [
		core.entry_of(*key)
		for key in (
			("Sales Invoice", first.name),
			("Purchase Invoice", purchase.name),
			("Payment Entry", receipt.name),
		)
	]
	assert [entry.daily_number for entry in entries] == [1, 2, 3] and len(
		{entry.fiscal_year for entry in entries}
	) == 1
	assert all(entry.status == "Temporary" and entry.state == "Live" for entry in entries)
	counter = frappe.db.get_value(
		"Voucher Register Counter", {"company": COMPANY, "fiscal_year": entries[0].fiscal_year}, "last_number"
	)
	assert counter == 3, counter
	# A draft has no number, and the many GL rows of one voucher make one entry.
	draft = w.sales_invoice(rate=10)
	assert _number("Sales Invoice", draft.name) is None
	assert frappe.db.count(ENTRY, {"voucher_no": first.name}) == 1
	# Turned off, nothing is numbered.
	_switch(False)
	quiet = _invoice(w)
	assert _number("Sales Invoice", quiet.name) is None
	return "ok"


@_empty_register
def run_rollback_check():
	w = World()
	_switch()
	frappe.db.savepoint("register_attempt")
	failed = _invoice(w)
	taken = _number("Sales Invoice", failed.name)
	frappe.db.rollback(save_point="register_attempt")
	assert core.entry_of("Sales Invoice", failed.name) is None and taken == 1
	retry = _invoice(w)
	assert _number("Sales Invoice", retry.name) == 1, (
		"a voucher that was rolled back gave its number back: no gap"
	)
	return "ok"


@_empty_register
def run_cancel_and_amend_check():
	w = World()
	_switch()
	invoice = _invoice(w)
	other = _invoice(w)
	assert [_number("Sales Invoice", invoice.name), _number("Sales Invoice", other.name)] == [1, 2]
	invoice.cancel()
	entry = core.entry_of("Sales Invoice", invoice.name)
	assert entry.state == "Cancelled" and entry.register_number == 1, (
		"a cancelled voucher keeps its number, marked cancelled"
	)
	assert frappe.db.count(ENTRY, {"company": COMPANY}) == 2, (
		"the mirror rows of the cancellation made no new entry"
	)
	amended = frappe.copy_doc(frappe.get_doc("Sales Invoice", invoice.name))
	amended.amended_from = invoice.name
	amended.docstatus = 0
	amended.insert(ignore_permissions=True)
	amended.submit()
	new = core.entry_of("Sales Invoice", amended.name)
	assert new.register_number == 3, "an amendment gets a new number"
	row = frappe.get_doc(ENTRY, new.name)
	assert row.reference_number == 1 and row.reference_voucher_no == invoice.name, (
		"and refers to the one it amends"
	)
	# A credit note refers to its invoice.
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return

	note = make_sales_return(other.name)
	note.insert(ignore_permissions=True)
	note.submit()
	assert frappe.db.get_value(ENTRY, {"voucher_no": note.name}, "reference_number") == 2
	return "ok"


@_empty_register
def run_repost_check():
	w = World()
	_switch()
	invoice = _invoice(w)
	before = core.entry_of("Sales Invoice", invoice.name)
	doc = frappe.get_doc(
		{
			"doctype": "Repost Accounting Ledger",
			"company": COMPANY,
			"delete_cancelled_entries": 1,
			"vouchers": [{"voucher_type": "Sales Invoice", "voucher_no": invoice.name}],
		}
	).insert(ignore_permissions=True)
	in_test = frappe.in_test
	frappe.in_test = True
	try:
		doc.submit()
	finally:
		frappe.in_test = in_test
		frappe.flags.through_repost_accounting_ledger = False
	assert core.entry_of("Sales Invoice", invoice.name) == before, "a repost does not renumber"
	assert frappe.db.count(ENTRY, {"company": COMPANY}) == 1
	return "ok"


@_empty_register
def run_fiscal_year_check():
	"""The sequence restarts with each fiscal year of the company; the counters are separate."""
	w = World()
	_switch()
	last_day = frappe.db.get_value("Fiscal Year", {"name": ["like", "سال مالی آزمایشی%"]}, "year_end_date")
	year = frappe.db.get_value("Fiscal Year", {"name": ["like", "سال مالی آزمایشی%"]}, "name")
	if not last_day:
		return "skipped: no test fiscal year"
	next_year = frappe.get_doc(
		{
			"doctype": "Fiscal Year",
			"year": "Zz Register Year",
			"year_start_date": add_days(last_day, 1),
			"year_end_date": add_days(add_years(add_days(last_day, 1), 1), -1),
			"companies": [{"company": COMPANY}],
		}
	).insert(ignore_permissions=True)
	end_of_year = _invoice(w, posting_date=str(last_day))
	start_of_year = _invoice(w, posting_date=str(add_days(last_day, 1)))
	second = _invoice(w, posting_date=str(add_days(last_day, 2)))
	a, b, c = (core.entry_of("Sales Invoice", doc.name) for doc in (end_of_year, start_of_year, second))
	assert (a.fiscal_year, b.fiscal_year, c.fiscal_year) == (year, next_year.name, next_year.name), (a, b, c)
	assert (a.register_number, b.register_number, c.register_number) == (1, 1, 2), (
		"the sequence restarts on the first day of the next year"
	)
	assert core.fiscal_year_of(COMPANY, nowdate()) == year
	return "ok"


@_empty_register
def run_backfill_check():
	w = World()
	_switch(False)
	today = nowdate()
	late = _invoice(w, posting_date=today)
	early_date = add_days(today, -3)
	early = _invoice(w, posting_date=early_date)
	gone = _invoice(w, posting_date=add_days(today, -2))
	gone.cancel()
	assert frappe.db.count(ENTRY, {"company": COMPANY}) == 0
	result = backfill.backfill(COMPANY)
	assert result[COMPANY]["numbered"] >= 3 and not result[COMPANY]["without_fiscal_year"], result
	year = core.entry_of("Sales Invoice", late.name).fiscal_year
	ordered = frappe.db.sql(
		"""select e.voucher_no from `tabVoucher Register Entry` e where e.company = %s and e.fiscal_year = %s order by e.register_number""",
		(COMPANY, year),
	)
	numbers = [row[0] for row in ordered]
	assert numbers.index(early.name) < numbers.index(gone.name) < numbers.index(late.name), (
		"numbered in posting-date order"
	)
	assert (
		core.entry_of("Sales Invoice", gone.name).state == "Cancelled"
		and core.entry_of("Sales Invoice", late.name).state == "Live"
	)
	assert [_number("Sales Invoice", name) for name in (early.name, gone.name, late.name)] == sorted(
		_number("Sales Invoice", name) for name in (early.name, gone.name, late.name)
	)
	highest = frappe.db.sql(
		"select max(register_number) from `tabVoucher Register Entry` where company = %s and fiscal_year = %s",
		(COMPANY, year),
	)[0][0]
	assert (
		frappe.db.get_value(
			"Voucher Register Counter", {"company": COMPANY, "fiscal_year": year}, "last_number"
		)
		== highest
	)
	assert backfill.backfill(COMPANY)[COMPANY]["numbered"] == 0, "a second run changes nothing"
	_switch()
	new = _invoice(w)
	assert _number("Sales Invoice", new.name) == highest + 1, "new vouchers continue from the counter"
	assert check.run(COMPANY, year) == [], check.run(COMPANY, year)
	return "ok"


@_empty_register
def run_check_and_report():
	w = World()
	_switch()
	invoices = [_invoice(w) for _index in range(4)]
	year = core.entry_of("Sales Invoice", invoices[0].name).fiscal_year
	backfill.backfill(
		COMPANY
	)  # the test company's older vouchers are numbered after these (they have no entry yet)
	assert check.run(COMPANY, year) == [], check.run(COMPANY, year)
	# A gap, an unnumbered voucher, an orphan entry and a drifted counter are each found.
	frappe.db.delete(ENTRY, {"voucher_no": invoices[1].name})
	_switch(False)
	loose = _invoice(w)
	_switch()
	frappe.get_doc(
		{
			"doctype": ENTRY,
			"name": "zz-orphan",
			"company": COMPANY,
			"fiscal_year": year,
			"voucher_type": "Sales Invoice",
			"voucher_no": "NO-SUCH-VOUCHER",
			"register_number": 99,
			"daily_number": 1,
			"posting_date": nowdate(),
			"status": "Temporary",
			"state": "Live",
		}
	).db_insert()
	frappe.db.set_value(
		"Voucher Register Counter", {"company": COMPANY, "fiscal_year": year}, "last_number", 5
	)
	kinds = {}
	for row in check.run(COMPANY, year):
		kinds.setdefault(row["check"], []).append(row)
	assert "number 2 is missing" in kinds["gap"][0]["detail"] or "2" in kinds["gap"][0]["detail"], kinds[
		"gap"
	]
	assert any(row["voucher_no"] == loose.name for row in kinds["unnumbered"]) and any(
		row["voucher_no"] == invoices[1].name for row in kinds["unnumbered"]
	)
	assert kinds["orphan"][0]["voucher_no"] == "NO-SUCH-VOUCHER" and kinds["counter"], kinds
	# The report lists the numbered documents with their totals and honours the filters.
	_columns, rows = reports.register(
		frappe._dict(
			company=COMPANY, fiscal_year=year, voucher_type="Sales Invoice", from_number=3, to_number=4
		)
	)
	assert [row["register_number"] for row in rows] == [3, 4] and all(row["total"] > 0 for row in rows), rows
	_columns, cancelled = reports.register(frappe._dict(company=COMPANY, state="Cancelled"))
	assert all(row["state"] == "Cancelled" for row in cancelled) and not any(
		row["voucher_no"] == invoices[2].name for row in cancelled
	)
	return "ok"


@_empty_register
def run_reference_and_source_check():
	"""References of amendments and credit notes (live and by backfill), and the imported voucher's old number when the setting asks."""
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return

	w = World()
	_switch()
	invoice = _invoice(w)
	other = _invoice(w)
	invoice.cancel()
	amended = frappe.copy_doc(frappe.get_doc("Sales Invoice", invoice.name))
	amended.amended_from = invoice.name
	amended.docstatus = 0
	amended.insert(ignore_permissions=True)
	amended.submit()
	note = make_sales_return(other.name)
	note.insert(ignore_permissions=True)
	note.submit()
	expected = {amended.name: invoice.name, note.name: other.name}
	# Drop every entry and let the backfill rebuild them: the references come back from the documents.
	frappe.db.delete(ENTRY, {"company": COMPANY})
	frappe.db.delete("Voucher Register Counter", {"company": COMPANY})
	backfill.backfill(COMPANY)
	for name, original in expected.items():
		entry = frappe.get_doc(ENTRY, core.entry_of("Sales Invoice", name).name)
		assert entry.reference_voucher_no == original, (name, entry.reference_voucher_no)
		assert entry.reference_number == core.entry_of("Sales Invoice", original).register_number, (
			"the reference number is the original's"
		)

	# The old system's number as the reference number (never as the document number).
	frappe.db.set_single_value("Voucher Register Settings", "source_number_as_reference", 1)
	if frappe.get_meta("Journal Entry").has_field("accounting_import_voucher_number"):
		journal = w.journal_entry(
			[
				{"account": w.cash, "debit_in_account_currency": 10},
				{"account": w.income, "credit_in_account_currency": 10, "cost_center": w.center},
			],
			accounting_import_voucher_number="4711",
		)
		journal.submit()
		entry = frappe.get_doc(ENTRY, core.entry_of("Journal Entry", journal.name).name)
		assert entry.reference_number == 4711 and entry.register_number != 4711, (
			entry.reference_number,
			entry.register_number,
		)
	return "ok"
