"""Checks for opening balances from Excel (slice C4): the sheet is checked row by row, must balance, is posted as Opening Entry
vouchers in chunks, and is tied out against the ledger by account and Tafsili account.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_opening.run_all``. Every check runs in a savepoint in the test company.
"""

import frappe
from frappe.utils import nowdate

from rahparvaz.memorandum.test_memorandum import _isolated
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili import opening
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number
from rahparvaz.tafsili.test_layers import _group, _leaf
from rahparvaz.tafsili.test_matrix import World, ledger

HEADER = ["حساب", "تفصیلی 1", "تفصیلی 2", "نوع طرف حساب", "طرف حساب", "مرکز هزینه", "بدهکار", "بستانکار"]


def run_all():
	results = {}
	for check in (run_dry_run_check, run_row_errors_check, run_post_and_tie_out_check, run_chunks_check):
		results[check.__name__] = check()
	return results


class OpeningWorld(World):
	def __init__(self):
		super().__init__()
		self.banks = _group(COMPANY, "9661", "opening banks")
		self.bank_a = _leaf(COMPANY, self.banks.name, "1", "bank a").name
		self.bank_b = _leaf(COMPANY, self.banks.name, "2", "bank b").name
		parent = frappe.db.get_value("Account", _account_by_number("210101"), "parent_account")
		self.bank = self._account(
			"Zz OB Bank",
			frappe.db.get_value("Account", _account_by_number("110202"), "parent_account"),
			{
				1: (1, [(self.banks.name, rules.ALL, [])]),
			},
		)
		self.capital = self._account("Zz OB Capital", parent, {})
		self.temporary = opening.temporary_account(COMPANY) or self._account(
			"Zz OB Temporary", parent, {}, account_type="Temporary"
		)

	def sheet(self, *rows):
		return [HEADER, *rows]

	def good_rows(self):
		customer = self.masters["customer"]
		return [
			[self.receivable, "", "", "Customer", customer, "", 1000, ""],
			[self.bank, "9661/1", "", "", "", "", 600, ""],
			[self.bank, "9661/2", "", "", "", "", 400, ""],
			[self.capital, "", "", "", "", "", "", 2000],
		]


@_isolated
def run_dry_run_check():
	w = OpeningWorld()
	result = opening.import_opening(COMPANY, w.sheet(*w.good_rows()), nowdate(), w.temporary, dry_run=True)
	assert not result["errors"], result["errors"]
	assert (
		result["rows"] == 4
		and result["debit"] == 2000
		and result["credit"] == 2000
		and result["vouchers"] == []
	)
	# Persian digits in codes and amounts, the account by its number, are read as the Latin ones.
	number = frappe.db.get_value("Account", w.bank, "account_number")
	rows = w.good_rows()
	rows[1][1], rows[1][6] = "۹۶۶۱/۱", "۶۰۰"
	if number:
		rows[1][0] = number
	again = opening.import_opening(COMPANY, w.sheet(*rows), nowdate(), w.temporary, dry_run=True)
	assert not again["errors"] and again["debit"] == 2000, again
	assert not frappe.get_all(
		"Journal Entry", filters={"is_opening": "Yes", "company": COMPANY, "user_remark": ["like", "%Excel%"]}
	), "a dry run writes nothing"
	return "ok"


@_isolated
def run_row_errors_check():
	w = OpeningWorld()
	customer = w.masters["customer"]
	income = w.income

	def errors(*rows):
		result = opening.import_opening(COMPANY, w.sheet(*rows), nowdate(), w.temporary, dry_run=True)
		return {item["row"]: item["message"] for item in result["errors"]}

	found = errors(
		[w.receivable, "", "", "", "", "", 1000, ""],  # row 2: a party account without a party
		[w.bank, "", "", "", "", "", 600, ""],  # row 3: mandatory layer, two leaves, nothing fills it
		[w.bank, "9661/99", "", "", "", "", 600, ""],  # row 4: not a Tafsili account of the layer
		[income, "", "", "", "", "", 5, ""],  # row 5: profit and loss
		[w.capital, "", "", "", "", "", 5, 5],  # row 6: both sides
		[w.capital, "", "", "", "", "", "abc", ""],  # row 7: not a number
		["999999-none", "", "", "", "", "", 5, ""],  # row 8: unknown account
		[w.receivable, "", "", "Customer", customer, "", 1000, ""],  # row 9 is fine; the sheet is unbalanced
	)
	assert set(found) == {2, 3, 4, 5, 6, 7, 8, None}, found
	assert "needs a party" in found[2] or "party" in found[2]
	assert "9661/99" in found[4], found[4]
	assert "balance-sheet" in found[5] or "income or expense" in found[5], found[5]
	assert "must balance" in found[None] or "balance" in found[None], found[None]
	# Nothing is posted when there is any problem.
	result = opening.import_opening(
		COMPANY, w.sheet([w.capital, "", "", "", "", "", 5, ""]), nowdate(), w.temporary, dry_run=False
	)
	assert result["errors"] and not result["vouchers"]
	return "ok"


@_isolated
def run_post_and_tie_out_check():
	w = OpeningWorld()
	result = opening.import_opening(COMPANY, w.sheet(*w.good_rows()), nowdate(), w.temporary, dry_run=False)
	assert not result["errors"], result["errors"]
	assert len(result["vouchers"]) == 1 and result["tie_out"]["temporary_net"] == 0, result
	voucher = frappe.get_doc("Journal Entry", result["vouchers"][0])
	assert voucher.docstatus == 1 and voucher.voucher_type == "Opening Entry" and voucher.is_opening == "Yes"
	rows = {
		(account, leaf): (debit, credit)
		for account, leaf, _t2, debit, credit in ledger("Journal Entry", voucher.name)
	}
	assert rows[(w.receivable, w.leaves["customer"])] == (1000, 0), (
		"the person is derived from the party, as a voucher would"
	)
	assert rows[(w.bank, w.bank_a)] == (600, 0) and rows[(w.bank, w.bank_b)] == (400, 0), rows
	assert not [key for key in rows if key[0] == w.temporary], (
		"a balanced sheet leaves nothing in the temporary account"
	)
	return "ok"


@_isolated
def run_chunks_check():
	w = OpeningWorld()
	original = opening.CHUNK
	opening.CHUNK = 2
	try:
		result = opening.import_opening(
			COMPANY, w.sheet(*w.good_rows()), nowdate(), w.temporary, dry_run=False
		)
	finally:
		opening.CHUNK = original
	assert not result["errors"], result["errors"]
	assert len(result["vouchers"]) == 2, result["vouchers"]
	# Each chunk is balanced against the temporary account; together they net to zero (the tie-out checked it).
	net = frappe.db.sql(
		"select sum(debit - credit) from `tabGL Entry` where account = %s and voucher_no in %s and is_cancelled = 0",
		(w.temporary, tuple(result["vouchers"])),
	)[0][0]
	assert abs(net or 0) < 0.005, net
	assert any(
		frappe.db.sql(
			"select 1 from `tabGL Entry` where account = %s and voucher_no = %s", (w.temporary, name)
		)
		for name in result["vouchers"]
	), "a chunk that does not balance by itself uses the temporary account"
	return "ok"
