"""Checks for open cheques from Excel (onboarding): the sheet, the opening cheques, the tie-out with the opening entry, and the steps after.

Run with ``bench --site <site> execute rahparvaz.cheque.test_opening.run_all``. Every check runs in a savepoint in the test company.
"""

import frappe
from frappe.utils import add_days, nowdate

from rahparvaz.cheque import opening as cheque_opening
from rahparvaz.cheque.test_cheque import ChequeWorld, balance
from rahparvaz.memorandum.test_memorandum import _isolated
from rahparvaz.tafsili import opening as balances
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _leaf

HEADER = [
	"نوع",
	"شماره چک",
	"شناسه صیاد",
	"مبلغ",
	"تاریخ صدور",
	"تاریخ سررسید",
	"بانک",
	"نوع طرف حساب",
	"طرف حساب",
	"حساب بانکی شرکت",
	"وضعیت",
	"تفصیلی",
]


def run_all():
	results = {}
	for check in (run_sheet_check, run_import_and_reconcile_check, run_steps_after_opening_check):
		results[check.__name__] = check()
	return results


def w_parent(world):
	"""A liability account to take the parent of the temporary and capital accounts from."""
	return world.notes_payable


class OpeningChequeWorld(ChequeWorld):
	def __init__(self):
		super().__init__()
		self.open_leaves = {
			number: _leaf(COMPANY, self.cheque_group.name, str(number), f"open cheque {number}").name
			for number in (1, 2, 3, 4)
		}
		parent = frappe.db.get_value("Account", w_parent(self), "parent_account")
		self.temporary = balances.temporary_account(COMPANY) or self._account(
			"Zz CO Temporary", parent, {}, account_type="Temporary"
		)
		self.capital = self._account("Zz CO Capital", parent, {})
		self.customer = self.masters["customer"]
		self.supplier = self.masters["supplier"]

	def rows(self, *extra):
		today = nowdate()
		due = add_days(today, 20)
		return [
			HEADER,
			[
				"Received",
				"۱۰۰۱",
				"1234567890123456",
				"1,000,000",
				"1405/06/01",
				due,
				"ملی",
				"Customer",
				self.customer,
				"",
				"In Hand",
				"9671/1",
			],
			[
				"دریافتنی",
				"1002",
				"",
				500000,
				today,
				due,
				"",
				"Customer",
				self.customer,
				self.bank_account,
				"در جریان وصول",
				"9671/2",
			],
			[
				"Received",
				"1003",
				"",
				300000,
				today,
				due,
				"",
				"Customer",
				self.customer,
				"",
				"Returned",
				"9671/3",
			],
			["Issued", "2001", "", 250000, today, due, "", "Supplier", self.supplier, "", "", "9671/4"],
			*extra,
		]


@_isolated
def run_sheet_check():
	w = OpeningChequeWorld()
	dry = cheque_opening.import_open_cheques(COMPANY, w.rows(), dry_run=True)
	assert not dry["errors"] and dry["rows"] == 4, dry
	assert frappe.db.count("Cheque", {"company": COMPANY}) == 0, "a dry run writes nothing"
	# Jalali dates, Persian digits and Excel dates are all read.
	assert str(cheque_opening.parse_date("1405/06/01")) == "2026-08-23"
	assert str(cheque_opening.parse_date("۱۴۰۵/۰۶/۰۱")) == "2026-08-23"
	assert str(cheque_opening.parse_date("2026-08-23")) == "2026-08-23"

	def errors(*rows):
		result = cheque_opening.import_open_cheques(COMPANY, [HEADER, *rows], dry_run=True)
		return {item["row"]: item["message"] for item in result["errors"]}

	today, due = nowdate(), add_days(nowdate(), 20)
	bad = errors(
		["Cheque", "1", "", 100, today, due, "", "Customer", w.customer, "", "In Hand", ""],  # 2 type
		["Received", "2", "", 100, today, due, "", "Customer", "Nobody At All", "", "In Hand", ""],  # 3 party
		["Received", "3", "", 100, today, "", "", "Customer", w.customer, "", "In Hand", ""],  # 4 due date
		["Received", "4", "", 100, today, due, "", "Customer", w.customer, "", "Collected", ""],  # 5 status
		[
			"Received",
			"5",
			"",
			100,
			today,
			due,
			"",
			"Customer",
			w.customer,
			"",
			"In Hand",
			"9672/1",
		],  # 6 group that takes no cheques
		[
			"Received",
			"6",
			"",
			100,
			today,
			due,
			"",
			"Customer",
			w.customer,
			"",
			"In Collection",
			"",
		],  # 7 collecting bank missing
		[
			"Received",
			"7",
			"",
			100,
			today,
			"31/31/31",
			"",
			"Customer",
			w.customer,
			"",
			"In Hand",
			"",
		],  # 8 date
		["Received", "8", "", 100, today, due, "", "Customer", w.customer, "", "In Hand", "9671/1"],  # 9 ok
		[
			"Received",
			"9",
			"",
			100,
			today,
			due,
			"",
			"Customer",
			w.customer,
			"",
			"In Hand",
			"9671/1",
		],  # 10 same leaf twice
		[
			"Received",
			"10",
			"",
			100,
			today,
			due,
			"",
			"Customer",
			w.customer,
			"",
			"In Hand",
			"9671/77",
		],  # 11 no such account
	)
	assert set(bad) == {2, 3, 4, 5, 6, 7, 8, 10, 11}, bad
	assert (
		"cheque type" in bad[2]
		and "does not take cheques" in bad[6]
		and "collecting" in bad[7]
		and "on another row" in bad[10]
	), bad
	return "ok"


@_isolated
def run_import_and_reconcile_check():
	w = OpeningChequeWorld()
	result = cheque_opening.import_open_cheques(COMPANY, w.rows(), dry_run=False)
	assert not result["errors"] and len(result["cheques"]) == 4, result
	cheques = {row["row"]: frappe.get_doc("Cheque", row["cheque"]) for row in result["cheques"]}
	first = cheques[2]
	assert (
		first.docstatus == 1
		and first.opening_balance
		and first.status == "In Hand"
		and not first.opening_voucher
	)
	assert (
		cheques[3].status == "In Collection"
		and cheques[4].status == "Returned"
		and cheques[5].status == "Issued"
	)
	assert (
		str(first.issue_date) == "2026-08-23"
		and first.cheque_number == "1001"
		and first.sayad_id == "1234567890123456"
	)
	assert not frappe.db.sql("select 1 from `tabPayment Entry` where cheque = %s", first.name), (
		"an opening cheque posts nothing"
	)
	assert w.leaf_of(first) == w.open_leaves[1], "the sheet's Tafsili account is connected to the cheque"
	history = frappe.get_all("Cheque History", filters={"parent": first.name}, fields=["to_status", "note"])
	assert history and history[0].to_status == "In Hand"

	# Without the opening entry every cheque is missing from the ledger.
	missing = cheque_opening.reconcile(COMPANY)
	assert len(missing) == 4 and all(row["actual"] == 0 for row in missing), missing

	# The opening entry (C4) carries the notes accounts with the person and the cheque's Tafsili account.
	sheet = [
		["Account", "Tafsili 1", "Tafsili 2", "Debit", "Credit"],
		[w.notes_receivable, w.leaves["customer"], w.open_leaves[1], 1000000, ""],
		[w.in_collection, w.bank_leaf, w.open_leaves[2], 500000, ""],
		[w.returned, w.leaves["customer"], w.open_leaves[3], 300000, ""],
		[w.notes_payable, w.leaves["supplier"], w.open_leaves[4], "", 250000],
		[w.capital, "", "", "", 1550000],
	]
	posted = balances.import_opening(COMPANY, sheet, nowdate(), w.temporary, dry_run=False)
	assert not posted["errors"], posted["errors"]
	assert cheque_opening.reconcile(COMPANY) == [], cheque_opening.reconcile(COMPANY)

	# A wrong amount in the opening entry shows as a difference.
	cheques[2].reload()
	frappe.db.set_value("Cheque", cheques[2].name, "amount", 900000)
	differences = cheque_opening.reconcile(COMPANY)
	assert [(row["cheque"], row["difference"]) for row in differences] == [(cheques[2].name, 100000)], (
		differences
	)
	frappe.db.set_value("Cheque", cheques[2].name, "amount", 1000000)

	# Nothing is registered when any row is wrong.
	again = cheque_opening.import_open_cheques(
		COMPANY,
		w.rows(
			[
				"Received",
				"9",
				"",
				1,
				nowdate(),
				add_days(nowdate(), 5),
				"",
				"Customer",
				"Nobody",
				"",
				"In Hand",
				"",
			]
		),
		dry_run=False,
	)
	assert again["errors"] and again["cheques"] == [] and frappe.db.count("Cheque", {"company": COMPANY}) == 4
	return "ok"


@_isolated
def run_steps_after_opening_check():
	w = OpeningChequeWorld()
	result = cheque_opening.import_open_cheques(COMPANY, w.rows(), dry_run=False)
	cheques = {row["row"]: frappe.get_doc("Cheque", row["cheque"]) for row in result["cheques"]}
	sheet = [
		["Account", "Tafsili 1", "Tafsili 2", "Debit", "Credit"],
		[w.notes_receivable, w.leaves["customer"], w.open_leaves[1], 1000000, ""],
		[w.in_collection, w.bank_leaf, w.open_leaves[2], 500000, ""],
		[w.returned, w.leaves["customer"], w.open_leaves[3], 300000, ""],
		[w.notes_payable, w.leaves["supplier"], w.open_leaves[4], "", 250000],
		[w.capital, "", "", "", 1550000],
	]
	balances.import_opening(COMPANY, sheet, nowdate(), w.temporary, dry_run=False)

	held = cheques[2]
	held.own_bank_account = w.bank_account
	held.db_set("own_bank_account", w.bank_account)
	held.run_step("deposit")
	held.run_step("collect")
	assert balance(w.notes_receivable, w.open_leaves[1]) == 0, (
		"the opening balance on the notes account is released by the steps"
	)
	assert balance(w.bank_ledger) == 1000000
	collecting = cheques[3]
	collecting.run_step("collect")
	assert balance(w.in_collection, w.open_leaves[2]) == 0
	returned = cheques[4]
	returned.run_step("give_back")
	assert balance(w.returned, w.open_leaves[3]) == 0
	issued = cheques[5]
	issued.run_step("clear", bank_account=w.bank_account)
	assert balance(w.notes_payable, w.open_leaves[4]) == 0
	assert cheque_opening.reconcile(COMPANY) == [], "nothing is open any more"
	# An opening cheque that is still in hand can be cancelled (its balance stays in the opening entry).
	spare = w.cheque(connect=False, opening_balance=1, status="In Hand")
	spare.submit()
	spare.cancel()
	assert frappe.db.get_value("Cheque", spare.name, "status") == "Cancelled"
	return "ok"
