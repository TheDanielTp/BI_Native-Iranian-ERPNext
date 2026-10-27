"""Opening, closing and account-closing documents.

ERPNext supports two of the three natively: the Journal Entry type ``Opening Entry``
(``is_opening``) and the Period Closing Voucher, which closes income and expense
accounts. It has no document for closing the permanent accounts (اختتامیه), so this
module adds two Journal Entry types for it and is the single place that says which
document is of which kind. Every report uses it.

========================  ===========================================================
kind                      how a GL row is recognised
========================  ===========================================================
``opening``    افتتاحیه    ``is_opening = 'Yes'`` (Journal Entry type Opening Entry)
``closing``    اختتامیه    ``voucher_subtype = 'Closing Entry'``
``account_closing``        ``voucher_subtype = 'Account Closing Entry'`` or an ERPNext
  بستن حساب‌ها              Period Closing Voucher
========================  ===========================================================

``voucher_subtype`` is what ERPNext itself copies from the Journal Entry's type onto
every GL row, so no GL schema change is needed.
"""

import json
from contextlib import contextmanager

import frappe

OPENING_ENTRY = "Opening Entry"
CLOSING_ENTRY = "Closing Entry"
ACCOUNT_CLOSING_ENTRY = "Account Closing Entry"
PERIOD_CLOSING_VOUCHER = "Period Closing Voucher"

KINDS = ("opening", "closing", "account_closing")
# Frappe leaves unchecked checkboxes out of a report request, so the filters are
# phrased as "ignore": absent means the documents are included, as before.
EXCLUDE_FILTERS = {
	"opening": "exclude_opening_documents",
	"closing": "exclude_closing_documents",
	"account_closing": "exclude_account_closing_documents",
}
KIND_VOUCHER_TYPES = {
	"opening": OPENING_ENTRY,
	"closing": CLOSING_ENTRY,
	"account_closing": ACCOUNT_CLOSING_ENTRY,
	"regular": "Journal Entry",
}
_FLAG = "rahparvaz_excluded_kinds"


# Flow statements (profit and loss, cash flow) report a period's own activity. None of the
# three kinds is activity: the account-closing document reverses the year's income and
# expense, and the opening and closing documents only carry balances. So these statements
# leave them out unless a request asks for them, which also protects callers (ERPNext's own
# report pages, charts, the API) that never send a filter.
INCLUDE_FILTERS = {
	"opening": "include_opening_documents",
	"closing": "include_closing_documents",
	"account_closing": "include_account_closing_documents",
}


def excluded_kinds(filters):
	"""The kinds a report was asked to leave out."""
	return {
		kind
		for kind, fieldname in EXCLUDE_FILTERS.items()
		if frappe.utils.cint((filters or {}).get(fieldname))
	}


def flow_excluded_kinds(filters):
	"""The kinds a flow statement leaves out: all of them, except those explicitly included."""
	return {
		kind
		for kind, fieldname in INCLUDE_FILTERS.items()
		if not frappe.utils.cint((filters or {}).get(fieldname))
	}


# --- Classification -------------------------------------------------------------------------


def entry_kind(entry):
	"""The kind of a GL row (a dict with is_opening, voucher_type, voucher_subtype), or None."""
	if entry.get("is_opening") == "Yes":
		return "opening"
	subtype = entry.get("voucher_subtype")
	if subtype == CLOSING_ENTRY:
		return "closing"
	if subtype == ACCOUNT_CLOSING_ENTRY or entry.get("voucher_type") == PERIOD_CLOSING_VOUCHER:
		return "account_closing"
	return None


def drop_excluded(entries, kinds):
	"""GL rows without those of an excluded kind."""
	if not kinds:
		return entries
	return [entry for entry in entries if entry_kind(entry) not in kinds]


def exclusion_sql(kinds, prefix=""):
	"""``and ...`` conditions for a raw GL Entry query. Only constants are inlined."""
	conditions = []
	if "opening" in kinds:
		conditions.append(f"coalesce({prefix}is_opening, 'No') != 'Yes'")
	if "closing" in kinds:
		conditions.append(f"coalesce({prefix}voucher_subtype, '') != '{CLOSING_ENTRY}'")
	if "account_closing" in kinds:
		conditions.append(
			f"not (coalesce({prefix}voucher_subtype, '') = '{ACCOUNT_CLOSING_ENTRY}'"
			f" or {prefix}voucher_type = '{PERIOD_CLOSING_VOUCHER}')"
		)
	return "".join(f" and {condition}" for condition in conditions)


def exclusion_query(query, table, kinds, doctype="GL Entry"):
	"""The same conditions for a Frappe query-builder query on GL Entry (or its closing-balance copy)."""
	from frappe.query_builder.functions import IfNull

	if doctype != "GL Entry":
		# Account Closing Balance rows exist only for Period Closing Vouchers.
		if "account_closing" in kinds:
			query = query.where(table.is_period_closing_voucher_entry == 0)
		return query
	if "opening" in kinds:
		query = query.where(IfNull(table.is_opening, "No") != "Yes")
	if "closing" in kinds:
		query = query.where(IfNull(table.voucher_subtype, "") != CLOSING_ENTRY)
	if "account_closing" in kinds:
		query = query.where(
			~(
				(IfNull(table.voucher_subtype, "") == ACCOUNT_CLOSING_ENTRY)
				| (table.voucher_type == PERIOD_CLOSING_VOUCHER)
			)
		)
	return query


# --- ERPNext's financial-statement queries ---------------------------------------------------


@contextmanager
def excluding(kinds):
	"""Leave these kinds out of ERPNext's financial-statement account balances.

	ERPNext's balance functions only know about Period Closing Vouchers. The one query
	function they all share is wrapped once, and the wrapper acts only inside this block
	and only for the current request, so other reports and other requests are untouched.
	"""
	_install_statement_hook()
	previous = frappe.flags.get(_FLAG)
	frappe.flags[_FLAG] = set(kinds)
	try:
		yield
	finally:
		frappe.flags[_FLAG] = previous


def active_exclusions():
	"""The kinds the enclosing ``excluding`` block leaves out (empty outside one)."""
	return frappe.flags.get(_FLAG) or set()


def _install_statement_hook():
	from erpnext.accounts.report import financial_statements

	original = financial_statements.apply_additional_conditions
	if getattr(original, "_rahparvaz_kinds", False):
		return

	def apply_additional_conditions(doctype, query, from_date, ignore_closing_entries, filters):
		query = original(doctype, query, from_date, ignore_closing_entries, filters)
		kinds = frappe.flags.get(_FLAG)
		if kinds:
			query = exclusion_query(query, frappe.qb.DocType(doctype), kinds, doctype)
		return query

	apply_additional_conditions._rahparvaz_kinds = True
	financial_statements.apply_additional_conditions = apply_additional_conditions


# --- The Journal Entry types ----------------------------------------------------------------


def ensure_voucher_types():
	"""Offer the two closing types on Journal Entry, keeping ERPNext's own list intact.

	The list is rebuilt from ERPNext's definition plus what the site already has, so a
	type that a later ERPNext version adds is not lost. Safe to run on every migrate.
	"""
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	path = frappe.get_app_path("erpnext", "accounts", "doctype", "journal_entry", "journal_entry.json")
	with open(path, encoding="utf-8") as handle:
		field = next(f for f in json.load(handle)["fields"] if f["fieldname"] == "voucher_type")
	base = field["options"].split("\n")
	current = (frappe.get_meta("Journal Entry").get_field("voucher_type").options or "").split("\n")
	options = [*base, *(o for o in current if o and o not in base)]
	options += [t for t in (CLOSING_ENTRY, ACCOUNT_CLOSING_ENTRY) if t not in options]
	if options == current:
		return False
	make_property_setter(
		"Journal Entry",
		"voucher_type",
		"options",
		"\n".join(options),
		"Text",
		validate_fields_for_doctype=False,
	)
	frappe.clear_cache(doctype="Journal Entry")
	return True


def after_migrate():
	ensure_voucher_types()


# --- Changing the kind of an existing document -------------------------------------------------


def reclassify_journal_entry(name, kind, *, comment=True):
	"""Set the kind of a Journal Entry and of the GL rows it posted.

	For documents that were created before these types existed (for example imports).
	"""
	if kind not in KIND_VOUCHER_TYPES:
		frappe.throw(f"Unknown document kind: {kind}")
	voucher_type = KIND_VOUCHER_TYPES[kind]
	is_opening = "Yes" if kind == "opening" else "No"
	current = frappe.db.get_value("Journal Entry", name, ["voucher_type", "is_opening"], as_dict=True)
	if not current:
		frappe.throw(f"Journal Entry {name} does not exist")
	if (current.voucher_type, current.is_opening) == (voucher_type, is_opening):
		return False
	# The documents are submitted; this changes classification only, never amounts.
	frappe.db.set_value(
		"Journal Entry",
		name,
		{"voucher_type": voucher_type, "is_opening": is_opening},
		update_modified=False,
	)
	frappe.db.sql(
		"""update `tabGL Entry` set voucher_subtype = %s, is_opening = %s
		where voucher_type = 'Journal Entry' and voucher_no = %s""",
		(voucher_type, is_opening, name),
	)
	# The document's memorandum (انتظامی) rows carry the same kind.
	from rahparvaz.memorandum import posting

	posting.classify(name, voucher_subtype=voucher_type, is_opening=is_opening)
	if comment:
		frappe.get_doc("Journal Entry", name).add_comment(
			"Info", f"Document kind changed from {current.voucher_type} to {voucher_type}."
		)
	return True
