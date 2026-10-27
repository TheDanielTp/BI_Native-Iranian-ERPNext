"""Persistent test entries in the Tafsili test company, and their verification.

``create()`` posts one submitted Journal Entry per form of entry a user can make (one or several
layers, optional and mandatory layers, alternative groups, split rows, other voucher types,
foreign currency, a memorandum section alone and next to financial rows, a cancelled entry, an
amended entry) and refuses the entries that must be refused. Each Tafsili value is first put
through the same link validation the form's cell runs, so a value the screen would erase is
caught here. ``verify()`` then reads everything back from the database.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_entries.create`` and ``.verify``.
Both are safe to repeat: an entry is created only once (found by its remark).
"""

import frappe
from frappe.utils import flt, nowdate

from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import (
	COMPANY,
	INTER_COMPANY,
	TAFSILI_FIELDS,
	_account_by_number,
	_account_case_names,
	_carried,
	_group_names,
	_leaf_names,
)

MARK = "تست تفصیلی: "
MEMO_GROUP = ("9101", "حساب‌های انتظامی آزمایشی")
MEMO_ACCOUNTS = {
	"guarantee": ("910101", "ضمانت‌نامه آزمایشی", "people"),
	"counter": ("920101", "طرف حساب انتظامی آزمایشی", None),
}


def _link_ok(account, layer, leaf):
	"""The check the Link control makes after a value is picked or typed in the cell."""
	from frappe.desk.search import search_widget

	result = frappe.call(
		search_widget,
		doctype="Tafsili Leaf",
		query="rahparvaz.tafsili.api.search_allowed_leaves",
		filters={"account": account, "layer": layer},
		as_dict=False,
		page_length=10,
		txt=leaf,
		for_link_validation=True,
	)
	return any(row[0] == leaf for row in result or [])


def _row(account, side, amount, *leaves, **extra):
	"""A journal row; ``leaves`` fill layers 1, 2, ... after passing the cell's link validation."""
	row = {"account": account, f"{side}_in_account_currency": amount, **extra}
	for layer, leaf in enumerate(leaves, 1):
		if leaf:
			assert _link_ok(account, layer, leaf), (
				f"The cell would erase {leaf} for layer {layer} of {account}"
			)
			row[f"tafsili_{layer}"] = leaf
	return row


def _memo_row(account, side, amount, *leaves):
	row = {"account": account, side: amount}
	for layer, leaf in enumerate(leaves, 1):
		if leaf:
			assert _link_ok(account, layer, leaf), (
				f"The cell would erase {leaf} for layer {layer} of {account}"
			)
			row[f"tafsili_{layer}"] = leaf
	return row


def _existing(key):
	return frappe.db.get_value(
		"Journal Entry", {"company": COMPANY, "user_remark": MARK + key}, ["name", "docstatus"], as_dict=True
	)


def _post(key, rows=None, memo=None, *, voucher_type="Journal Entry", cancel=False, **extra):
	"""Create and submit the entry once; later runs find it by its remark."""
	found = _existing(key)
	if found:
		return found.name
	document = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"voucher_type": voucher_type,
			"company": COMPANY,
			"posting_date": nowdate(),
			"user_remark": MARK + key,
			"accounts": rows or [],
			"memorandum_accounts": memo or [],
			**extra,
		}
	)
	document.insert(ignore_permissions=True)
	document.submit()
	if cancel:
		document.cancel()
	return document.name


def _refused(key, fragment, rows=None, memo=None, **extra):
	"""An entry that must be refused: its message is checked and nothing is kept."""
	frappe.db.savepoint("tafsili_refused")
	try:
		document = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"voucher_type": "Journal Entry",
				"company": COMPANY,
				"posting_date": nowdate(),
				"user_remark": MARK + key,
				"accounts": rows or [],
				"memorandum_accounts": memo or [],
				**extra,
			}
		)
		try:
			document.insert(ignore_permissions=True)
			document.submit()
		except frappe.ValidationError as error:
			assert fragment in str(error), f"{key}: refused for another reason: {error}"
			return True
		raise AssertionError(f"{key}: the entry was accepted but must be refused")
	finally:
		frappe.db.rollback(save_point="tafsili_refused")


def _memorandum_accounts():
	"""A small memorandum chart for the test company, with a Tafsili layer on the guarantee account."""
	from rahparvaz.tafsili.convert import set_account_layers

	root = frappe.get_all(
		"Account",
		filters={
			"company": COMPANY,
			"is_group": 1,
			"root_type": "Asset",
			"parent_account": ["in", ["", None]],
		},
		pluck="name",
		limit=1,
	)[0]
	code, title = MEMO_GROUP
	group = frappe.db.get_value("Account", {"company": COMPANY, "account_number": code})
	if not group:
		group = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"company": COMPANY,
					"account_name": title,
					"account_number": code,
					"parent_account": root,
					"is_group": 1,
					"is_memorandum": 1,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	names = {}
	groups = _group_names()
	for key, (number, name, layer_group) in MEMO_ACCOUNTS.items():
		account = frappe.db.get_value("Account", {"company": COMPANY, "account_number": number})
		if not account:
			doc = frappe.get_doc(
				{
					"doctype": "Account",
					"company": COMPANY,
					"account_name": name,
					"account_number": number,
					"parent_account": group,
					"is_group": 0,
				}
			)
			if layer_group:
				set_account_layers(
					doc,
					[
						{
							"layer_number": 1,
							"mandatory": 1,
							"restriction_type": "Entire Group",
							"tafsili_group": groups[layer_group],
						}
					],
				)
			account = doc.insert(ignore_permissions=True).name
		names[key] = account
	return names


def create():
	"""Post the test entries and check the refusals. Returns {key: Journal Entry}."""
	cases = _account_case_names()
	leaves = _leaf_names()
	plain, mandatory = cases["none"], cases["single_mandatory"]
	optional, multiple, mixed, alternative = (
		cases["single_optional"],
		cases["multiple_mandatory"],
		cases["multiple_mixed"],
		cases["alternative_restricted"],
	)
	person_a, person_b = leaves["person_a"], leaves["person_b"]
	contract_a, contract_b = leaves["contract_a"], leaves["contract_b"]
	branch_a, branch_b = leaves["branch_a"], leaves["branch_b"]
	memo = _memorandum_accounts()
	made = {}

	made["single_mandatory"] = _post(
		"single_mandatory", [_row(mandatory, "debit", 5000, person_a), _row(plain, "credit", 5000)]
	)
	made["three_layers"] = _post(
		"three_layers",
		[_row(multiple, "debit", 7000, person_a, contract_a, branch_a), _row(plain, "credit", 7000)],
	)
	made["mixed_required_only"] = _post(
		"mixed_required_only",
		[_row(mixed, "debit", 1200, person_b, None, branch_b), _row(plain, "credit", 1200)],
	)
	made["mixed_all_layers"] = _post(
		"mixed_all_layers",
		[
			_row(mixed, "debit", 3400, person_b, contract_b, branch_b),
			_row(mandatory, "credit", 3400, person_a),
		],
	)
	made["optional_empty"] = _post(
		"optional_empty", [_row(optional, "debit", 800), _row(plain, "credit", 800)]
	)
	made["optional_selected"] = _post(
		"optional_selected", [_row(optional, "debit", 900, contract_a), _row(plain, "credit", 900)]
	)
	made["alternative_groups"] = _post(
		"alternative_groups",
		[
			_row(alternative, "debit", 600, person_b),
			_row(alternative, "debit", 400, contract_a),
			_row(plain, "credit", 1000),
		],
	)
	made["split_rows"] = _post(
		"split_rows",
		[
			_row(mandatory, "debit", 3000, person_a),
			_row(mandatory, "debit", 2000, person_b),
			_row(plain, "credit", 5000),
		],
	)
	made["opening_entry"] = _post(
		"opening_entry",
		[_row(mandatory, "debit", 10000, person_a), _row(plain, "credit", 10000)],
		voucher_type="Opening Entry",
	)
	made["bank_entry"] = _post(
		"bank_entry",
		[_row(mandatory, "credit", 2500, person_b), _row(plain, "debit", 2500)],
		voucher_type="Bank Entry",
		cheque_no="TEST-1",
		cheque_date=nowdate(),
	)
	made["memorandum_only"] = _post(
		"memorandum_only",
		None,
		[
			_memo_row(memo["guarantee"], "debit", 1_000_000, person_a),
			_memo_row(memo["counter"], "credit", 1_000_000),
		],
	)
	made["financial_and_memorandum"] = _post(
		"financial_and_memorandum",
		[_row(mandatory, "debit", 4000, person_b), _row(plain, "credit", 4000)],
		[
			_memo_row(memo["guarantee"], "debit", 250_000, person_b),
			_memo_row(memo["counter"], "credit", 250_000),
		],
	)
	made["cancelled"] = _post(
		"cancelled", [_row(mandatory, "debit", 111, person_a), _row(plain, "credit", 111)], cancel=True
	)

	# Amended: the first version is cancelled, the second carries another Tafsili account.
	first = _post(
		"amended_original", [_row(mandatory, "debit", 222, person_a), _row(plain, "credit", 222)], cancel=True
	)
	if not _existing("amended_final"):
		original = frappe.get_doc("Journal Entry", first)
		amended = frappe.copy_doc(original)
		amended.amended_from = original.name
		amended.docstatus = 0
		amended.user_remark = MARK + "amended_final"
		amended.accounts[0].tafsili_1 = person_b
		amended.insert(ignore_permissions=True)
		amended.submit()
	made["amended_original"], made["amended_final"] = first, _existing("amended_final").name

	# Foreign currency: a USD account that needs a person, against the local plain account.
	made["foreign_currency"] = _post(
		"foreign_currency",
		[
			_row(_account_by_number("110204"), "debit", 2, person_a, exchange_rate=50_000),
			_row(plain, "credit", 100_000),
		],
		multi_currency=1,
	)

	# What must be refused.
	_refused("missing_mandatory", "mandatory", [_row(mandatory, "debit", 10), _row(plain, "credit", 10)])
	_refused(
		"leaf_not_allowed",
		"not allowed",
		[{**_row(mandatory, "debit", 10), "tafsili_1": contract_a}, _row(plain, "credit", 10)],
	)
	_refused(
		"layer_missing_on_account",
		"no Tafsili layer",
		[{**_row(plain, "debit", 10), "tafsili_1": person_a}, _row(plain, "credit", 10)],
	)
	_refused(
		"second_layer_missing",
		"mandatory",
		[_row(multiple, "debit", 10, person_a, contract_a), _row(plain, "credit", 10)],
	)
	_refused(
		"another_company",
		"another company",
		[{**_row(mandatory, "debit", 10), "tafsili_1": _foreign_leaf()}, _row(plain, "credit", 10)],
	)
	_refused(
		"memorandum_unbalanced",
		"balance",
		None,
		[_memo_row(memo["guarantee"], "debit", 10, person_a), _memo_row(memo["counter"], "credit", 9)],
	)
	_refused(
		"memorandum_in_financial_rows",
		"memorandum account",
		[
			{"account": memo["guarantee"], "debit_in_account_currency": 10, "tafsili_1": person_a},
			_row(plain, "credit", 10),
		],
	)
	_refused(
		"memorandum_missing_mandatory",
		"mandatory",
		None,
		[_memo_row(memo["guarantee"], "debit", 10), _memo_row(memo["counter"], "credit", 10)],
	)
	_refused(
		"memorandum_other_side_both",
		"positive debit or credit",
		None,
		[
			{"account": memo["guarantee"], "debit": 10, "credit": 10, "tafsili_1": person_a},
			_memo_row(memo["counter"], "credit", 10),
		],
	)
	frappe.db.commit()
	return made


def _foreign_leaf():
	return frappe.get_all("Tafsili Leaf", filters={"company": INTER_COMPANY}, pluck="name", limit=1)[0]


def verify():
	"""Read the entries back: every posting carries what its row carried, balances hold, the ledgers agree."""
	rows = frappe.get_all(
		"Journal Entry",
		filters={"company": COMPANY, "user_remark": ["like", MARK + "%"]},
		fields=["name", "docstatus", "user_remark", "voucher_type", "total_debit", "total_credit"],
		order_by="creation",
	)
	assert len(rows) >= 14, f"The test entries are missing: found {len(rows)}"
	report = {}
	for entry in rows:
		key = entry.user_remark.removeprefix(MARK)
		lines = frappe.get_all(
			"Journal Entry Account",
			filters={"parent": entry.name},
			fields=["name", "account", "debit", "credit", *TAFSILI_FIELDS],
			order_by="idx",
		)
		gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": entry.name, "is_cancelled": 0},
			fields=["account", "debit", "credit", *TAFSILI_FIELDS],
		)
		reversed_rows = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": entry.name, "is_cancelled": 1},
			fields=["account", "debit", "credit", *TAFSILI_FIELDS],
		)
		memo_rows = frappe.get_all(
			"Journal Entry Memorandum Account",
			filters={"parent": entry.name},
			fields=["account", "debit", "credit", *TAFSILI_FIELDS],
		)
		ledger = frappe.get_all(
			"Memorandum Ledger Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": entry.name, "is_cancelled": 0},
			fields=["account", "debit", "credit", *TAFSILI_FIELDS],
		)
		if entry.docstatus == 1:
			# Each posted GL row is one journal row: same account, amount and Tafsili values.
			assert sorted(_signature(lines)) == sorted(_signature(gl)), f"{key}: GL differs from the rows"
			assert round(sum(flt(row.debit) for row in gl), 2) == round(
				sum(flt(row.credit) for row in gl), 2
			), key
			assert sorted(_signature(memo_rows)) == sorted(_signature(ledger)), (
				f"{key}: memorandum ledger differs"
			)
			assert round(sum(flt(r.debit) for r in ledger), 2) == round(
				sum(flt(r.credit) for r in ledger), 2
			), key
			assert not reversed_rows, f"{key}: a live entry has reversal rows"
		else:
			assert not gl and not ledger, f"{key}: a cancelled entry still has live rows"
			# History keeps its Tafsili: the cancelled rows and their reversals carry the values of the rows.
			assert reversed_rows, f"{key}: a cancelled entry lost its history"
			assert {tuple(_carried(row).items()) for row in reversed_rows} == {
				tuple(_carried(row).items()) for row in lines
			}
		for row in lines + memo_rows:
			problem = rules.check_values(COMPANY, row.account, dict(_layers(row)))
			assert not problem or entry.docstatus == 2, f"{key}: {problem}"
		report[key] = {
			"entry": entry.name,
			"status": entry.docstatus,
			"type": entry.voucher_type,
			"rows": len(lines),
			"memorandum_rows": len(memo_rows),
			"tafsili_rows": sum(bool(_carried(row)) for row in lines + memo_rows),
		}
	return report


def _layers(row):
	return {
		layer: row.get(f"tafsili_{layer}") for layer in range(1, 5) if row.get(f"tafsili_{layer}")
	}.items()


def _signature(rows):
	return [
		(
			row.account,
			round(flt(row.debit), 2),
			round(flt(row.credit), 2),
			*(row.get(field) or "" for field in TAFSILI_FIELDS),
		)
		for row in rows
	]


def run_invoice_check():
	"""A Sales Invoice that moves stock: the item row's Tafsili reaches the income row only.

	ERPNext builds the inventory and cost-of-sales rows of an invoice from the same item row, so the
	row's layers must not follow it onto accounts that are not its own. Everything is rolled back.
	"""
	from rahparvaz.tafsili.convert import set_account_layers
	from rahparvaz.tafsili.sample_data import _ensure_account, _ensure_transaction_masters

	company = frappe.get_doc("Company", COMPANY)
	income, expense = _account_by_number("410101"), _account_by_number("510101")
	receivable = _account_by_number("110203")
	frappe.db.savepoint("tafsili_invoice")
	try:
		masters = _ensure_transaction_masters(company, {"bank": _account_by_number("110201")})
		parent = frappe.db.get_value("Account", {"company": COMPANY, "account_number": "110100"})
		stock = _ensure_account(COMPANY, "موجودی کالای آزمایشی", "110301", parent, account_type="Stock")
		company.db_set("default_inventory_account", stock)
		company.db_set("stock_adjustment_account", expense)
		group = _group_names()["people"]
		leaf = _leaf_names()["person_a"]
		account = frappe.get_doc("Account", income)
		set_account_layers(account, [{"layer_number": 1, "tafsili_group": group, "mandatory": 0}])
		account.save(ignore_permissions=True)
		warehouse = masters["warehouses"][0]
		frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"company": COMPANY,
				"posting_date": nowdate(),
				"items": [
					{
						"item_code": masters["stock_item"],
						"qty": 10,
						"basic_rate": 100,
						"t_warehouse": warehouse,
						"expense_account": expense,
						"cost_center": masters["cost_center"],
					}
				],
			}
		).insert(ignore_permissions=True).submit()
		invoice = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": masters["customer"],
				"debit_to": receivable,
				"receivable_tafsili_1": leaf,
				"currency": "IRR",
				"conversion_rate": 1,
				"posting_date": nowdate(),
				"due_date": nowdate(),
				"update_stock": 1,
				"items": [
					{
						"item_code": masters["stock_item"],
						"qty": 1,
						"rate": 150,
						"warehouse": warehouse,
						"income_account": income,
						"expense_account": expense,
						"cost_center": masters["cost_center"],
						"tafsili_1": leaf,
					}
				],
			}
		)
		invoice.insert(ignore_permissions=True)
		invoice.submit()
		posted = {
			row.account: row.tafsili_1
			for row in frappe.get_all(
				"GL Entry",
				filters={"voucher_type": "Sales Invoice", "voucher_no": invoice.name, "is_cancelled": 0},
				fields=["account", "tafsili_1"],
			)
		}
		assert posted[receivable] == leaf and posted[income] == leaf, posted
		assert not posted[stock] and not posted[expense], (
			f"the item's Tafsili leaked onto a system row: {posted}"
		)
		return {"invoice": invoice.name, "gl_accounts": len(posted)}
	finally:
		frappe.db.rollback(save_point="tafsili_invoice")
		frappe.clear_messages()
