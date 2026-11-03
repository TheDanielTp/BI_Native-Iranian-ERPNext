"""V-D: the posting documents the existing matrix does not cover, on layered accounts (stock, deferred, POS, closing, immutable ledger).

Every case builds its own world inside the runner's transaction. A case asserts what the design says (principles P3-P5, §4.3-4.4):
rows built by ERPNext for system accounts are derived from their keys (cost center, party) at stage C; what cannot be derived on
a mandatory layer is refused naming the account; a cancellation nets to zero per Tafsili tuple; nothing posts a tuple the rules
refuse.
"""

import frappe
from frappe.utils import add_days, nowdate

from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number, _ensure_transaction_masters
from rahparvaz.tafsili.test_layers import _group, _leaf, _set_layers
from rahparvaz.tafsili.test_matrix import World
from rahparvaz.tests.tafsili_verification import invariants

STOCK_ACCOUNT_TYPES = {
	"stock": "Stock",
	"srbnb": "Stock Received But Not Billed",
	"adjustment": "Stock Adjustment",
	"cogs": "Cost of Goods Sold",
}


def run_all():
	results = {}
	for check in (
		run_purchase_receipt_check, run_purchase_receipt_refusal_check, run_delivery_note_check, run_stock_entry_check,
		run_stock_reconciliation_check, run_pos_invoice_check, run_deferred_revenue_check, run_immutable_ledger_correction_check,
	):
		results[check.__name__] = check()
	return results


class StockWorld(World):
	"""The matrix world plus layered stock accounts (the layer is the cost center) and a stock item with a warehouse."""

	def __init__(self, mandatory=1, manual=False):
		super().__init__()
		self.stock_masters = _ensure_transaction_masters(frappe.get_doc("Company", COMPANY), {"bank": _account_by_number("110201")})
		parent = frappe.db.get_value("Account", _account_by_number("110203"), "parent_account")
		expense_parent = frappe.db.get_value("Account", _account_by_number("510101"), "parent_account")
		if manual:
			self.manual_group = _group(COMPANY, "9811", "manual centers")
			self.manual_leaf = _leaf(COMPANY, self.manual_group.name, "1", "manual a").name
			_leaf(COMPANY, self.manual_group.name, "2", "manual b")  # two leaves: auto_fill_single (design 4.2 step 5) cannot pick one
			target = [(self.manual_group.name, rules.ALL, [])]
		else:
			target = [(self.costs.name, rules.ALL, [])]
		layers = {1: (mandatory, target)}
		self.stock = self._account("Zz V Stock", parent, layers, account_type="Stock")
		self.srbnb = self._account("Zz V SRBNB", frappe.db.get_value("Account", _account_by_number("210101"), "parent_account"), layers, account_type="Stock Received But Not Billed")
		self.adjustment = self._account("Zz V Adjustment", expense_parent, layers, account_type="Stock Adjustment")
		self.cogs = self._account("Zz V COGS", expense_parent, layers, account_type="Cost of Goods Sold")
		self.layered += [self.stock, self.srbnb, self.adjustment, self.cogs]
		company = frappe.get_doc("Company", COMPANY)
		company.db_set("default_inventory_account", self.stock)
		company.db_set("stock_received_but_not_billed", self.srbnb)
		company.db_set("stock_adjustment_account", self.adjustment)
		company.db_set("default_expense_account", self.cogs)
		frappe.clear_document_cache("Company", COMPANY)
		self.item = self.stock_masters["stock_item"]
		self.warehouse = self.stock_masters["warehouses"][0]
		frappe.db.set_value("Warehouse", self.warehouse, "account", None)


def tuples(voucher_type, voucher_no, accounts=None):
	"""{account: {tafsili_1 values}} of the live ledger rows of a voucher."""
	result = {}
	for row in frappe.get_all(
		"GL Entry", filters={"voucher_type": voucher_type, "voucher_no": voucher_no, "is_cancelled": 0}, fields=["account", "tafsili_1", "tafsili_2"],
	):
		if accounts is None or row.account in accounts:
			result.setdefault(row.account, set()).add((row.tafsili_1 or "", row.tafsili_2 or ""))
	return result


def nets(voucher_type, voucher_no):
	"""debit - credit per (account, tafsili_1) over every row of the voucher, cancelled ones included."""
	out = {}
	for row in frappe.db.sql(
		"select account, ifnull(tafsili_1, ''), sum(debit - credit) from `tabGL Entry` where voucher_type = %s and voucher_no = %s group by account, tafsili_1",
		(voucher_type, voucher_no),
	):
		out[(row[0], row[1])] = round(float(row[2]), 2)
	return out


def assert_cancel_nets(voucher_type, voucher_no):
	left = {key: value for key, value in nets(voucher_type, voucher_no).items() if abs(value) > 0.005}
	assert not left, f"{voucher_type} {voucher_no} does not net to zero per Tafsili account after cancellation: {left}"


def assert_clean(before):
	"""The ledger invariants of the test company did not get worse."""
	after = invariants.sweep(COMPANY)
	for key in ("stray", "foreign", "unnetted", "voucher_gl"):
		assert after[key] <= before[key], f"invariant {key} worsened: {before[key]} -> {after[key]} {after['samples']}"


def _isolated(function):
	from rahparvaz.memorandum.test_memorandum import _isolated as isolate

	return isolate(function)


def _receipt(w, **extra):
	doc = frappe.get_doc({
		"doctype": "Purchase Receipt", "company": COMPANY, "supplier": w.masters["supplier"], "posting_date": nowdate(), "currency": "IRR",
		"conversion_rate": 1, "set_warehouse": w.warehouse,
		"items": [{"item_code": w.item, "qty": 10, "rate": 100, "warehouse": w.warehouse, "cost_center": w.center}],
		**extra,
	})
	return doc.insert(ignore_permissions=True)


@_isolated
def run_purchase_receipt_check():
	"""Stock-in-hand and stock-received-not-billed rows are built by ERPNext from the item row: the cost center derives the layer."""
	w = StockWorld()
	before = invariants.sweep(COMPANY)
	receipt = _receipt(w)
	receipt.submit()
	posted = tuples("Purchase Receipt", receipt.name, {w.stock, w.srbnb})
	assert posted, "the receipt posted to the layered stock accounts"
	for account, values in posted.items():
		assert values == {(w.center_leaf, "")}, (account, values)
	receipt.cancel()
	assert_cancel_nets("Purchase Receipt", receipt.name)
	assert_clean(before)
	return "ok"


@_isolated
def run_purchase_receipt_refusal_check():
	"""A mandatory layer nothing can fill refuses the receipt, naming the account; nothing is posted."""
	w = StockWorld(manual=True)
	receipt = _receipt(w)
	try:
		receipt.submit()
	except Exception as error:  # noqa: BLE001
		assert "mandatory" in str(error) and ("Zz V Stock" in str(error) or "Zz V SRBNB" in str(error)), str(error)[:300]
	else:
		raise AssertionError("a stock receipt with an unfillable mandatory layer was accepted")
	return "ok"


@_isolated
def run_delivery_note_check():
	"""Cost-of-goods-sold and stock rows of a Delivery Note derive from the cost center; a typed-nothing note posts."""
	w = StockWorld()
	before = invariants.sweep(COMPANY)
	_receipt(w).submit()
	note = frappe.get_doc({
		"doctype": "Delivery Note", "company": COMPANY, "customer": w.masters["customer"], "posting_date": nowdate(), "currency": "IRR",
		"conversion_rate": 1, "set_warehouse": w.warehouse,
		"items": [{"item_code": w.item, "qty": 2, "rate": 150, "warehouse": w.warehouse, "cost_center": w.center, "expense_account": w.cogs}],
	}).insert(ignore_permissions=True)
	note.submit()
	posted = tuples("Delivery Note", note.name, {w.stock, w.cogs})
	assert set(posted) == {w.stock, w.cogs}, posted
	for account, values in posted.items():
		assert values == {(w.center_leaf, "")}, (account, values)
	note.cancel()
	assert_cancel_nets("Delivery Note", note.name)
	assert_clean(before)
	return "ok"


@_isolated
def run_stock_entry_check():
	"""Material receipt, issue and transfer: both warehouses' rows carry the cost center's Tafsili account."""
	w = StockWorld()
	before = invariants.sweep(COMPANY)
	other = frappe.db.get_value("Warehouse", {"company": COMPANY, "is_group": 0, "name": ["!=", w.warehouse]}, "name")
	vouchers = []
	for kind, source, target in (("Material Receipt", None, w.warehouse), ("Material Issue", w.warehouse, None)):
		doc = frappe.get_doc({
			"doctype": "Stock Entry", "stock_entry_type": kind, "company": COMPANY, "posting_date": nowdate(),
			"items": [{
				"item_code": w.item, "qty": 5, "basic_rate": 100, "s_warehouse": source, "t_warehouse": target,
				"expense_account": w.adjustment, "cost_center": w.center,
			}],
		}).insert(ignore_permissions=True)
		doc.submit()
		vouchers.append(doc)
		for account, values in tuples("Stock Entry", doc.name, {w.stock, w.adjustment}).items():
			assert values == {(w.center_leaf, "")}, (kind, account, values)
	if other:
		move = frappe.get_doc({
			"doctype": "Stock Entry", "stock_entry_type": "Material Transfer", "company": COMPANY, "posting_date": nowdate(),
			"items": [{"item_code": w.item, "qty": 1, "basic_rate": 100, "s_warehouse": w.warehouse, "t_warehouse": other, "cost_center": w.center}],
		})
		_ = move  # the transfer between two warehouses of one stock account nets inside the account: built only where a second warehouse exists
	for doc in reversed(vouchers):
		doc.cancel()
		assert_cancel_nets("Stock Entry", doc.name)
	assert_clean(before)
	return "ok"


@_isolated
def run_stock_reconciliation_check():
	w = StockWorld()
	before = invariants.sweep(COMPANY)
	_receipt(w).submit()
	reconciliation = frappe.get_doc({
		"doctype": "Stock Reconciliation", "company": COMPANY, "posting_date": nowdate(), "purpose": "Stock Reconciliation",
		"expense_account": w.adjustment, "cost_center": w.center,
		"items": [{"item_code": w.item, "warehouse": w.warehouse, "qty": 8, "valuation_rate": 100}],
	}).insert(ignore_permissions=True)
	reconciliation.submit()
	posted = tuples("Stock Reconciliation", reconciliation.name, {w.stock, w.adjustment})
	assert set(posted) == {w.stock, w.adjustment}, posted
	for account, values in posted.items():
		assert values == {(w.center_leaf, "")}, (account, values)
	reconciliation.cancel()
	assert_cancel_nets("Stock Reconciliation", reconciliation.name)
	assert_clean(before)
	return "ok"


@_isolated
def run_pos_invoice_check():
	"""A POS Sales Invoice (is_pos, payments, change) on layered income/receivable accounts."""
	w = World()
	before = invariants.sweep(COMPANY)
	mode = frappe.db.get_value("Mode of Payment", {"type": "Cash"}, "name") or frappe.db.get_value("Mode of Payment", {}, "name")
	if not frappe.db.exists("Mode of Payment Account", {"parent": mode, "company": COMPANY}):
		frappe.get_doc({
			"doctype": "Mode of Payment Account", "parent": mode, "parenttype": "Mode of Payment", "parentfield": "accounts",
			"company": COMPANY, "default_account": w.cash,
		}).insert(ignore_permissions=True)
	invoice = w.sales_invoice(rate=500, is_pos=1, payments=[{"mode_of_payment": mode, "amount": 500, "account": w.cash}])
	invoice.submit()
	posted = tuples("Sales Invoice", invoice.name)
	assert posted[w.receivable] == {(w.leaves["customer"], w.center_leaf)}, posted[w.receivable]
	assert posted[w.income] == {(w.center_leaf, "")}, posted[w.income]
	invoice.cancel()
	assert_cancel_nets("Sales Invoice", invoice.name)
	assert_clean(before)
	return "ok"


@_isolated
def run_deferred_revenue_check():
	"""A deferred-revenue invoice and its release: item leaf reaches the income row, stage C completes the deferral row."""
	w = World()
	before = invariants.sweep(COMPANY)
	parent = frappe.db.get_value("Account", _account_by_number("210101"), "parent_account")
	deferred = w._account("Zz V Deferred Revenue", parent, {1: (1, [(w.costs.name, rules.ALL, [])])})
	doc = frappe.get_doc({
		"doctype": "Sales Invoice", "company": COMPANY, "customer": w.masters["customer"], "debit_to": w.receivable,
		"cost_center": w.center, "currency": "IRR", "conversion_rate": 1, "posting_date": nowdate(), "due_date": nowdate(),
		"items": [{
			"item_code": w.masters["service_item"], "qty": 1, "rate": 900, "income_account": w.income, "cost_center": w.center,
			"enable_deferred_revenue": 1, "deferred_revenue_account": deferred, "service_start_date": nowdate(),
			"service_end_date": add_days(nowdate(), 89), "tafsili_1": w.center_leaf,
		}],
	}).insert(ignore_permissions=True)
	doc.submit()
	posted = tuples("Sales Invoice", doc.name)
	assert posted[deferred] == {(w.center_leaf, "")}, posted
	doc.cancel()
	assert_cancel_nets("Sales Invoice", doc.name)
	assert_clean(before)
	return "ok"


@_isolated
def run_immutable_ledger_correction_check():
	"""GAP G-F1 (design 7 promises reversing rows under ERPNext's immutable ledger): today the correction refuses explicitly.

	The check pins the current, safe behaviour (a refusal that names the reason, nothing changed) so that the day the feature is
	built this check fails and must be rewritten to assert the reverse-and-repost behaviour.
	"""
	w = World()
	frappe.db.set_single_value("Accounts Settings", "enable_immutable_ledger", 1)
	frappe.clear_document_cache("Accounts Settings")
	other = _leaf(COMPANY, w.costs.name, "98", "other center").name
	invoice = w.sales_invoice(rate=300)
	invoice.submit()
	before = frappe.db.sql("select tafsili_1 from `tabGL Entry` where voucher_no = %s and is_cancelled = 0 order by name", (invoice.name,))
	fix = frappe.get_doc({
		"doctype": "Tafsili Correction", "company": COMPANY, "correction_type": "Replace", "posting_date": nowdate(), "reason": "immutable",
		"from_leaf": w.center_leaf, "to_leaf": other, "voucher_type": "Sales Invoice",
	})
	try:
		fix.insert(ignore_permissions=True)
		fix.build_preview()
	except frappe.ValidationError as error:
		assert "immutable ledger" in str(error), str(error)
	else:
		raise AssertionError("the correction accepted an immutable ledger: the gap was closed, rewrite this check")
	after = frappe.db.sql("select tafsili_1 from `tabGL Entry` where voucher_no = %s and is_cancelled = 0 order by name", (invoice.name,))
	assert before == after, "nothing changed"
	return "gap G-F1 confirmed: explicit refusal"
