"""Persistent Iranian-style Tafsili sample data of the v2 schema, in the test company.

``build`` is idempotent (it creates what is missing); ``verify`` asserts what an accountant would expect to
see. Run with ``bench --site <site> execute rahparvaz.tafsili.sample_v2.verify``.

The shape follows common Iranian practice: a group is a numbered family of Tafsili accounts (اشخاص,
مراکز هزینه, بانک‌ها ...), accounts are numbered one after the other inside their group, and a
Tafsili account is quoted as group code / account code.
"""

import frappe

from rahparvaz.memorandum.test_memorandum import _isolated
from rahparvaz.tafsili.leaves import display_code

COMPANY = "شرکت آزمایشی صندوق"
# (group code, title, type key, mode, first number, width, accounts to make)
GROUPS = (
	(
		"9501",
		"اشخاص (نمونهٔ نسخهٔ ۲)",
		"person",
		"Auto number",
		1001,
		0,
		("علی رضایی", "محمد کریمی", "شرکت پارس‌گستر", "فاطمه احمدی"),
	),
	("9502", "مراکز هزینه (نمونهٔ نسخهٔ ۲)", "cost_center", "Auto number", 1, 4, ("اداری", "تولید", "فروش")),
	("9503", "بانک‌ها (نمونهٔ نسخهٔ ۲)", "bank_account", "Auto number", 1, 3, ("ملی - جاری", "ملت - جاری")),
	("9504", "عمومی دستی (نمونهٔ نسخهٔ ۲)", "general", "Manual", 1, 0, ()),
)
MANUAL_CODES = (("0100", "تنخواه‌گردان"), ("0200", "وام کارکنان"), ("30", "سایر"))


def build():
	from rahparvaz.tafsili.type_templates import ensure_shipped_types

	ensure_shipped_types()
	made = {}
	for code, title, key, mode, start, width, titles in GROUPS:
		type_name = frappe.db.get_value("Tafsili Type", {"type_key": key}, "name")
		name = frappe.db.get_value("Tafsili Group", {"company": COMPANY, "group_code": code}, "name")
		if not name:
			name = (
				frappe.get_doc(
					{
						"doctype": "Tafsili Group",
						"company": COMPANY,
						"group_code": code,
						"group_title": title,
						"tafsili_type": type_name,
						"code_mode": mode,
						"code_start": start,
						"code_width": width,
					}
				)
				.insert(ignore_permissions=True)
				.name
			)
		for leaf_title in titles:
			if not frappe.db.exists("Tafsili Leaf", {"tafsili_group": name, "leaf_title": leaf_title}):
				frappe.get_doc(
					{
						"doctype": "Tafsili Leaf",
						"company": COMPANY,
						"tafsili_group": name,
						"leaf_title": leaf_title,
					}
				).insert(ignore_permissions=True)
		if mode == "Manual":
			for leaf_code, leaf_title in MANUAL_CODES:
				if not frappe.db.exists("Tafsili Leaf", {"tafsili_group": name, "leaf_code": leaf_code}):
					frappe.get_doc(
						{
							"doctype": "Tafsili Leaf",
							"company": COMPANY,
							"tafsili_group": name,
							"leaf_code": leaf_code,
							"leaf_title": leaf_title,
						}
					).insert(ignore_permissions=True)
		made[code] = name
	_connect_masters(made)
	made["receivable_account"] = _layered_receivable(made)
	frappe.db.commit()
	return made


def _sample_masters():
	company = frappe.get_doc("Company", COMPANY)
	return {
		"customer": frappe.db.get_value("Customer", {"customer_name": "مشتری آزمایشی صندوق"}, "name"),
		"supplier": frappe.db.get_value("Supplier", {"supplier_name": "تأمین‌کننده آزمایشی صندوق"}, "name"),
		"cost_center": company.cost_center,
	}


def _connect_masters(made):
	"""Persons and cost centers of the sample company connected to their Tafsili accounts (both directions are data)."""
	masters = _sample_masters()
	persons, costs = made["9501"], made["9502"]
	for doctype, key, title in (
		("Customer", "customer", "مشتری آزمایشی صندوق"),
		("Supplier", "supplier", "تأمین‌کننده آزمایشی صندوق"),
	):
		if not masters[key] or frappe.db.exists(
			"Tafsili Leaf Reference",
			{"tafsili_group": persons, "reference_doctype": doctype, "reference_name": masters[key]},
		):
			continue
		leaf = frappe.db.get_value("Tafsili Leaf", {"tafsili_group": persons, "leaf_title": title}, "name")
		doc = (
			frappe.get_doc("Tafsili Leaf", leaf)
			if leaf
			else frappe.get_doc(
				{
					"doctype": "Tafsili Leaf",
					"company": COMPANY,
					"tafsili_group": persons,
					"leaf_title": title,
				}
			)
		)
		doc.append("references", {"reference_doctype": doctype, "reference_name": masters[key]})
		doc.save(ignore_permissions=True)
	if masters["cost_center"] and not frappe.db.exists(
		"Tafsili Leaf Reference",
		{
			"tafsili_group": costs,
			"reference_doctype": "Cost Center",
			"reference_name": masters["cost_center"],
		},
	):
		doc = frappe.get_doc(
			"Tafsili Leaf",
			frappe.db.get_value("Tafsili Leaf", {"tafsili_group": costs, "leaf_title": "اداری"}, "name"),
		)
		doc.append(
			"references", {"reference_doctype": "Cost Center", "reference_name": masters["cost_center"]}
		)
		doc.save(ignore_permissions=True)


RECEIVABLE_NUMBER = "110291"


def _layered_receivable(made):
	"""A receivable account whose person layer is mandatory (derived from the customer) and cost-center layer optional."""
	name = frappe.db.get_value("Account", {"company": COMPANY, "account_number": RECEIVABLE_NUMBER}, "name")
	if not name:
		sample = frappe.db.get_value(
			"Account", {"company": COMPANY, "account_number": "110203"}, ["parent_account"], as_dict=True
		)
		name = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"company": COMPANY,
					"account_name": "حساب‌های دریافتنی (نمونهٔ نسخهٔ ۲)",
					"account_number": RECEIVABLE_NUMBER,
					"parent_account": sample.parent_account,
					"account_type": "Receivable",
					"is_group": 0,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	doc = frappe.get_doc("Account", name)
	if not doc.get("tafsili_layers"):
		doc.append("tafsili_layers", {"layer_number": 1, "mandatory": 1})
		doc.append(
			"tafsili_targets", {"layer_number": 1, "tafsili_group": made["9501"], "leaf_scope": "All Leaves"}
		)
		doc.append("tafsili_layers", {"layer_number": 2, "mandatory": 0})
		doc.append(
			"tafsili_targets", {"layer_number": 2, "tafsili_group": made["9502"], "leaf_scope": "All Leaves"}
		)
		doc.save(ignore_permissions=True)
	return name


def _codes(group_code):
	return [
		display_code(group_code, row[0])
		for row in frappe.db.sql(
			"""select leaf.leaf_code from `tabTafsili Leaf` leaf join `tabTafsili Group` grp on grp.name = leaf.tafsili_group
			where grp.company = %s and grp.group_code = %s order by leaf.code_number""",
			(COMPANY, group_code),
		)
	]


def verify():
	made = build()
	facts = {}
	# Auto-numbered groups: 1001.. for persons, zero-padded 0001.. for cost centers, 001.. for banks.
	facts["persons"] = _codes("9501")
	assert facts["persons"][:4] == ["9501/1001", "9501/1002", "9501/1003", "9501/1004"], facts["persons"]
	facts["cost_centers"] = _codes("9502")
	assert facts["cost_centers"][:3] == ["9502/0001", "9502/0002", "9502/0003"], facts["cost_centers"]
	facts["banks"] = _codes("9503")
	assert facts["banks"][:2] == ["9503/001", "9503/002"], facts["banks"]
	# Manual group: the typed codes are kept, leading zeros included, ordered by number.
	facts["manual"] = _codes("9504")
	assert facts["manual"] == ["9504/30", "9504/0100", "9504/0200"], facts["manual"]
	# Types are templates: each group got the masters of its type.
	masters = {
		code: sorted(
			frappe.get_all(
				"Tafsili Group Master",
				filters={
					"parent": frappe.db.get_value(
						"Tafsili Group", {"company": COMPANY, "group_code": code}, "name"
					)
				},
				pluck="master_doctype",
			)
		)
		for code in ("9501", "9502", "9503", "9504")
	}
	assert masters["9501"] == ["Customer", "Employee", "Shareholder", "Supplier"], masters
	assert (
		masters["9502"] == ["Cost Center"] and masters["9503"] == ["Bank Account"] and masters["9504"] == []
	)
	facts["masters"] = masters
	facts["vouchers"] = _verify_vouchers(made)
	facts["continues_after_legacy"] = _continues_after_legacy_group()
	facts["leading_zeros_of_legacy_data"] = frappe.db.sql(
		"select count(*) from `tabTafsili Leaf` where leaf_code like '0%%'"
	)[0][0]
	return facts


@_isolated
def _continues_after_legacy_group():
	"""A group imported from the legacy system continues from its highest code instead of restarting."""
	row = frappe.db.sql(
		"""select tafsili_group, max(code_number) from `tabTafsili Leaf` group by tafsili_group
		order by max(code_number) desc limit 1"""
	)[0]
	group, highest = row
	doc = frappe.db.get_value("Tafsili Group", group, ["company", "code_start", "code_width"], as_dict=True)
	leaf = frappe.get_doc(
		{
			"doctype": "Tafsili Leaf",
			"company": doc.company,
			"tafsili_group": group,
			"leaf_title": "نمونهٔ ادامهٔ شماره",
		}
	).insert(ignore_permissions=True)
	assert leaf.code_number == highest + 1, (leaf.code_number, highest)
	return {"group": group, "highest": int(highest), "next": int(leaf.code_number)}


def _net_by_leaf(voucher_type, voucher_no, account):
	"""{leaf: debit - credit} of every ledger row of the voucher on the account, cancellations included."""
	return {
		row[0]: round(float(row[1]), 2)
		for row in frappe.db.sql(
			"""select tafsili_1, sum(debit - credit) from `tabGL Entry`
			where voucher_type = %s and voucher_no = %s and account = %s group by tafsili_1""",
			(voucher_type, voucher_no, account),
		)
	}


@_isolated
def _verify_vouchers(made):
	"""A manual voucher and a receipt on the layered receivable: derived Tafsili, and cancellation nets to zero."""
	from frappe.utils import nowdate

	account = made["receivable_account"]
	masters = _sample_masters()
	person = frappe.db.get_value(
		"Tafsili Leaf", {"tafsili_group": made["9501"], "leaf_title": "مشتری آزمایشی صندوق"}, "name"
	)
	cost = frappe.db.get_value("Tafsili Leaf", {"tafsili_group": made["9502"], "leaf_title": "اداری"}, "name")
	cash = frappe.db.get_value("Account", {"company": COMPANY, "account_number": "110202"}, "name")
	facts = {}

	# A manual voucher: the person comes from the party, the cost center from the row's cost center.
	voucher = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": COMPANY,
			"posting_date": nowdate(),
			"voucher_type": "Journal Entry",
			"accounts": [
				{
					"account": account,
					"party_type": "Customer",
					"party": masters["customer"],
					"cost_center": masters["cost_center"],
					"debit_in_account_currency": 1500,
				},
				{"account": cash, "credit_in_account_currency": 1500},
			],
		}
	).insert(ignore_permissions=True)
	row = voucher.accounts[0]
	assert (row.tafsili_1, row.tafsili_2) == (person, cost) and row.tafsili_auto == 3, (
		row.tafsili_1,
		row.tafsili_2,
		row.tafsili_auto,
	)
	voucher.submit()
	assert _net_by_leaf("Journal Entry", voucher.name, account) == {person: 1500.0}
	voucher.cancel()
	assert _net_by_leaf("Journal Entry", voucher.name, account) == {person: 0.0}, (
		"the reversal cancels the original per Tafsili account"
	)
	facts["journal_entry"] = "derived and cancelled to zero"

	# A receipt: a voucher with no Tafsili columns at all; the person comes from the party at the ledger.
	receipt = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": "Receive",
			"company": COMPANY,
			"posting_date": nowdate(),
			"party_type": "Customer",
			"party": masters["customer"],
			"paid_from": account,
			"paid_to": cash,
			"paid_amount": 800,
			"received_amount": 800,
			"source_exchange_rate": 1,
			"target_exchange_rate": 1,
			"reference_no": "N-1",
			"reference_date": nowdate(),
		}
	).insert(ignore_permissions=True)
	receipt.submit()
	assert _net_by_leaf("Payment Entry", receipt.name, account) == {person: -800.0}
	receipt.cancel()
	assert _net_by_leaf("Payment Entry", receipt.name, account) == {person: 0.0}, (
		"a rebuilt reversal keeps the Tafsili of the original"
	)
	facts["payment_entry"] = "derived and cancelled to zero"
	return facts
