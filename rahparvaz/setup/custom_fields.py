"""Every custom field the app adds to other apps' doctypes.

Each part below is a plain definition (doctype -> fields). ``ensure`` creates or updates all of them as the app's; ``create``
does it for one part (the Tafsili layer columns follow Tafsili Settings, the importers make sure of their own fields).
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from rahparvaz.setup import MODULE


def definitions():
	"""Every part, merged per doctype."""
	merged = {}
	for part in (
		memorandum(),
		reporting(),
		nature(),
		cash_flow(),
		posting_sources(),
		standard_descriptions(),
		account_role(),
		register_lock(),
		identity(),
		tafsili_account_tables(),
		tafsili_columns(),
		cheque(),
		accounting_import(),
	):
		for doctype, fields in part.items():
			merged.setdefault(doctype, []).extend(fields)
	return merged


def ensure():
	create(definitions())


def create(fields):
	"""Create the missing fields of ``fields`` (doctype -> definitions) and bring the others up to date, as the app's."""
	create_custom_fields(
		{doctype: [{**field, "module": MODULE} for field in rows] for doctype, rows in fields.items()},
		update=True,
	)
	for doctype in fields:
		frappe.clear_cache(doctype=doctype)


# --- Memorandum (انتظامی) -----------------------------------------------------------------------------------------


def memorandum():
	"""The flag on Account and the memorandum section of the Journal Entry."""
	return {
		"Account": [
			{
				"fieldname": "is_memorandum",
				"label": "Is Memorandum Account",
				"fieldtype": "Check",
				"default": "0",
				"insert_after": "is_group",
				"in_standard_filter": 1,
				"description": (
					"Memorandum (انتظامی) accounts hold guarantees and contingent items. "
					"They are never posted to the General Ledger and appear in no financial report."
				),
			},
		],
		"Journal Entry": [
			{
				"fieldname": "memorandum_section",
				"label": "Memorandum Accounts",
				"fieldtype": "Section Break",
				"insert_after": "accounts",
				"collapsible": 1,
				"collapsible_depends_on": "eval:doc.memorandum_accounts && doc.memorandum_accounts.length",
			},
			{
				"fieldname": "memorandum_accounts",
				"label": "Memorandum Accounts",
				"fieldtype": "Table",
				"options": "Journal Entry Memorandum Account",
				"insert_after": "memorandum_section",
			},
		],
	}


# --- Financial reporting ------------------------------------------------------------------------------------------


def reporting():
	"""Expense nature and inherited classification on Account, discontinued operations, statement row options."""
	from rahparvaz.financial_reporting.classification import EXPENSE_NATURES, NATURE_FIELD, SCOPE_FIELD
	from rahparvaz.financial_reporting.inheritance import OWN_FIELD
	from rahparvaz.localization.standard_reports import REMAINING_FIELD

	return {
		"Account": [
			{
				"fieldname": NATURE_FIELD,
				"label": "Expense Nature",
				"fieldtype": "Select",
				"options": "\n" + "\n".join(EXPENSE_NATURES),
				"insert_after": "account_category",
				"depends_on": "eval:doc.root_type == 'Expense'",
				"description": (
					"The nature of the expense, for the statement by nature and the disclosures "
					"of the statement by function (Iranian Accounting Standard 1, paras 96-98). "
					"Set it on a Kol account; its Moein accounts take it."
				),
			},
			{
				"fieldname": OWN_FIELD,
				"label": "Own Classification",
				"fieldtype": "Check",
				"insert_after": NATURE_FIELD,
				"depends_on": "eval:['Income', 'Expense', 'Equity'].includes(doc.root_type) && doc.parent_account",
				"description": (
					"Unticked: the account category and expense nature come from the parent account (the Kol) "
					"and follow it when it changes. Ticked: they were set on this account and stay. "
					"Untick to take the parent's again."
				),
			},
		],
		"Cost Center": [
			{
				"fieldname": "rahparvaz_discontinued_from",
				"label": "Discontinued Operation From",
				"fieldtype": "Date",
				"insert_after": "is_group",
				"description": (
					"Set when the operations of this cost center (and those under it) are classified as "
					"discontinued. Statements ending on or after this date present their results as "
					"discontinued operations, for every period shown (Iranian Accounting Standard 31)."
				),
			},
		],
		"Financial Report Row": [
			{
				"fieldname": SCOPE_FIELD,
				"label": "Operation Scope",
				"fieldtype": "Select",
				"options": "\nContinuing\nDiscontinued",
				"insert_after": "balance_type",
				"depends_on": "eval:doc.data_source == 'Account Data'",
				"description": (
					"Empty: all operations. Continuing or Discontinued restricts the row to the "
					"operations of that kind (Iranian Accounting Standard 31)."
				),
			},
			{
				"fieldname": REMAINING_FIELD,
				"label": "Remaining Accounts",
				"fieldtype": "Check",
				"insert_after": SCOPE_FIELD,
				"depends_on": "eval:doc.data_source == 'Account Data'",
				"description": (
					"The row takes only the accounts of its filter that no other shown row of the same "
					"operations takes, such as accounts not classified yet, so the statement always "
					"adds up to the ledger."
				),
			},
		],
	}


# --- Account nature (ماهیت حساب) ----------------------------------------------------------------------------------


def nature():
	"""The nature of an account, its control during the year and its year-end adjustment account (accounting/nature.py)."""
	from rahparvaz.accounting import nature as n

	not_memorandum = "eval:!doc.is_memorandum"
	return {
		"Account": [
			{
				# After ERPNext's last field of the first section, so its account type, tax rate, freeze and
				# balance-must-be fields stay there instead of falling into this collapsed one. Not after a field of this
				# app: the Tafsili tables hang on a section only older sites still have, and on a new site the whole
				# chain would land at the end of the form in reverse order.
				"fieldname": "rahparvaz_nature_section",
				"label": "Account Nature",
				"fieldtype": "Section Break",
				"insert_after": "include_in_gross",
				"collapsible": 1,
				"depends_on": not_memorandum,
			},
			{
				"fieldname": n.NATURE_FIELD,
				"label": "Balance Nature",
				"fieldtype": "Select",
				"options": "\n" + "\n".join(n.NATURES),
				"insert_after": "rahparvaz_nature_section",
				"description": (
					"The side the account's balance belongs on. Empty: not important. "
					"Set it on a Kol account; its Moein accounts take it."
				),
			},
			{
				"fieldname": n.CONTROL_FIELD,
				"label": "Nature Control",
				"fieldtype": "Select",
				"options": "\n" + "\n".join(n.CONTROLS),
				"insert_after": n.NATURE_FIELD,
				"depends_on": f"eval:doc.{n.NATURE_FIELD}",
				"description": (
					"What a voucher that leaves the balance on the other side does. Empty: nothing (the Contrary Nature "
					"Balances report still lists it). Warn: it posts with a message. Block: it is refused."
				),
			},
			{
				"fieldname": "rahparvaz_nature_column",
				"fieldtype": "Column Break",
				"insert_after": n.CONTROL_FIELD,
			},
			{
				"fieldname": n.GROUP_FIELD,
				"label": "Control per Tafsili of Group",
				"fieldtype": "Link",
				"options": "Tafsili Group",
				"insert_after": "rahparvaz_nature_column",
				"depends_on": f"eval:doc.{n.NATURE_FIELD}",
				"description": (
					"Empty: the account's balance is checked. A group: the balance of each of its Tafsili accounts on this "
					"account is checked, such as each customer under a receivable account."
				),
			},
			{
				"fieldname": n.COUNTER_FIELD,
				"label": "Nature Adjustment Account",
				"fieldtype": "Link",
				"options": "Account",
				"insert_after": n.GROUP_FIELD,
				"depends_on": f"eval:doc.{n.NATURE_FIELD}",
				"description": (
					"The account a contrary balance moves to at year end, and back from at the next year's opening."
				),
			},
			{
				"fieldname": n.OWN_FIELD,
				"label": "Own Nature Settings",
				"fieldtype": "Check",
				"insert_after": n.COUNTER_FIELD,
				"depends_on": "eval:doc.parent_account && !doc.is_memorandum",
				"description": (
					"Unticked: the nature settings come from the parent account and follow it. Ticked: they were set on "
					"this account and stay. Untick to take the parent's again."
				),
			},
		],
	}


# --- Register locked range ----------------------------------------------------------------------------------------


def cash_flow():
	"""The cash-flow item of an account, its look-through tick, and the item a voucher row can name (cash_flow.py)."""
	from rahparvaz.accounting import nature as n
	from rahparvaz.financial_reporting import cash_flow as cf

	options = "\n" + "\n".join(cf.ITEM_NAMES)
	row_item = {
		"fieldname": cf.ITEM_FIELD,
		"label": "Cash Flow Item",
		"fieldtype": "Select",
		"options": options,
		"description": "Empty: the account's own item. Set it when the account cannot tell, such as paying for an asset "
		"through a supplier's account.",
	}
	return {
		"Account": [
			{
				# After the nature section's last field: a section of this app that every site has.
				"fieldname": "rahparvaz_cash_flow_section",
				"label": "Cash Flow",
				"fieldtype": "Section Break",
				"insert_after": n.OWN_FIELD,
				"collapsible": 1,
				"depends_on": "eval:!doc.is_memorandum",
			},
			{
				"fieldname": cf.ITEM_FIELD,
				"label": "Cash Flow Item",
				"fieldtype": "Select",
				"options": options,
				"insert_after": "rahparvaz_cash_flow_section",
				"description": (
					"The line of the cash-flow statement that cash paid or received against this account goes to. "
					"Set it on a Kol account; its Moein accounts take it. Not needed on cash and bank accounts."
				),
			},
			{
				"fieldname": cf.LOOK_THROUGH_FIELD,
				"label": "Look Through for Cash Flow",
				"fieldtype": "Check",
				"insert_after": cf.ITEM_FIELD,
				"description": (
					"For accounts cash only passes through, such as cheque accounts: cash against a row that names a cheque "
					"goes to the line of the cheque's first step."
				),
			},
			{
				"fieldname": "rahparvaz_cash_flow_column",
				"fieldtype": "Column Break",
				"insert_after": cf.LOOK_THROUGH_FIELD,
			},
			{
				"fieldname": cf.OWN_FIELD,
				"label": "Own Cash Flow Settings",
				"fieldtype": "Check",
				"insert_after": "rahparvaz_cash_flow_column",
				"depends_on": "eval:doc.parent_account && !doc.is_memorandum",
				"description": (
					"Unticked: the cash-flow settings come from the parent account and follow it. Ticked: they were set on "
					"this account and stay. Untick to take the parent's again."
				),
			},
		],
		"Journal Entry Account": [{**row_item, "insert_after": "cheque"}],
		"Payment Entry": [{**row_item, "insert_after": "cheque"}],
	}


def posting_sources():
	"""Which parts of the system may post to an account (accounting/posting_sources.py)."""
	from rahparvaz.accounting import posting_sources as ps
	from rahparvaz.financial_reporting import cash_flow as cf

	restricted = f"eval:doc.{ps.RESTRICT_FIELD}"
	ticks = [
		{
			"fieldname": ps.SOURCE_FIELDS[source],
			"label": ps.LABELS[source],
			"fieldtype": "Check",
			"depends_on": restricted,
		}
		for source in ps.SOURCES
	]
	half = len(ticks) // 2
	fields = [
		{
			"fieldname": "rahparvaz_sources_section",
			"label": "Posting Sources",
			"fieldtype": "Section Break",
			"collapsible": 1,
			"depends_on": "eval:!doc.is_memorandum",
		},
		{
			"fieldname": ps.RESTRICT_FIELD,
			"label": "Take Postings Only from Ticked Sources",
			"fieldtype": "Check",
			"description": (
				"Unticked: any voucher may post to this account. Ticked: only the sources ticked here may. Openings, closings "
				"and entries the system makes by itself always may. Set it on a Kol account; its Moein accounts take it."
			),
		},
		*ticks[:half],
		{"fieldname": "rahparvaz_sources_column", "fieldtype": "Column Break"},
		*ticks[half:],
		{
			"fieldname": ps.OWN_FIELD,
			"label": "Own Posting Sources",
			"fieldtype": "Check",
			"depends_on": "eval:doc.parent_account && !doc.is_memorandum",
			"description": (
				"Unticked: the posting sources come from the parent account and follow it. Ticked: they were set on this "
				"account and stay. Untick to take the parent's again."
			),
		},
	]
	previous = cf.OWN_FIELD
	for field in fields:
		field["insert_after"] = previous
		previous = field["fieldname"]
	return {"Account": fields}


def standard_descriptions():
	"""The ready texts for the description of an account's voucher rows (voucher_entry/descriptions.py)."""
	from rahparvaz.accounting import posting_sources as ps
	from rahparvaz.voucher_entry import descriptions

	return {
		"Account": [
			{
				"fieldname": "rahparvaz_standard_descriptions_section",
				"label": "Standard Descriptions",
				"fieldtype": "Section Break",
				"insert_after": ps.OWN_FIELD,
				"collapsible": 1,
			},
			{
				"fieldname": descriptions.FIELD,
				"label": "Standard Descriptions",
				"fieldtype": "Table",
				"options": descriptions.CHILD,
				"insert_after": "rahparvaz_standard_descriptions_section",
				"description": (
					"Offered as the description of a voucher row on this account is typed. The descriptions of a group are "
					"offered on every account below it."
				),
			},
		],
	}


def account_role():
	"""What an account is for, where ERPNext has no Company field for it: the year-end, VAT and payroll accounts
	(accounting/charts)."""
	from rahparvaz.accounting import charts

	return {
		"Account": [
			{
				"fieldname": charts.ROLE_FIELD,
				"label": "Account Role",
				"fieldtype": "Select",
				"options": "\n" + "\n".join(charts.STORED_ROLES),
				"insert_after": "account_type",
				"depends_on": "eval:!doc.is_group && !doc.is_memorandum",
				"description": (
					"What the account is used for, read by the year-end closing, the VAT setup and payroll. One account per "
					"role in a company."
				),
			},
		],
	}


def register_lock():
	"""The reason an import gives for posting into a locked period (register/lock.py)."""
	from rahparvaz.register.lock import REASON_FIELD

	return {
		"Data Import": [
			{
				"fieldname": REASON_FIELD,
				"label": "Reason for Posting into a Locked Period",
				"fieldtype": "Small Text",
				"insert_after": "import_type",
				"description": (
					"Needed only when the imported vouchers are dated in a permanent range or in a year whose closing is "
					"posted. Fill it before starting the import; only the changer role may import there. It is written to "
					"each voucher's register trail."
				),
			},
		],
	}


# --- Party identity -----------------------------------------------------------------------------------------------


def identity():
	"""The Iranian identity section on the parties (an employee is an individual: no legal id or economic code)."""
	from rahparvaz.party_identity import FIELDS, INDEXED, LEGAL_ENTITY_ONLY, PARTIES

	fields = {}
	for doctype, (anchor, _title) in PARTIES.items():
		rows = [
			{
				"fieldname": "ir_identity_section",
				"label": "Iranian Identity",
				"fieldtype": "Section Break",
				"insert_after": anchor,
				"collapsible": 1,
			}
		]
		previous = "ir_identity_section"
		for fieldname, fieldtype, label, options in FIELDS:
			if doctype == "Employee" and fieldname in LEGAL_ENTITY_ONLY:
				continue
			row = {
				"fieldname": fieldname,
				"label": label,
				"fieldtype": fieldtype,
				"insert_after": previous,
				"no_copy": 1,
			}
			if options:
				row["options"] = options
			if fieldname in INDEXED:
				row["search_index"] = 1
			rows.append(row)
			previous = fieldname
		fields[doctype] = rows
	return fields


# --- Tafsili ------------------------------------------------------------------------------------------------------


def tafsili_account_tables():
	"""The layer setup of an account: three flat tables, edited together by one dialog."""
	tables = [
		("tafsili_layers", "Tafsili Layers", "Account Tafsili Layer"),
		("tafsili_targets", "Tafsili Layer Targets", "Account Tafsili Target"),
		("tafsili_leaves", "Tafsili Layer Leaves", "Account Tafsili Leaf"),
	]
	fields = []
	previous = "tafsili_rules_section"
	for fieldname, label, options in tables:
		fields.append(
			{
				"fieldname": fieldname,
				"label": label,
				"fieldtype": "Table",
				"options": options,
				"insert_after": previous,
				"hidden": 1,
				"no_copy": 0,
			}
		)
		previous = fieldname
	return {"Account": fields}


def tafsili_columns(count=None):
	"""The ``tafsili_<n>`` columns up to the configured number of layers, and the automatic markers.

	GL Entry and the posting rows get the columns as custom fields; the memorandum tables define the first
	``DEFAULT_MAX_LAYERS`` in their own JSON, so only a higher limit adds custom fields to them. Header-level postings
	(an invoice's receivable, a payment's two sides) take their layers from fields of the header.
	"""
	from rahparvaz.tafsili import settings

	count = count or settings.max_layers()
	fields = {}
	for doctype in settings.CUSTOM_COLUMN_DOCTYPES:
		fields[doctype] = [_tafsili_column(doctype, layer) for layer in range(1, count + 1)]
	if count > settings.DEFAULT_MAX_LAYERS:
		for doctype in settings.OWN_COLUMN_DOCTYPES:
			fields[doctype] = [
				_tafsili_column(doctype, layer) for layer in range(settings.DEFAULT_MAX_LAYERS + 1, count + 1)
			]
	for doctype, headers in settings.HEADER_COLUMN_DOCTYPES.items():
		fields[doctype] = []
		for prefix, after, caption in headers:
			fields[doctype] += [
				{
					"fieldname": f"{prefix}tafsili_{layer}",
					"label": f"{caption} Tafsili {layer}",
					"fieldtype": "Link",
					"options": "Tafsili Leaf",
					"insert_after": after if layer == 1 else f"{prefix}tafsili_{layer - 1}",
					"no_copy": 1,
				}
				for layer in range(1, count + 1)
			]
	# The automatic marker: bit n is set when completion filled layer n (copies recompute those cells).
	for doctype in settings.ROW_DOCTYPES:
		fields[doctype].append(_tafsili_marker("tafsili_auto", f"tafsili_{count}", copy=True))
	for doctype, headers in settings.HEADER_COLUMN_DOCTYPES.items():
		for prefix, _after, _caption in headers:
			fields[doctype].append(
				_tafsili_marker(f"{prefix}tafsili_auto", f"{prefix}tafsili_{count}", copy=False)
			)
	return fields


def _tafsili_column(doctype, layer):
	from rahparvaz.tafsili import settings

	field = {
		"fieldname": f"tafsili_{layer}",
		"label": f"Tafsili {layer}",
		"fieldtype": "Link",
		"options": "Tafsili Leaf",
		"search_index": 1,
	}
	if layer == 1:
		field["insert_after"] = {
			"Journal Entry Account": "account",
			"Sales Invoice Item": "income_account",
			"Sales Taxes and Charges": "account_head",
			"Payment Entry Deduction": "account",
			"Advance Taxes and Charges": "account_head",
			"Purchase Invoice Item": "expense_account",
			"Purchase Taxes and Charges": "account_head",
		}.get(doctype)
	else:
		field["insert_after"] = f"tafsili_{layer - 1}"
	if doctype == "GL Entry":
		field.update(read_only=1, no_copy=1, in_standard_filter=1)
		field["insert_after"] = field["insert_after"] or "project"
	elif doctype in settings.ROW_DOCTYPES:
		field["in_list_view"] = 1
		field["columns"] = 2
	return {key: value for key, value in field.items() if value is not None}


def _tafsili_marker(fieldname, after, *, copy):
	return {
		"fieldname": fieldname,
		"label": "Tafsili Filled Automatically",
		"fieldtype": "Int",
		"hidden": 1,
		"read_only": 1,
		"no_copy": 0 if copy else 1,
		"insert_after": after,
	}


# --- Cheques ------------------------------------------------------------------------------------------------------


def cheque():
	"""The cheque a Journal Entry row or a Payment Entry names: the ledger stage derives its Tafsili account from it."""
	return {
		"Journal Entry Account": [
			{
				"fieldname": "cheque",
				"label": "Cheque",
				"fieldtype": "Link",
				"options": "Cheque",
				"insert_after": "bank_account",
				"no_copy": 1,
				"read_only": 1,
				"search_index": 1,
			}
		],
		"Payment Entry": [
			{
				"fieldname": "cheque",
				"label": "Cheque",
				"fieldtype": "Link",
				"options": "Cheque",
				"insert_after": "reference_date",
				"no_copy": 1,
				"read_only": 1,
			}
		],
	}


# --- Accounting import --------------------------------------------------------------------------------------------


def accounting_import():
	"""Where an imported voucher came from: its batch, the source keys and numbers (the importers look vouchers up by them).

	A copy of an imported voucher is a new voucher, so none of them is copied; the fingerprint is unique besides.
	"""
	return {
		"Accounting Import Batch": [
			{
				"fieldname": "source_amount_scale",
				"label": "Source Amount to Rial Multiplier",
				"fieldtype": "Int",
				"default": "1",
				"insert_after": "target_currency",
				"read_only": 1,
			},
		],
		"Journal Entry": [
			{
				"fieldname": "accounting_import_section",
				"label": "Accounting Import Source",
				"fieldtype": "Section Break",
				"insert_after": "user_remark",
				"collapsible": 1,
			},
			{
				"fieldname": "accounting_import_batch",
				"label": "Accounting Import Batch",
				"fieldtype": "Link",
				"options": "Accounting Import Batch",
				"insert_after": "accounting_import_section",
				"read_only": 1,
				"no_copy": 1,
				"in_standard_filter": 1,
			},
			{
				"fieldname": "accounting_import_source_key",
				"label": "Source Voucher Key",
				"fieldtype": "Data",
				"insert_after": "accounting_import_batch",
				"read_only": 1,
				"no_copy": 1,
			},
			{
				"fieldname": "accounting_import_fingerprint",
				"label": "Import Fingerprint",
				"fieldtype": "Data",
				"insert_after": "accounting_import_source_key",
				"read_only": 1,
				"no_copy": 1,
				"hidden": 1,
				"unique": 1,
			},
			{
				"fieldname": "accounting_import_voucher_number",
				"label": "Source Voucher Number",
				"fieldtype": "Data",
				"insert_after": "accounting_import_fingerprint",
				"read_only": 1,
				"no_copy": 1,
				"in_standard_filter": 1,
			},
			{
				"fieldname": "accounting_import_fiscal_year",
				"label": "Source Fiscal Year",
				"fieldtype": "Data",
				"insert_after": "accounting_import_voucher_number",
				"read_only": 1,
				"no_copy": 1,
				"in_standard_filter": 1,
			},
			{
				"fieldname": "accounting_import_source_kind",
				"label": "Source Voucher Kind",
				"fieldtype": "Data",
				"insert_after": "accounting_import_fiscal_year",
				"read_only": 1,
				"no_copy": 1,
			},
		],
		"Journal Entry Account": [
			{
				"fieldname": "accounting_import_source_line_key",
				"label": "Source Voucher Line Key",
				"fieldtype": "Data",
				"insert_after": "user_remark",
				"read_only": 1,
				"no_copy": 1,
			},
		],
	}
