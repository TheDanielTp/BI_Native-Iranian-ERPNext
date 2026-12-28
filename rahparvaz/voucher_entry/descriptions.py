"""Standard descriptions of an account: ready texts for the description of its voucher rows.

They are kept on the account, in a table. A Moein also offers the ones of its Kol and of the groups above it, so a text shared
by many accounts is written once. They are suggestions: the person may change the text, or type another.
"""

import frappe

CHILD = "Account Standard Description"
FIELD = "rahparvaz_standard_descriptions"


def standard_descriptions(account):
	"""The texts for a row of this account: its own first, then the nearest group's, without repeats."""
	place = frappe.db.get_value("Account", account, ["company", "lft", "rgt"], as_dict=True)
	if not place:
		return []
	rows = frappe.db.sql(
		"""select line.description from `tabAccount Standard Description` line
		inner join `tabAccount` account on account.name = line.parent
		where line.parenttype = 'Account' and account.company = %s and account.lft <= %s and account.rgt >= %s
		order by account.lft desc, line.idx""",
		(place.company, place.lft, place.rgt),
	)
	return list(dict.fromkeys(text.strip() for (text,) in rows if text and text.strip()))


def copy_to(mapping):
	"""Give the accounts of a company made from another one the same texts: ``mapping`` is {source account: new account}."""
	rows = frappe.get_all(
		CHILD,
		filters={"parenttype": "Account", "parent": ("in", list(mapping) or [""])},
		fields=["parent", "description", "idx"],
		order_by="parent, idx",
		limit_page_length=0,
	)
	for row in rows:
		frappe.get_doc(
			{
				"doctype": CHILD,
				"parenttype": "Account",
				"parentfield": FIELD,
				"parent": mapping[row.parent],
				"idx": row.idx,
				"description": row.description,
			}
		).db_insert()
