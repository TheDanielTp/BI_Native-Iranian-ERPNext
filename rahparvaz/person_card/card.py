"""The person card: identity, roles, balances per account, open invoices and open cheques of one person.

A person is a Tafsili account (a leaf of a person group) and/or a party. From either side the card finds the other: the party
masters connected to the leaf, the leaves connected to the party, and the other parties that carry the same national code or legal
entity ID (a customer who is also a supplier).
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from rahparvaz.cheque import ALL_OPEN_STATUSES, expected_date, is_open
from rahparvaz.party_identity import PARTIES
from rahparvaz.tafsili import settings
from rahparvaz.tafsili.leaves import leaf_labels
from rahparvaz.utils.permissions import and_match_condition

ID_FIELDS = ("ir_national_code", "ir_legal_id")


def roles_of(company, leaf=None, party_type=None, party=None):
	"""({(party_type, party)}, {leaf names}) of the person, from a leaf or a party, widened by shared identity numbers."""
	parties, leaves = set(), set()
	if leaf:
		leaves.add(leaf)
		for row in frappe.get_all(
			"Tafsili Leaf Reference",
			filters={"parent": leaf, "parenttype": "Tafsili Leaf"},
			fields=["reference_doctype", "reference_name"],
		):
			if row.reference_doctype in PARTIES:
				parties.add((row.reference_doctype, row.reference_name))
	if party_type and party:
		parties.add((party_type, party))
	# The same national code or legal entity ID on other parties: one person, several roles.
	for doctype, name in list(parties):
		meta = frappe.get_meta(doctype)
		for field in ID_FIELDS:
			if not meta.has_field(field):
				continue
			value = frappe.db.get_value(doctype, name, field)
			if not value:
				continue
			for other in PARTIES:
				if frappe.get_meta(other).has_field(field) and frappe.has_permission(other, "read"):
					parties |= {
						(other, found)
						for found in frappe.get_list(other, filters={field: value}, pluck="name")
					}
	for doctype, name in parties:
		leaves |= set(
			frappe.get_all(
				"Tafsili Leaf Reference",
				filters={"reference_doctype": doctype, "reference_name": name, "parenttype": "Tafsili Leaf"},
				pluck="parent",
			)
		)
	leaves = {name for name in leaves if frappe.db.get_value("Tafsili Leaf", name, "company") == company}
	return parties, leaves


def identity_rows(parties):
	rows = []
	for doctype, name in sorted(parties):
		meta = frappe.get_meta(doctype)
		title = frappe.db.get_value(doctype, name, meta.title_field or "name")
		rows.append({"section": _("Roles"), "reference_doctype": doctype, "reference": name, "note": title})
		for field in (
			"ir_national_code",
			"ir_legal_id",
			"ir_economic_code",
			"ir_registration_number",
			"ir_postal_code",
		):
			if meta.has_field(field) and frappe.db.get_value(doctype, name, field):
				rows.append(
					{
						"section": _("Identity"),
						"note": f"{_(meta.get_label(field))}: {frappe.db.get_value(doctype, name, field)}",
						"reference_doctype": doctype,
						"reference": name,
					}
				)
	return rows


def balance_rows(company, leaves, as_on):
	if not leaves:
		return []
	columns = settings.layer_fieldnames()
	on_leaf = " or ".join(f"gl.`{column}` in %(leaves)s" for column in columns)
	data = frappe.db.sql(
		f"""select gl.account, sum(gl.debit) as debit, sum(gl.credit) as credit from `tabGL Entry` gl
		where gl.company = %(company)s and gl.is_cancelled = 0 and gl.posting_date <= %(as_on)s and ({on_leaf}){and_match_condition("GL Entry", "gl")} group by gl.account order by gl.account""",  # nosec B608
		{"company": company, "as_on": getdate(as_on), "leaves": tuple(leaves)},
		as_dict=True,
	)
	rows = [
		{
			"section": _("Balances by Account"),
			"reference_doctype": "Account",
			"reference": row.account,
			"debit": flt(row.debit),
			"credit": flt(row.credit),
			"balance": flt(row.debit) - flt(row.credit),
		}
		for row in data
	]
	if rows:
		rows.append(
			{
				"section": _("Balances by Account"),
				"note": _("Total"),
				"debit": sum(row["debit"] for row in rows),
				"credit": sum(row["credit"] for row in rows),
				"balance": sum(row["balance"] for row in rows),
				"bold": 1,
			}
		)
	return rows


def invoice_rows(company, parties, as_on):
	rows = []
	today = getdate(as_on)
	for doctype, party in sorted(parties):
		kind = {"Customer": ("Sales Invoice", "customer"), "Supplier": ("Purchase Invoice", "supplier")}.get(
			doctype
		)
		if not kind or not frappe.has_permission(kind[0], "read"):
			continue
		for invoice in frappe.get_list(
			kind[0],
			filters={
				kind[1]: party,
				"company": company,
				"docstatus": 1,
				"outstanding_amount": [">", 0],
				"posting_date": ["<=", today],
			},
			fields=["name", "posting_date", "due_date", "outstanding_amount"],
			order_by="due_date",
		):
			overdue = (today - getdate(invoice.due_date)).days if invoice.due_date else 0
			rows.append(
				{
					"section": _("Open Invoices"),
					"reference_doctype": kind[0],
					"reference": invoice.name,
					"date": invoice.due_date,
					"debit": flt(invoice.outstanding_amount) if doctype == "Customer" else 0,
					"credit": flt(invoice.outstanding_amount) if doctype == "Supplier" else 0,
					"balance": flt(invoice.outstanding_amount) * (1 if doctype == "Customer" else -1),
					"note": _("{0} days overdue").format(overdue) if overdue > 0 else "",
				}
			)
	return rows


def cheque_rows(company, parties, as_on):
	if not parties or not frappe.db.exists("DocType", "Cheque"):
		return []
	rows = []
	for doctype, party in sorted(parties):
		for cheque in frappe.get_list(
			"Cheque",
			filters={
				"company": company,
				"party_type": doctype,
				"party": party,
				"docstatus": 1,
				"status": ["in", ALL_OPEN_STATUSES],
				"transaction_date": ["<=", getdate(as_on)],
			},
			fields=["name", "cheque_type", "cheque_number", "due_date", "agreement_date", "amount", "status"],
			order_by="due_date",
		):
			if not is_open(cheque.cheque_type, cheque.status):
				continue  # an issued cheque that came back is closed; a received one is not
			received = cheque.cheque_type == "Received"
			rows.append(
				{
					"section": _("Open Cheques"),
					"reference_doctype": "Cheque",
					"reference": cheque.name,
					"date": expected_date(cheque),
					"debit": flt(cheque.amount) if received else 0,
					"credit": 0 if received else flt(cheque.amount),
					"balance": flt(cheque.amount) * (1 if received else -1),
					"note": f"{_(cheque.cheque_type)} {cheque.cheque_number} - {_(cheque.status)}",
				}
			)
	return rows


def person_chosen(filters):
	"""Whether the filters name a person: a Tafsili account, or a party type with its party."""
	return bool(filters.get("leaf") or (filters.get("party_type") and filters.get("party")))


def choose_person_message():
	return _("Choose the person: a Tafsili account or a party.")


def card(filters):
	company = filters.get("company")
	if not company:
		frappe.throw(_("Company is required."))
	frappe.get_doc("Company", company).check_permission("read")
	if not person_chosen(filters):
		frappe.throw(choose_person_message())
	as_on = filters.get("as_on") or nowdate()
	parties, leaves = roles_of(company, filters.get("leaf"), filters.get("party_type"), filters.get("party"))
	rows = identity_rows(parties)
	rows += balance_rows(company, leaves, as_on)
	rows += invoice_rows(company, parties, as_on)
	rows += cheque_rows(company, parties, as_on)
	labels = leaf_labels(leaves)
	if labels:
		rows.insert(
			0,
			{
				"section": _("Tafsili Accounts"),
				"note": "، ".join(f"{label.code} - {label.title}" for label in labels.values()),
			},
		)
	return rows


def report(filters):
	"""Columns and rows of the Person Card report. Without a person it returns no rows and the hint as the report's message:
	raising would also write an Error Log entry, since Frappe logs every exception a report raises."""
	columns = report_columns()
	if not person_chosen(filters):
		return columns, [], choose_person_message()
	previous = None
	out = []
	for row in card(filters):
		if row["section"] != previous:
			out.append({"section": row["section"], "is_header": 1})
			previous = row["section"]
		out.append(row)
	return columns, out


def report_columns():
	return [
		{"fieldname": "section", "label": _("Section"), "fieldtype": "Data", "width": 170},
		{
			"fieldname": "reference",
			"label": _("Reference"),
			"fieldtype": "Dynamic Link",
			"options": "reference_doctype",
			"width": 190,
		},
		{"fieldname": "date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "debit", "label": _("Debit"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "credit", "label": _("Credit"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "balance", "label": _("Balance"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "note", "label": _("Note"), "fieldtype": "Data", "width": 420},
		{"fieldname": "reference_doctype", "label": _("Reference Type"), "fieldtype": "Data", "hidden": 1},
	]
