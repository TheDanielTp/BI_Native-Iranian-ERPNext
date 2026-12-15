"""Checks for the person card (report J2). Run with ``bench --site <site> execute rahparvaz.person_card.test_card.run_all``."""

import frappe
from frappe.utils import add_days, nowdate

from rahparvaz.cheque.test_cheque import ChequeWorld
from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.party_identity import checks
from rahparvaz.person_card import card
from rahparvaz.tafsili.sample_data import COMPANY


def run_all():
	return {"run_card_check": run_card_check()}


@_isolated
def run_card_check():
	w = ChequeWorld()
	code = checks.make_national_code("246813579")
	frappe.db.set_value("Customer", w.masters["customer"], "ir_national_code", code)
	frappe.db.set_value("Supplier", w.masters["supplier"], "ir_national_code", code)
	invoice = w.sales_invoice(rate=1000)
	invoice.submit()
	purchase = w.purchase_invoice(rate=500)
	purchase.submit()
	cheque = w.cheque(amount=300)
	cheque.submit()

	# From the customer's Tafsili account the card finds the supplier role through the shared national code.
	rows = card.card(frappe._dict(company=COMPANY, leaf=w.leaves["customer"]))
	sections = {}
	for row in rows:
		sections.setdefault(row["section"], []).append(row)
	roles = {(row["reference_doctype"], row["reference"]) for row in sections["Roles"]}
	assert roles == {("Customer", w.masters["customer"]), ("Supplier", w.masters["supplier"])}, roles
	assert any(code in (row.get("note") or "") for row in sections["Identity"])
	accounts = {row["reference"]: row for row in sections["Balances by Account"] if row.get("reference")}
	assert w.receivable in accounts and w.payable in accounts and w.notes_receivable in accounts, (
		accounts.keys()
	)
	assert accounts[w.receivable]["balance"] == 700 and accounts[w.payable]["balance"] == -500, accounts
	total = next(row for row in sections["Balances by Account"] if row.get("bold"))
	assert total["debit"] - total["credit"] == total["balance"]
	assert {row["reference"] for row in sections["Open Invoices"]} == {invoice.name, purchase.name}
	assert [row["reference"] for row in sections["Open Cheques"]] == [cheque.name] and sections[
		"Open Cheques"
	][0]["balance"] == 300

	# From the supplier it is the same person.
	again = card.card(frappe._dict(company=COMPANY, party_type="Supplier", party=w.masters["supplier"]))
	assert {row["reference"] for row in again if row["section"] == "Open Invoices"} == {
		invoice.name,
		purchase.name,
	}
	# A person with no identity number is just the one party and its own accounts.
	alone = card.card(frappe._dict(company=COMPANY, party_type="Customer", party=w.masters["customer_b"]))
	assert [row["reference"] for row in alone if row["section"] == "Roles"] == [w.masters["customer_b"]]
	_expect_error(lambda: card.card(frappe._dict(company=COMPANY)), "Choose the person")
	# The report itself doesn't raise without a person (that would fill the Error Log): no rows, the hint as its message.
	errors = frappe.db.count("Error Log")
	columns, report_rows, message = card.report(frappe._dict(company=COMPANY, party_type="Customer"))
	assert report_rows == [] and len(columns) >= 7 and message == card.choose_person_message(), message
	assert frappe.db.count("Error Log") == errors
	# The as-on date leaves later postings out.
	early = card.card(frappe._dict(company=COMPANY, leaf=w.leaves["customer"], as_on=add_days(nowdate(), -5)))
	assert not [row for row in early if row["section"] == "Open Invoices"]
	columns, report_rows = card.report(frappe._dict(company=COMPANY, leaf=w.leaves["customer"]))
	assert report_rows[0].get("is_header") and len(columns) >= 7
	return "ok"
