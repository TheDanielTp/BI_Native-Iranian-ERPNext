"""The party identity check: what is missing, invalid or duplicated in the identity numbers of customers, suppliers, employees and
shareholders (advisory; the rules are in checks.py)."""

import frappe
from frappe import _

from rahparvaz.party_identity.setup import PARTIES
from rahparvaz.party_identity.validation import RULES

ERROR, WARNING, INFO = "Error", "Warning", "Info"
TITLES = {
	"Customer": "customer_name",
	"Supplier": "supplier_name",
	"Employee": "employee_name",
	"Shareholder": "title",
}
CODES = ("ir_national_code", "ir_legal_id")


def run(party_type=None):
	rows = []
	for doctype in [party_type] if party_type else PARTIES:
		if not frappe.has_permission(doctype, "read"):
			continue
		meta = frappe.get_meta(doctype)
		if not meta.has_field("ir_national_code"):
			continue
		fields = [field for field, _rule, _msg in RULES if meta.has_field(field)]
		title = TITLES[doctype]
		parties = frappe.get_list(
			doctype, fields=["name", title, "ir_person_type", *fields], limit_page_length=0
		)
		for party in parties:
			name = party.get(title) or party.name
			filled = [field for field in fields if party.get(field)]
			for field, rule, message in RULES:
				if party.get(field) and field in fields and not rule(party.get(field)):
					rows.append(_row(ERROR, doctype, party.name, name, _(message), party.get(field)))
			if (
				not any(party.get(code) for code in CODES if code in fields)
				and party.get("ir_person_type") != "Foreign National"
			):
				rows.append(
					_row(INFO, doctype, party.name, name, _("No national code or legal entity ID."), None)
				)
			if party.get("ir_person_type") == "Legal Entity" and not party.get("ir_legal_id") and filled:
				rows.append(
					_row(
						WARNING,
						doctype,
						party.name,
						name,
						_("A legal entity without a legal entity ID."),
						None,
					)
				)
		for code in CODES:
			if code not in fields:
				continue
			for value, count in frappe.db.sql(
				f"select `{code}`, count(*) from `tab{doctype}` where ifnull(`{code}`, '') != '' group by `{code}` having count(*) > 1"  # nosec B608
			):
				# The count is of every record; only those the user may read are named.
				names = frappe.get_list(doctype, filters={code: value}, pluck="name", limit_page_length=10)
				for name in names:
					rows.append(
						_row(
							WARNING,
							doctype,
							name,
							name,
							_("The same {0} {1} is on {2} {3} records: {4}.").format(
								_(frappe.get_meta(doctype).get_label(code)),
								value,
								count,
								_(doctype),
								", ".join(names),
							),
							value,
						)
					)
	rows += [row for row in _same_person() if not party_type or row["party_type"] == party_type]
	order = {ERROR: 0, WARNING: 1, INFO: 2}
	rows.sort(key=lambda row: (order[row["severity"]], row["party_type"], row["party"]))
	return rows


def _same_person():
	"""A national code that is on a customer and a supplier (or employee, shareholder): probably one person with several roles."""
	rows = []
	seen = {}
	for doctype in PARTIES:
		if not frappe.has_permission(doctype, "read") or not frappe.get_meta(doctype).has_field(
			"ir_national_code"
		):
			continue
		for name, code in frappe.get_list(
			doctype,
			filters={"ir_national_code": ("is", "set")},
			fields=["name", "ir_national_code"],
			limit_page_length=0,
			as_list=True,
		):
			seen.setdefault(code, []).append((doctype, name))
	for code, holders in seen.items():
		kinds = {doctype for doctype, _name in holders}
		if len(kinds) > 1:
			text = ", ".join(f"{_(doctype)} {name}" for doctype, name in holders)
			for doctype, name in holders:
				rows.append(
					_row(
						INFO,
						doctype,
						name,
						name,
						_(
							"The same National Code {0} is on: {1}. Probably one person with several roles."
						).format(code, text),
						code,
					)
				)
	return rows


def _row(severity, party_type, party, name, detail, value):
	return {
		"severity": severity,
		"severity_label": _(severity),
		"party_type": party_type,
		"party": party,
		"party_name": name,
		"detail": detail,
		"value": value,
	}


def report(filters):
	rows = run(filters.get("party_type"))
	columns = [
		{"fieldname": "severity_label", "label": _("Severity"), "fieldtype": "Data", "width": 90},
		{"fieldname": "party_type", "label": _("Party Type"), "fieldtype": "Data", "width": 110},
		{
			"fieldname": "party",
			"label": _("Party"),
			"fieldtype": "Dynamic Link",
			"options": "party_type",
			"width": 180,
		},
		{"fieldname": "party_name", "label": _("Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "value", "label": _("Value"), "fieldtype": "Data", "width": 130},
		{"fieldname": "detail", "label": _("Finding"), "fieldtype": "Data", "width": 520},
	]
	return columns, rows
