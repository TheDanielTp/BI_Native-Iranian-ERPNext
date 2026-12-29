"""Accounts take their classification from the nearest parent account that has one.

The chart has three layers of classification:

* a top account (گروه) says whether it is income or expense: ERPNext's root type, which
  every account below it already carries;
* a Kol account says what type of income or expense it is: its function category and, for
  an expense, its nature;
* a Moein account (or a deeper group) takes those from its Kol and follows it when the Kol
  changes, unless they were set on the account itself (``OWN_FIELD``). An account's own
  classification stays until it is unticked, when the account takes its parent's again.

The values are stored on every account, so the statements read a ledger account's own
fields whatever the depth of the chart.
"""

import frappe
from frappe.utils import cint

from rahparvaz.financial_reporting.classification import NATURE_FIELD

OWN_FIELD = "rahparvaz_own_classification"
CLASSIFICATION_FIELDS = ("account_category", NATURE_FIELD)


def _values(source):
	return {fieldname: source.get(fieldname) or None for fieldname in CLASSIFICATION_FIELDS}


def parent_classification(parent):
	"""The classification an account under ``parent`` takes from it."""
	if not parent:
		return dict.fromkeys(CLASSIFICATION_FIELDS)
	return _values(frappe.db.get_value("Account", parent, CLASSIFICATION_FIELDS, as_dict=True) or {})


def apply_inheritance(doc):
	"""Before an account is saved: take its parent's classification, or keep its own.

	A classification entered on the account (when it is created, or changed later) becomes
	its own; unticking ``OWN_FIELD`` gives it its parent's again.
	"""
	if doc.get("is_memorandum") or not frappe.get_meta("Account").has_field(OWN_FIELD):
		return
	inherited = parent_classification(doc.parent_account)
	current = _values(doc)
	previous = None if doc.is_new() else doc.get_doc_before_save()
	if previous is not None and cint(previous.get(OWN_FIELD)) and not cint(doc.get(OWN_FIELD)):
		doc.update(inherited)
		return
	if cint(doc.get(OWN_FIELD)):
		return
	entered = current != (_values(previous) if previous is not None else dict.fromkeys(CLASSIFICATION_FIELDS))
	if entered and any(current.values()) and current != inherited:
		# Setting one of the two keeps the other from the parent: an account given only its
		# own nature still belongs to its Kol's line.
		for fieldname, value in current.items():
			if not value and inherited[fieldname]:
				doc.set(fieldname, inherited[fieldname])
		doc.set(OWN_FIELD, 1)
		return
	doc.update(inherited)


def allow_classification_in_child_company(doc, method=None):
	"""Before an existing account is validated: a change of its classification alone is not a
	change of the chart.

	ERPNext refuses any change to an account of a child company unless the parent company has
	an account of the same name, so that group charts stay in step. A classification (the
	category and expense nature, the nature settings, the cash-flow settings, the posting
	sources or the account role) is not part of the chart's structure, so changing only that skips the check; any
	other change is still checked.
	"""
	previous = doc.get_doc_before_save()
	if previous is None:
		return
	changed = {
		field.fieldname
		for field in doc.meta.fields
		if field.fieldtype not in frappe.model.no_value_fields
		and (doc.get(field.fieldname) or None) != (previous.get(field.fieldname) or None)
	}
	from rahparvaz.accounting import charts, nature, posting_sources
	from rahparvaz.financial_reporting import cash_flow

	classification = {
		*CLASSIFICATION_FIELDS,
		OWN_FIELD,
		*nature.INHERITED_FIELDS,
		nature.OWN_FIELD,
		*cash_flow.INHERITED_FIELDS,
		cash_flow.OWN_FIELD,
		*posting_sources.INHERITED_FIELDS,
		posting_sources.OWN_FIELD,
		charts.ROLE_FIELD,
	}
	only_classification = bool(changed) and changed <= classification
	if only_classification:
		doc.flags.ignore_root_company_validation = True
		doc.flags.rahparvaz_classification_only = True
	elif doc.flags.rahparvaz_classification_only:
		# A document keeps its flags across saves; withdraw only the skip this hook gave.
		doc.flags.ignore_root_company_validation = False
		doc.flags.rahparvaz_classification_only = False


def propagate_classification(doc, method=None):
	"""After a group account is saved: the accounts below it that follow it take its classification."""
	if not doc.is_group or doc.get("is_memorandum") or not frappe.get_meta("Account").has_field(OWN_FIELD):
		return
	if not doc.is_new() and not any(
		doc.has_value_changed(fieldname) for fieldname in (*CLASSIFICATION_FIELDS, "parent_account")
	):
		return
	lft, rgt = frappe.db.get_value("Account", doc.name, ["lft", "rgt"])
	fields = ["name", "parent_account", OWN_FIELD, *CLASSIFICATION_FIELDS]
	if frappe.get_meta("Account").has_field("is_memorandum"):
		fields.append("is_memorandum")
	values = {doc.name: _values(doc)}
	changed = 0
	# Parents come before their children in tree order, so each account reads its parent's
	# final classification.
	for row in frappe.get_all(
		"Account",
		filters={"company": doc.company, "lft": (">", lft), "rgt": ("<", rgt)},
		fields=fields,
		order_by="lft",
	):
		current = _values(row)
		if cint(row.get(OWN_FIELD)) or cint(row.get("is_memorandum")):
			values[row.name] = current
			continue
		target = values.get(row.parent_account, current)
		values[row.name] = target
		if target != current:
			frappe.db.set_value("Account", row.name, target, update_modified=False)
			changed += 1
	if changed:
		frappe.clear_document_cache("Account")


def mark_own_classifications():
	"""Once, when the own-classification field is added: an account whose classification
	differs from its parent's keeps it as its own, so nothing set before is replaced."""
	accounts = frappe.get_all("Account", fields=["name", "parent_account", *CLASSIFICATION_FIELDS])
	by_name = {account.name: _values(account) for account in accounts}
	for account in accounts:
		current = by_name[account.name]
		inherited = by_name.get(account.parent_account) or dict.fromkeys(CLASSIFICATION_FIELDS)
		if any(current.values()) and current != inherited:
			frappe.db.set_value("Account", account.name, OWN_FIELD, 1, update_modified=False)


@frappe.whitelist()
def classification_source(account):
	"""The account its classification comes from: itself, or the nearest parent that set it."""
	frappe.get_doc("Account", account).check_permission("read")
	name = account
	while name:
		row = frappe.db.get_value(
			"Account", name, ["parent_account", OWN_FIELD, *CLASSIFICATION_FIELDS], as_dict=True
		)
		if not row:
			return None
		if cint(row.get(OWN_FIELD)) or not row.parent_account:
			return name if any(_values(row).values()) else None
		name = row.parent_account
	return None


# --- Other settings inherited the same way ----------------------------------------------------------------------------------
# A set of Account fields with its own "own" tick follows the same rule as the classification, independently of it: the
# cash-flow item (cash_flow.py) is one. A Moein with its own category still follows its Kol's item.


def _field_values(source, fields):
	return {fieldname: source.get(fieldname) or None for fieldname in fields}


def _stored(values):
	"""Values as the database keeps them: an empty check is 0, not NULL."""
	meta = frappe.get_meta("Account")
	return {
		fieldname: value
		if value is not None
		else (0 if meta.get_field(fieldname).fieldtype == "Check" else None)
		for fieldname, value in values.items()
	}


def inherit_fields(doc, fields, own_field):
	"""Account ``validate``: take the parent's ``fields``, or keep the account's own (``own_field``).

	Values entered on the account become its own; unticking ``own_field`` gives it its parent's again. Memorandum accounts never
	reach the General Ledger and take none."""
	if not frappe.get_meta("Account").has_field(own_field):
		return
	if doc.get("is_memorandum"):
		doc.update(dict.fromkeys(fields))
		doc.set(own_field, 0)
		return
	inherited = (
		_field_values(frappe.db.get_value("Account", doc.parent_account, fields, as_dict=True) or {}, fields)
		if doc.parent_account
		else dict.fromkeys(fields)
	)
	current = _field_values(doc, fields)
	previous = None if doc.is_new() else doc.get_doc_before_save()
	if previous is not None and cint(previous.get(own_field)) and not cint(doc.get(own_field)):
		doc.update(inherited)
		return
	if cint(doc.get(own_field)):
		return
	before = _field_values(previous, fields) if previous is not None else dict.fromkeys(fields)
	if current != before and any(current.values()) and current != inherited:
		doc.set(own_field, 1)
		return
	doc.update(inherited)


def propagate_fields(doc, fields, own_field):
	"""Account ``on_update``: the accounts below a group that follow it take its ``fields``."""
	if not doc.is_group or doc.get("is_memorandum") or not frappe.get_meta("Account").has_field(own_field):
		return
	if not doc.is_new() and not any(
		doc.has_value_changed(fieldname) for fieldname in (*fields, "parent_account")
	):
		return
	lft, rgt = frappe.db.get_value("Account", doc.name, ["lft", "rgt"])
	values = {doc.name: _field_values(doc, fields)}
	changed = 0
	for row in frappe.get_all(
		"Account",
		filters={"company": doc.company, "lft": (">", lft), "rgt": ("<", rgt)},
		fields=["name", "parent_account", "is_memorandum", own_field, *fields],
		order_by="lft",
	):
		current = _field_values(row, fields)
		if cint(row.get(own_field)) or cint(row.get("is_memorandum")):
			values[row.name] = current
			continue
		target = values.get(row.parent_account, current)
		values[row.name] = target
		if target != current:
			frappe.db.set_value("Account", row.name, _stored(target), update_modified=False)
			changed += 1
	if changed:
		frappe.clear_document_cache("Account")
