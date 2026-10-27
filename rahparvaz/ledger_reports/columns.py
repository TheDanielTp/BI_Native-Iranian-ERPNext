"""Column catalog and per-user column layouts of the Iranian ledgers.

Each book (Journal, Kol, Moein, Tafsili) owns a fixed, data-independent catalog of
the columns it can show. A column is *mandatory* (the bare minimum of that book),
or shown by default ("always"), shown only when the rows have a value ("auto"),
or hidden by default ("never"). A user's saved layout (order and explicit
show/hide choices) is applied on the server, so the table, print, PDF and
Excel/CSV exports all see the same columns.
"""

import json

import frappe
from frappe import _
from frappe.model.utils.user_settings import get_user_settings, update_user_settings

from rahparvaz.ledger_reports.extras import add_balance_side, add_source_document_number
from rahparvaz.ledger_reports.presentation import get_visible_dimensions
from rahparvaz.tafsili.reporting import get_layer_columns, get_max_layers

BOOKS = ("Journal", "Kol", "Moein", "Tafsili")
SETTINGS_KEY = "Iranian Accounting Ledger columns"
CURRENCY_FIELD = "presentation_currency"

GROUPS = {
	"identity": "سند",
	"account": "حساب",
	"tafsili": "تفصیلی",
	"party": "شخص",
	"amount": "مبالغ",
	"text": "توضیحات",
	"extra": "ارز و ابعاد",
}

# The bare minimum of each book. Total, opening and closing rows put their label in
# the first mandatory text column (Journal: account title; other books: description),
# so these can never be hidden.
MANDATORY = {
	"Journal": ("posting_date", "voucher_no", "account_code", "account_title", "debit", "credit"),
	"Moein": ("posting_date", "voucher_no", "debit", "credit", "balance", "remarks"),
	"Kol": ("posting_date", "voucher_no", "debit", "credit", "balance", "remarks"),
	"Tafsili": (
		"posting_date",
		"voucher_no",
		"account_code",
		"account_title",
		"debit",
		"credit",
		"balance",
		"remarks",
	),
}
AUTO = {"source_document_number", "entry_status", "party_type", "party"}
NEVER = {
	"voucher_difference",
	"debit_in_transaction_currency",
	"credit_in_transaction_currency",
	"transaction_currency",
	"project",
	"cost_center",
}
# One account per report: its identity is already in the filters.
SINGLE_ACCOUNT_BOOKS = {"Moein", "Kol"}
TRANSACTION_FIELDS = (
	"debit_in_transaction_currency",
	"credit_in_transaction_currency",
	"transaction_currency",
)


def _column(fieldname, label, group, fieldtype="Data", width=120, options=None):
	column = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width, "group": group}
	if options:
		column["options"] = options
	return column


def build_catalog(book, max_layers):
	"""Every column the book can show, in its default order, with visibility rules."""
	has_balance = book != "Journal"
	columns = [
		_column("posting_date", "تاریخ سند", "identity", "Date", 115),
		_column("voucher_no", "شماره سند", "identity", "Dynamic Link", 185, "voucher_type"),
		_column("source_document_number", "شماره سند منبع", "identity", width=110),
	]
	if book == "Journal":
		columns += [
			_column("entry_status", "وضعیت", "identity", width=100),
			_column("kol_code", "کد کل", "account", width=90),
			_column("kol_title", "عنوان کل", "account", width=200),
		]
	moein = book == "Journal"
	columns += [
		_column("account_code", "کد معین" if moein else "کد حساب", "account"),
		_column("account_title", "عنوان معین" if moein else "عنوان حساب", "account", width=220),
	]
	if book != "Kol":
		for layer_column in get_layer_columns(max_layers, split_code_and_title=True):
			columns.append({**layer_column, "group": "tafsili"})
		columns += [
			_column("party_type", "نوع شخص", "party", width=110),
			_column("party", "شخص", "party", width=160),
		]
	columns += [
		_column("debit", "بدهکار", "amount", "Currency", 150, CURRENCY_FIELD),
		_column("credit", "بستانکار", "amount", "Currency", 150, CURRENCY_FIELD),
	]
	if book == "Journal":
		columns.append(_column("voucher_difference", "اختلاف سند", "amount", "Currency", 150, CURRENCY_FIELD))
	if has_balance:
		columns += [
			_column("balance", "مانده", "amount", "Currency", 150, CURRENCY_FIELD),
			_column("balance_side", "تشخیص", "amount", width=70),
		]
	columns += [
		_column("remarks", "شرح ردیف", "text", width=300),
		_column("voucher_type_title", "نوع سند", "text", width=140),
		_column(
			"debit_in_transaction_currency",
			_("Debit in Transaction Currency"),
			"extra",
			"Currency",
			150,
			"transaction_currency",
		),
		_column(
			"credit_in_transaction_currency",
			_("Credit in Transaction Currency"),
			"extra",
			"Currency",
			150,
			"transaction_currency",
		),
		_column("transaction_currency", _("Transaction Currency"), "extra", "Link", 100, "Currency"),
		_column("project", _("Project"), "extra", "Link", 140, "Project"),
		_column("cost_center", _("Cost Center"), "extra", "Link", 140, "Cost Center"),
	]
	for dimension in get_visible_dimensions():
		columns.append(
			_column(
				dimension.fieldname,
				_(dimension.label),
				"extra",
				"Link",
				140,
				dimension.document_type,
			)
		)

	mandatory = set(MANDATORY[book])
	hidden_by_default = set(NEVER) | {column["fieldname"] for column in columns if column["group"] == "extra"}
	if book in SINGLE_ACCOUNT_BOOKS:
		hidden_by_default |= {"account_code", "account_title"}
	if book == "Journal":
		# Available, but the daybook's default line names the Moein (and Tafsili) only.
		hidden_by_default |= {"kol_code", "kol_title"}
	for column in columns:
		name = column["fieldname"]
		column["mandatory"] = name in mandatory
		column["default"] = "never" if name in hidden_by_default else "auto" if name in AUTO else "always"
	return columns


def public_column(column):
	"""The column as Frappe needs it, without this module's bookkeeping keys."""
	return {key: value for key, value in column.items() if key not in ("group", "default", "mandatory")}


# --- Stored layouts -------------------------------------------------------------------------


def _read_layouts():
	raw = get_user_settings(SETTINGS_KEY)
	settings = json.loads(raw) if isinstance(raw, str) else (raw or {})
	return settings.get("column_layout") or {}


def _write_layouts(layouts):
	"""Cache for fast reads and the database row itself, so a cache flush loses nothing."""
	update_user_settings(SETTINGS_KEY, {"column_layout": layouts})
	data = json.dumps({"column_layout": layouts})
	frappe.db.multisql(
		{
			"mariadb": """INSERT INTO `__UserSettings`(`user`, `doctype`, `data`)
				VALUES (%s, %s, %s) ON DUPLICATE key UPDATE `data`=%s""",
			"*": """INSERT INTO `__UserSettings` (`user`, `doctype`, `data`)
				VALUES (%s, %s, %s) ON CONFLICT (`user`, `doctype`) DO UPDATE SET `data`=%s""",
		},
		(frappe.session.user, SETTINGS_KEY, data, data),
	)


def resolve(book, catalog):
	"""Effective order and per-column state: True, False, or "auto" (decided by the data)."""
	saved = _read_layouts().get(book) or {}
	names = [column["fieldname"] for column in catalog]
	order = [name for name in saved.get("order", []) if name in names]
	for index, name in enumerate(names):
		if name in order:
			continue
		# A column the saved layout has never seen goes after its default predecessor.
		previous = next((names[i] for i in range(index - 1, -1, -1) if names[i] in order), None)
		order.insert(order.index(previous) + 1 if previous else 0, name)
	explicit = saved.get("explicit") or {}
	state = {}
	for column in catalog:
		name = column["fieldname"]
		if column["mandatory"]:
			state[name] = True
		elif name in explicit:
			state[name] = bool(explicit[name])
		else:
			state[name] = {"always": True, "never": False, "auto": "auto"}[column["default"]]
	return order, state


def requested(book, catalog, fieldnames):
	"""True if the user explicitly asked for any of these columns (they are hidden otherwise)."""
	_, state = resolve(book, catalog)
	return any(state.get(name) is True for name in fieldnames)


def apply_layout(book, catalog, rows):
	"""Return the visible columns in the user's order, after enriching rows for them."""
	by_name = {column["fieldname"]: column for column in catalog}
	order, state = resolve(book, catalog)
	if "balance" in by_name and state.get("balance_side") is not False:
		add_balance_side(rows)
	if state.get("source_document_number") is not False:
		add_source_document_number(rows)
	for name, value in list(state.items()):
		if value == "auto":
			state[name] = any(row.get(name) for row in rows)
	if state.get("remarks") is False:
		for row in rows:
			row.pop("remarks", None)
	return [public_column(by_name[name]) for name in order if state[name]], rows


# --- Dialog API -----------------------------------------------------------------------------


def _catalog_for(ledger_type, company, categorize_by=None):
	if ledger_type not in BOOKS:
		frappe.throw(_("Invalid ledger type."))
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)
	frappe.get_doc("Company", company).check_permission("read")
	# Consolidated vouchers mix Tafsili accounts, so that book view has no Tafsili columns.
	layers = 0 if categorize_by == "Categorize by Voucher (Consolidated)" else get_max_layers(company)
	return build_catalog(ledger_type, layers)


@frappe.whitelist()
def get_column_layout(ledger_type, company, categorize_by=None):
	"""The book's columns in the user's order, for the column editor."""
	catalog = _catalog_for(ledger_type, company, categorize_by)
	by_name = {column["fieldname"]: column for column in catalog}
	order, state = resolve(ledger_type, catalog)
	return {
		"customized": bool(_read_layouts().get(ledger_type)),
		"columns": [
			{
				"fieldname": name,
				"label": by_name[name]["label"],
				"group": GROUPS[by_name[name]["group"]],
				"mandatory": by_name[name]["mandatory"],
				"visible": state[name] is not False,
				"automatic": state[name] == "auto",
			}
			for name in order
		],
	}


@frappe.whitelist()
def save_column_layout(ledger_type, company, order, explicit=None, categorize_by=None):
	"""Store the order and the show/hide choices the user changed."""
	catalog = _catalog_for(ledger_type, company, categorize_by)
	names = {column["fieldname"] for column in catalog}
	mandatory = {column["fieldname"] for column in catalog if column["mandatory"]}
	order = [name for name in frappe.parse_json(order) if isinstance(name, str)]
	explicit = frappe.parse_json(explicit) or {}
	layouts = _read_layouts()
	previous = layouts.get(ledger_type) or {}
	# Choices about columns this catalog does not contain (for example Tafsili layers
	# while consolidated) are kept for the views that do.
	kept_order = [name for name in previous.get("order", []) if name not in names]
	kept_explicit = {
		name: value for name, value in (previous.get("explicit") or {}).items() if name not in names
	}
	merged = {name: value for name, value in (previous.get("explicit") or {}).items() if name in names}
	for name, value in explicit.items():
		if name in names and name not in mandatory:
			merged[name] = bool(value)
	layouts[ledger_type] = {
		"order": [name for name in order if name in names] + kept_order,
		"explicit": {**kept_explicit, **merged},
	}
	_write_layouts(layouts)
	return get_column_layout(ledger_type, company, categorize_by)


@frappe.whitelist()
def reset_column_layout(ledger_type, company, categorize_by=None):
	"""Forget the user's layout for this book."""
	_catalog_for(ledger_type, company, categorize_by)
	layouts = _read_layouts()
	layouts.pop(ledger_type, None)
	_write_layouts(layouts)
	return get_column_layout(ledger_type, company, categorize_by)
