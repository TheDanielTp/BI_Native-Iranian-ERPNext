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
	("9501", "اشخاص (نمونهٔ نسخهٔ ۲)", "person", "Auto number", 1001, 0,
		("علی رضایی", "محمد کریمی", "شرکت پارس‌گستر", "فاطمه احمدی")),
	("9502", "مراکز هزینه (نمونهٔ نسخهٔ ۲)", "cost_center", "Auto number", 1, 4, ("اداری", "تولید", "فروش")),
	("9503", "بانک‌ها (نمونهٔ نسخهٔ ۲)", "bank_account", "Auto number", 1, 3, ("ملی - جاری", "ملت - جاری")),
	("9504", "عمومی دستی (نمونهٔ نسخهٔ ۲)", "general", "Manual", 1, 0, ()),
)
MANUAL_CODES = (("0100", "تنخواه‌گردان"), ("0200", "وام کارکنان"), ("30", "سایر"))


def build():
	from rahparvaz.tafsili.types import ensure_shipped_types

	ensure_shipped_types()
	made = {}
	for code, title, key, mode, start, width, titles in GROUPS:
		type_name = frappe.db.get_value("Tafsili Type", {"type_key": key}, "name")
		name = frappe.db.get_value("Tafsili Group", {"company": COMPANY, "group_code": code}, "name")
		if not name:
			name = frappe.get_doc({
				"doctype": "Tafsili Group", "company": COMPANY, "group_code": code, "group_title": title,
				"tafsili_type": type_name, "code_mode": mode, "code_start": start, "code_width": width,
			}).insert(ignore_permissions=True).name
		for leaf_title in titles:
			if not frappe.db.exists("Tafsili Leaf", {"tafsili_group": name, "leaf_title": leaf_title}):
				frappe.get_doc({
					"doctype": "Tafsili Leaf", "company": COMPANY, "tafsili_group": name, "leaf_title": leaf_title,
				}).insert(ignore_permissions=True)
		if mode == "Manual":
			for leaf_code, leaf_title in MANUAL_CODES:
				if not frappe.db.exists("Tafsili Leaf", {"tafsili_group": name, "leaf_code": leaf_code}):
					frappe.get_doc({
						"doctype": "Tafsili Leaf", "company": COMPANY, "tafsili_group": name,
						"leaf_code": leaf_code, "leaf_title": leaf_title,
					}).insert(ignore_permissions=True)
		made[code] = name
	frappe.db.commit()
	return made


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
	build()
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
		code: sorted(frappe.get_all(
			"Tafsili Group Master", filters={"parent": frappe.db.get_value("Tafsili Group", {"company": COMPANY, "group_code": code}, "name")},
			pluck="master_doctype"))
		for code in ("9501", "9502", "9503", "9504")
	}
	assert masters["9501"] == ["Customer", "Employee", "Shareholder", "Supplier"], masters
	assert masters["9502"] == ["Cost Center"] and masters["9503"] == ["Bank Account"] and masters["9504"] == []
	facts["masters"] = masters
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
	leaf = frappe.get_doc({
		"doctype": "Tafsili Leaf", "company": doc.company, "tafsili_group": group, "leaf_title": "نمونهٔ ادامهٔ شماره",
	}).insert(ignore_permissions=True)
	assert leaf.code_number == highest + 1, (leaf.code_number, highest)
	return {"group": group, "highest": int(highest), "next": int(leaf.code_number)}
