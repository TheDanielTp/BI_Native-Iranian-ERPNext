"""The persistent verification companies (plan section 4). Idempotent; COMMITS (only into companies named «آزمایشی تفصیلی …»).

``ensure_world()`` builds, in order: the company with its fiscal years, accounts with layer scenarios, Tafsili types/groups/leaves,
masters and their connections, and a corpus of vouchers. It prints nothing but returns a dict of what exists, so a second run
changes nothing. It never touches the four older companies.
"""

import frappe
from frappe.utils import add_days, add_years, getdate, nowdate

from rahparvaz.tafsili import layers as rules

NAME = "شرکت آزمایشی تفصیلی کامل"
NAME2 = "شرکت آزمایشی تفصیلی دوم"
ABBR, ABBR2 = "آتک", "آتد"
FY, FY_NEXT = "سال مالی تفصیلی ۲۰۲۶", "سال مالی تفصیلی ۲۰۲۷"


def ensure_company(name=NAME, abbr=ABBR):
	if frappe.db.exists("Company", name):
		return name
	company = frappe.get_doc({
		"doctype": "Company", "company_name": name, "abbr": abbr, "default_currency": "IRR", "country": "Iran",
		"create_chart_of_accounts_based_on": "Standard Template", "chart_of_accounts": "Standard",
	})
	company.flags.ignore_permissions = True
	# The site's Mode of Payment rows (Cash, Bank Draft ...) point at companies/accounts that no longer exist, so ERPNext's
	# set_mode_of_payment_account cannot save them. Only this process skips that step; the rows are not touched, and the new
	# company's own mode-of-payment rows are inserted directly in ensure_modes_of_payment().
	from erpnext.setup.doctype.company.company import Company

	original = Company.set_mode_of_payment_account
	Company.set_mode_of_payment_account = lambda self: None
	try:
		company.insert()
	finally:
		Company.set_mode_of_payment_account = original
	frappe.db.commit()
	return name


def ensure_fiscal_years(companies):
	for label, start in ((FY, "2026-01-01"), (FY_NEXT, "2027-01-01")):
		if frappe.db.exists("Fiscal Year", label):
			doc = frappe.get_doc("Fiscal Year", label)
			have = {row.company for row in doc.companies}
			missing = [c for c in companies if c not in have]
			for company in missing:
				doc.append("companies", {"company": company})
			if missing:
				doc.save(ignore_permissions=True)
			continue
		frappe.get_doc({
			"doctype": "Fiscal Year", "year": label, "year_start_date": start, "year_end_date": add_days(add_years(getdate(start), 1), -1),
			"companies": [{"company": company} for company in companies],
		}).insert(ignore_permissions=True)
	frappe.db.commit()


def _account(company, abbr, name, parent_type, account_type=None):
	full = f"{name} - {abbr}"
	if frappe.db.exists("Account", full):
		return full
	parent = frappe.db.get_value("Account", {"company": company, "is_group": 1, "account_name": parent_type}, "name")
	return frappe.get_doc({
		"doctype": "Account", "company": company, "account_name": name, "parent_account": parent, "is_group": 0, "account_type": account_type,
	}).insert(ignore_permissions=True).name


def ensure_accounts(company=NAME, abbr=ABBR):
	"""The accounts the scenarios need, by role. Standard-chart parents are found by name."""
	acc = {}
	find = lambda t: frappe.db.get_value("Account", {"company": company, "account_type": t, "is_group": 0}, "name")  # noqa: E731
	acc["receivable"], acc["payable"], acc["cash"], acc["bank"] = find("Receivable"), find("Payable"), find("Cash"), find("Bank")
	acc["income"] = frappe.db.get_value("Account", {"company": company, "account_name": "Sales"}, "name")
	acc["expense"] = frappe.db.get_value("Account", {"company": company, "account_name": "Office Maintenance Expenses"}, "name")
	extra = (
		("notes_receivable", "اسناد دریافتنی", "Current Assets", None), ("in_collection", "اسناد در جریان وصول", "Current Assets", None),
		("returned", "اسناد برگشتی", "Current Assets", None), ("notes_payable", "اسناد پرداختنی", "Current Liabilities", None),
		("bank2", "بانک دوم", "Bank Accounts", "Bank"), ("expense2", "هزینهٔ پروژه‌ای", "Indirect Expenses", None),
		("expense_manual", "هزینهٔ دستی", "Indirect Expenses", None), ("income2", "درآمد خدمات", "Direct Income", None),
		("capital", "سرمایه", "Equity", None), ("pl_summary", "خلاصه سود و زیان", "Equity", None), ("retained", "سود و زیان انباشته", "Equity", None),
		("closing", "حساب اختتامیه", "Equity", None), ("tax", "مالیات بر ارزش افزوده", "Duties and Taxes", "Tax"),
	)
	for key, name, parent, kind in extra:
		try:
			acc[key] = _account(company, abbr, name, parent, kind)
		except Exception as error:  # noqa: BLE001 - a missing standard parent is reported, not hidden
			acc[key] = f"ERROR {error}"
	frappe.db.commit()
	return acc


def run():
	"""Build the first company and return what exists (extended step by step; see TAFSILI_TEST_RESULTS.md)."""
	company = ensure_company()
	ensure_fiscal_years([company])
	accounts = ensure_accounts(company)
	return {"company": company, "accounts": accounts}


def groups_available():
	return rules.ALL


# --- Structure: groups, layers, masters -------------------------------------------------------------------------------

def _ensure_group(company, code, title, masters=(), **extra):
	name = frappe.db.get_value("Tafsili Group", {"company": company, "group_code": code}, "name")
	if name:
		return name
	from rahparvaz.tafsili.test_layers import _group

	return _group(company, code, title, masters=[{"master_doctype": m} for m in masters], **extra).name


def _ensure_leaf(company, group, code, title):
	name = frappe.db.get_value("Tafsili Leaf", {"company": company, "tafsili_group": group, "leaf_title": title}, "name")
	if name:
		return name
	from rahparvaz.tafsili.test_layers import _leaf

	return _leaf(company, group, code, title).name


def build_structure(company=NAME, abbr=ABBR):
	"""Groups, leaves and the layer scenarios on the accounts."""
	from rahparvaz.tafsili.test_layers import _set_layers

	acc = ensure_accounts(company, abbr)
	g = {
		"persons": _ensure_group(company, "01", "اشخاص", ("Customer", "Supplier", "Employee", "Shareholder")),
		"legal": _ensure_group(company, "02", "اشخاص حقوقی", ("Customer", "Supplier")),
		"centers": _ensure_group(company, "03", "مراکز هزینه", ("Cost Center",)),
		"projects": _ensure_group(company, "04", "پروژه‌ها", ("Project",)),
		"banks": _ensure_group(company, "05", "بانک‌ها", ("Bank Account",)),
		"cheques": _ensure_group(company, "06", "چک‌ها", ("Cheque",)),
		"manual": _ensure_group(company, "07", "متفرقه"),
		"items": _ensure_group(company, "08", "کالاها", ("Item",)),
	}
	manual = [_ensure_leaf(company, g["manual"], str(n), f"متفرقه {n}") for n in (1, 2)]
	all_ = lambda *groups: [(group, rules.ALL, []) for group in groups]  # noqa: E731
	scenarios = {
		acc["receivable"]: {1: (1, all_(g["persons"], g["legal"])), 2: (0, all_(g["centers"]))},
		acc["payable"]: {1: (1, all_(g["persons"], g["legal"]))},
		acc["bank2"]: {1: (1, all_(g["banks"]))},
		acc["income"]: {1: (1, all_(g["centers"]))},
		acc["income2"]: {1: (0, all_(g["projects"]))},
		acc["expense"]: {1: (1, all_(g["centers"]))},
		acc["expense2"]: {1: (1, all_(g["projects"])), 2: (0, all_(g["centers"]))},
		acc["expense_manual"]: {1: (1, all_(g["manual"]))},
		acc["notes_receivable"]: {1: (1, all_(g["persons"], g["legal"])), 2: (1, all_(g["cheques"]))},
		acc["returned"]: {1: (1, all_(g["persons"], g["legal"])), 2: (1, all_(g["cheques"]))},
		acc["notes_payable"]: {1: (1, all_(g["persons"], g["legal"])), 2: (1, all_(g["cheques"]))},
		acc["in_collection"]: {1: (1, all_(g["banks"])), 2: (1, all_(g["cheques"]))},
	}
	for account, layers in scenarios.items():
		if not rules.get_layers(account):
			_set_layers(account, layers)
	frappe.db.commit()
	return {"groups": g, "manual_leaves": manual, "accounts": acc}


def _ensure_master(doctype, filters, values):
	name = frappe.db.get_value(doctype, filters, "name")
	if name:
		return name
	return frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True).name


def build_masters(company=NAME, abbr=ABBR):
	"""Customers, suppliers (one pair shares a national code), cost centers, projects, a bank account; connected through the product's API."""
	from rahparvaz.party_identity import checks
	from rahparvaz.tafsili import connection

	structure = build_structure(company, abbr)
	g, acc = structure["groups"], structure["accounts"]
	group_c = frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
	territory = frappe.db.get_value("Territory", {"is_group": 0}, "name")
	group_s = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
	code = checks.make_national_code("135792468")
	m = {}
	for key, title, extra in (
		("c1", "مشتری آزمایشی یک", {"ir_national_code": code}), ("c2", "مشتری آزمایشی دو", {}), ("c3", "شرکت مشتری حقوقی", {"ir_person_type": "Legal Entity", "ir_legal_id": checks.make_legal_id("1010123456")}),
		("c4", "مشتری بدون تفصیلی", {}),
	):
		m[key] = _ensure_master("Customer", {"customer_name": title}, {"customer_name": title, "customer_group": group_c, "territory": territory, **extra})
	for key, title, extra in (("s1", "تأمین‌کننده آزمایشی یک", {"ir_national_code": code}), ("s2", "تأمین‌کننده آزمایشی دو", {})):
		m[key] = _ensure_master("Supplier", {"supplier_name": title}, {"supplier_name": title, "supplier_group": group_s, **extra})
	main = frappe.db.get_value("Cost Center", {"company": company, "is_group": 1}, "name")
	for key, title in (("cc1", "مرکز هزینه یک"), ("cc2", "مرکز هزینه دو")):
		m[key] = _ensure_master("Cost Center", {"cost_center_name": title, "company": company}, {"cost_center_name": title, "company": company, "parent_cost_center": main})
	for key, title in (("p1", "پروژه یک"), ("p2", "پروژه دو")):
		m[key] = _ensure_master("Project", {"project_name": title, "company": company}, {"project_name": title, "company": company})
	bank = _ensure_master("Bank", {"bank_name": "بانک آزمایشی تفصیلی"}, {"bank_name": "بانک آزمایشی تفصیلی"})
	m["ba1"] = _ensure_master("Bank Account", {"account_name": "حساب آزمایشی تفصیلی", "company": company}, {
		"account_name": "حساب آزمایشی تفصیلی", "bank": bank, "account": acc["bank2"], "is_company_account": 1, "company": company,
	})
	# Connect through the product's own API (new account in the right group, per company block).
	plan = (("Customer", "c1", g["persons"]), ("Customer", "c2", g["persons"]), ("Customer", "c3", g["legal"]), ("Supplier", "s1", g["persons"]), ("Supplier", "s2", g["persons"]),
		("Cost Center", "cc1", g["centers"]), ("Cost Center", "cc2", g["centers"]), ("Project", "p1", g["projects"]), ("Project", "p2", g["projects"]), ("Bank Account", "ba1", g["banks"]))
	for doctype, key, group in plan:
		if frappe.db.exists("Tafsili Leaf Reference", {"reference_doctype": doctype, "reference_name": m[key]}):
			continue
		connection.apply_connection(doctype, m[key], [{"company": company, "action": "new", "group": group}])
	main_cc = frappe.db.get_value("Company", company, "cost_center")
	if main_cc and not frappe.db.exists("Tafsili Leaf Reference", {"reference_doctype": "Cost Center", "reference_name": main_cc}):
		connection.apply_connection("Cost Center", main_cc, [{"company": company, "action": "new", "group": g["centers"]}])
	m["main_cc"] = main_cc
	frappe.db.commit()
	return {"masters": m, "groups": g}


# --- Documents ---------------------------------------------------------------------------------------------------------

def _once(doctype, filters, make):
	name = frappe.db.get_value(doctype, filters, "name")
	return name or make()


def build_documents(company=NAME, abbr=ABBR):
	"""A corpus through the ordinary documents: invoices, payments, journal entries, cheques in several statuses."""
	built = build_masters(company, abbr)
	m, acc = built["masters"], ensure_accounts(company, abbr)
	today = nowdate()
	item = _once("Item", {"item_code": "VERIFY-SERVICE"}, lambda: frappe.get_doc({
		"doctype": "Item", "item_code": "VERIFY-SERVICE", "item_name": "خدمت آزمایشی تفصیلی", "item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
		"stock_uom": "Nos", "is_stock_item": 0,
	}).insert(ignore_permissions=True).name)
	remark = "verify-corpus"

	def sales(customer, cc, rate, key):
		name = frappe.db.get_value("Sales Invoice", {"remarks": f"{remark}-{key}", "company": company}, "name")
		if name:
			return name
		doc = frappe.get_doc({
			"doctype": "Sales Invoice", "company": company, "customer": m[customer], "debit_to": acc["receivable"], "cost_center": m[cc],
			"currency": "IRR", "conversion_rate": 1, "posting_date": today, "due_date": today, "remarks": f"{remark}-{key}",
			"items": [{"item_code": item, "qty": 1, "rate": rate, "income_account": acc["income"], "cost_center": m[cc]}],
		}).insert(ignore_permissions=True)
		doc.submit()
		return doc.name

	def purchase(supplier, cc, rate, key):
		name = frappe.db.get_value("Purchase Invoice", {"remarks": f"{remark}-{key}", "company": company}, "name")
		if name:
			return name
		doc = frappe.get_doc({
			"doctype": "Purchase Invoice", "company": company, "supplier": m[supplier], "credit_to": acc["payable"], "cost_center": m[cc],
			"currency": "IRR", "conversion_rate": 1, "posting_date": today, "due_date": today, "bill_no": f"VB-{key}", "bill_date": today,
			"remarks": f"{remark}-{key}",
			"items": [{"item_code": item, "qty": 1, "rate": rate, "expense_account": acc["expense"], "cost_center": m[cc]}],
		}).insert(ignore_permissions=True)
		doc.submit()
		return doc.name

	docs = {
		"si1": sales("c1", "cc1", 1000000, "si1"), "si2": sales("c3", "cc2", 2500000, "si2"), "si3": sales("c2", "cc1", 700000, "si3"),
		"pi1": purchase("s1", "cc2", 400000, "pi1"), "pi2": purchase("s2", "cc1", 150000, "pi2"),
	}
	# Cheque settings and cheques (received settling an invoice, issued settling a bill).
	settings = frappe.get_doc("Cheque Settings")
	have = {(row.company, row.role) for row in settings.accounts}
	for role, key in (("Notes Receivable", "notes_receivable"), ("Notes In Collection", "in_collection"), ("Returned Cheques", "returned"), ("Notes Payable", "notes_payable")):
		if (company, role) not in have:
			settings.append("accounts", {"company": company, "role": role, "account": acc[key]})
	settings.save(ignore_permissions=True)
	from rahparvaz.tafsili import connection

	def cheque(kind, party_type, party, amount, invoice, number):
		name = frappe.db.get_value("Cheque", {"company": company, "cheque_number": number}, "name")
		if name:
			return name
		doc = frappe.get_doc({
			"doctype": "Cheque", "company": company, "cheque_type": kind, "cheque_number": number, "amount": amount, "issue_date": today,
			"due_date": add_days(today, 30), "transaction_date": today, "party_type": party_type, "party": m[party], "own_bank_account": m["ba1"],
			"invoices": [{"reference_doctype": "Sales Invoice" if kind == "Received" else "Purchase Invoice", "reference_name": invoice, "allocated_amount": amount}],
		}).insert(ignore_permissions=True)
		connection.apply_connection("Cheque", doc.name, [{"company": company, "action": "new", "group": built["groups"]["cheques"]}])
		doc.reload()
		doc.submit()
		return doc.name

	docs["chq1"] = cheque("Received", "Customer", "c1", 1000000, docs["si1"], "V-1001")
	docs["chq2"] = cheque("Issued", "Supplier", "s1", 400000, docs["pi1"], "V-2001")
	frappe.db.commit()
	return docs


def inspect():
	"""Read-only: the invariants of the new company, its register numbers, and the tuples of each voucher."""
	from rahparvaz.tests.tafsili_verification import invariants

	out = {"sweep": {k: v for k, v in invariants.sweep(NAME).items() if k != "company"}}
	out["register"] = frappe.db.sql("select voucher_type, voucher_no, register_number, status from `tabVoucher Register Entry` where company = %s order by register_number", (NAME,))
	rows = frappe.db.sql(
		"""select voucher_no, account, debit, credit, tafsili_1, tafsili_2 from `tabGL Entry` where company = %s and is_cancelled = 0 order by creation limit 40""", (NAME,)
	)
	out["gl"] = rows
	return out
