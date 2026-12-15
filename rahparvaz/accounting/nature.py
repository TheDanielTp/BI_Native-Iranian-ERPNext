"""Account nature (ماهیت حساب) and its control during the year.

An account's nature says on which side its balance belongs: debit (assets, expenses) or credit (liabilities, equity,
income). Blank means not important (a clearing or mixed account). The control says what a posting that leaves the balance on
the other side does:

* blank: nothing (the contrary-nature report still lists it);
* ``Warn``: the voucher posts and the user sees a message;
* ``Block``: the voucher is refused.

The check runs per account, or per account and leaf of one Tafsili group (``GROUP_FIELD``): the usual case is a customer with
a credit balance under a debit receivable account. A row without a leaf of that group is checked at the account level.

The balance checked is the account's (or account and leaf's) balance after the voucher, as of the end of the voucher's fiscal
year: one aggregate over the account's ledger rows, not ERPNext's ``balance_must_be``, which sums the account's whole history
on every ledger row and can only refuse. A balance-sheet account counts every row up to that date; an income or expense
account only the rows of that year. Contrary balances on earlier days are the report's business.

The check runs once per voucher, after its ledger rows exist (``on_submit``), so two rows of one voucher on the same account
are seen together. It does not run for:

* imports, patches, migrations, installs and the setup wizard, because real history holds contrary balances (an overpaid
  customer);
* the year-end tool's own vouchers, whose nature adjustment exists to move contrary balances, and ERPNext's Period Closing
  Voucher;
* cancellations, which only warn: refusing one would trap the user, and the register already guards Permanent cancels.

A caller that wants the warnings rather than a message (another app's dry run, such as payroll's trial posting) gives the voucher
an empty list in ``doc.flags.rahparvaz_nature_warnings`` before submit or cancel: each warned row is added to it as
``(account, leaf, nature, balance, message)`` instead of a popup. A ``Block`` still refuses the voucher with its message.

Nature, control, group and the year-end counter account are inherited from the parent account (the Kol) like the
classification (``financial_reporting/inheritance.py``), with their own "own" flag, so setting a nature does not freeze a
Moein's category.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

NATURE_FIELD = "rahparvaz_balance_nature"
CONTROL_FIELD = "rahparvaz_nature_control"
GROUP_FIELD = "rahparvaz_nature_group"
COUNTER_FIELD = "rahparvaz_nature_counter_account"
OWN_FIELD = "rahparvaz_own_nature"
INHERITED_FIELDS = (NATURE_FIELD, CONTROL_FIELD, GROUP_FIELD, COUNTER_FIELD)

DEBIT, CREDIT = "Debit", "Credit"
WARN, BLOCK = "Warn", "Block"
NATURES = (DEBIT, CREDIT)
CONTROLS = (WARN, BLOCK)

EXEMPT_FLAGS = ("in_import", "in_patch", "in_migrate", "in_install", "in_setup_wizard")
# The voucher's own list for warnings, set by a caller that collects them instead of showing them (see the module docstring).
WARNINGS_FLAG = "rahparvaz_nature_warnings"
EXEMPT_DOCTYPES = ("Period Closing Voucher",)
CACHE_KEY = "rahparvaz_nature_controls"


# --- Inheritance from the parent account ----------------------------------------------------------------------------


def _values(source):
	return {fieldname: source.get(fieldname) or None for fieldname in INHERITED_FIELDS}


def _has_fields():
	return frappe.get_meta("Account").has_field(OWN_FIELD)


def parent_nature(parent):
	if not parent:
		return dict.fromkeys(INHERITED_FIELDS)
	return _values(frappe.db.get_value("Account", parent, INHERITED_FIELDS, as_dict=True) or {})


def apply_inheritance(doc, method=None):
	"""Account ``validate``: take the parent's nature settings, or keep the account's own.

	Settings entered on the account become its own; unticking ``OWN_FIELD`` gives it its parent's again. Memorandum accounts
	never reach the General Ledger and take none.
	"""
	if not _has_fields():
		return
	if doc.get("is_memorandum"):
		doc.update(dict.fromkeys(INHERITED_FIELDS))
		doc.set(OWN_FIELD, 0)
		return
	inherited = parent_nature(doc.parent_account)
	current = _values(doc)
	previous = None if doc.is_new() else doc.get_doc_before_save()
	if previous is not None and cint(previous.get(OWN_FIELD)) and not cint(doc.get(OWN_FIELD)):
		doc.update(inherited)
		return
	if cint(doc.get(OWN_FIELD)):
		return
	before = _values(previous) if previous is not None else dict.fromkeys(INHERITED_FIELDS)
	if current != before and any(current.values()) and current != inherited:
		doc.set(OWN_FIELD, 1)
		return
	doc.update(inherited)


def propagate(doc, method=None):
	"""Account ``on_update``: accounts below a group that follow it take its nature settings."""
	clear_cache(doc)
	if not doc.is_group or doc.get("is_memorandum") or not _has_fields():
		return
	if not doc.is_new() and not any(
		doc.has_value_changed(fieldname) for fieldname in (*INHERITED_FIELDS, "parent_account")
	):
		return
	lft, rgt = frappe.db.get_value("Account", doc.name, ["lft", "rgt"])
	values = {doc.name: _values(doc)}
	changed = 0
	for row in frappe.get_all(
		"Account",
		filters={"company": doc.company, "lft": (">", lft), "rgt": ("<", rgt)},
		fields=["name", "parent_account", "is_memorandum", OWN_FIELD, *INHERITED_FIELDS],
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


def validate_settings(doc, method=None):
	"""Account ``validate``: the Tafsili group and the counter account belong to the account's company."""
	if not _has_fields() or doc.get("is_memorandum"):
		return
	group = doc.get(GROUP_FIELD)
	if group and frappe.db.get_value("Tafsili Group", group, "company") != doc.company:
		frappe.throw(
			_("Tafsili group {0} belongs to another company.").format(group), title=_("Account Nature")
		)
	counter = doc.get(COUNTER_FIELD)
	if counter:
		row = frappe.db.get_value(
			"Account", counter, ["company", "is_group", "is_memorandum", "report_type"], as_dict=True
		)
		if not row or row.company != doc.company or row.is_group or row.is_memorandum:
			frappe.throw(
				_("The nature adjustment account must be a ledger account of {0}.").format(doc.company),
				title=_("Account Nature"),
			)
		if doc.report_type and row.report_type != doc.report_type:
			frappe.throw(
				_("The nature adjustment account must belong to the same statement as the account."),
				title=_("Account Nature"),
			)
		if counter == doc.name:
			frappe.throw(
				_("An account cannot be its own nature adjustment account."), title=_("Account Nature")
			)


# --- Settings per company, cached -------------------------------------------------------------------------------------


def clear_cache(doc=None, method=None, *args):
	"""Account ``on_trash`` and ``after_rename`` (which also passes the old name, the new name and merge)."""
	company = doc.get("company") if doc is not None else None
	if company:
		frappe.cache.hdel(CACHE_KEY, company)
	else:
		frappe.cache.delete_value(CACHE_KEY)


def controlled_accounts(company):
	"""{account: (nature, control, layer number or None)} of the company's ledger accounts with a control."""

	def load():
		if not _has_fields():
			return {}
		rows = frappe.get_all(
			"Account",
			filters={
				"company": company,
				"is_group": 0,
				NATURE_FIELD: ("in", NATURES),
				CONTROL_FIELD: ("in", CONTROLS),
			},
			fields=["name", NATURE_FIELD, CONTROL_FIELD, GROUP_FIELD],
		)
		return {
			row.name: (
				row.get(NATURE_FIELD),
				row.get(CONTROL_FIELD),
				group_layer(row.name, row.get(GROUP_FIELD)),
			)
			for row in rows
		}

	return frappe.cache.hget(CACHE_KEY, company, load)


def group_layer(account, group):
	"""The account's layer that takes leaves of ``group``, or None (a group appears at most once per account)."""
	if not group:
		return None
	from rahparvaz.tafsili.layers import get_layers

	for number, layer in get_layers(account).items():
		if group in layer.targets:
			return number
	return None


# --- Balances -------------------------------------------------------------------------------------------------------


def year_bounds(fiscal_year):
	start, end = frappe.get_cached_value("Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"])
	return getdate(start), getdate(end)


def balance(account, to_date, from_date=None, layer=None, leaf=None):
	"""Debit minus credit of the account's live ledger rows up to ``to_date`` (and from ``from_date``), for one leaf when
	``layer`` and ``leaf`` are given."""
	conditions = ["account = %(account)s", "is_cancelled = 0", "posting_date <= %(to_date)s"]
	values = {"account": account, "to_date": getdate(to_date)}
	if from_date:
		conditions.append("posting_date >= %(from_date)s")
		values["from_date"] = getdate(from_date)
	if layer and leaf:
		conditions.append(f"`tafsili_{cint(layer)}` = %(leaf)s")
		values["leaf"] = leaf
	result = frappe.db.sql(
		f"select coalesce(sum(debit), 0) - coalesce(sum(credit), 0) from `tabGL Entry` where {' and '.join(conditions)}",  # nosec B608 - fixed conditions, values bound
		values,
	)
	return flt(result[0][0]) if result else 0.0


def is_contrary(nature, amount, precision=2):
	amount = flt(amount, precision)
	return (nature == DEBIT and amount < 0) or (nature == CREDIT and amount > 0)


def _precision(company):
	from frappe.model.meta import get_field_precision

	currency = frappe.get_cached_value("Company", company, "default_currency")
	return get_field_precision(frappe.get_meta("GL Entry").get_field("debit"), currency=currency) or 2


# --- The check ------------------------------------------------------------------------------------------------------


def _exempt(doc):
	return (
		doc.flags.get("from_year_end")
		or doc.doctype in EXEMPT_DOCTYPES
		or any(getattr(frappe.flags, flag, False) for flag in EXEMPT_FLAGS)
	)


def contrary_rows(doc, cancelled=False):
	"""[(account, leaf, nature, control, balance)] of the voucher's accounts whose balance is now on the wrong side."""
	company = doc.get("company")
	if not company or not frappe.get_meta(doc.doctype).is_submittable:
		return []
	controls = controlled_accounts(company)
	if not controls:
		return []
	from rahparvaz.tafsili import settings

	layer_fields = settings.layer_fieldnames()
	rows = frappe.get_all(
		"GL Entry",
		filters={
			"voucher_type": doc.doctype,
			"voucher_no": doc.name,
			"account": ("in", list(controls)),
			**({} if cancelled else {"is_cancelled": 0}),
		},
		fields=["account", "fiscal_year", *layer_fields],
	)
	precision = _precision(company)
	seen, found = set(), []
	for row in rows:
		nature, control, layer = controls[row.account]
		leaf = row.get(f"tafsili_{layer}") if layer else None
		key = (row.account, leaf, row.fiscal_year)
		if key in seen or not row.fiscal_year:
			continue
		seen.add(key)
		start, end = year_bounds(row.fiscal_year)
		from_date = (
			start
			if frappe.get_cached_value("Account", row.account, "report_type") == "Profit and Loss"
			else None
		)
		amount = balance(row.account, end, from_date, layer if leaf else None, leaf)
		if is_contrary(nature, amount, precision):
			found.append((row.account, leaf, nature, control, flt(amount, precision)))
	return found


def _message(account, leaf, nature, amount):
	side = _("credit") if amount > 0 else _("debit")
	value = frappe.format_value(abs(amount), {"fieldtype": "Currency"})
	if leaf:
		return _(
			"Account {0} for Tafsili {1} would have a {2} balance of {3}, but its nature is {4}."
		).format(frappe.bold(account), frappe.bold(leaf), side, value, _(nature).lower())
	return _("Account {0} would have a {1} balance of {2}, but its nature is {3}.").format(
		frappe.bold(account), side, value, _(nature).lower()
	)


def _collected(doc, rows):
	"""Add ``rows`` to the voucher's own warning list when its caller gave it one; True if it did."""
	warnings = doc.flags.get(WARNINGS_FLAG)
	if not isinstance(warnings, list):
		return False
	warnings.extend(
		(account, leaf, nature, amount, _message(account, leaf, nature, amount))
		for account, leaf, nature, _c, amount in rows
	)
	return True


def _warn(doc, rows):
	if rows and not _collected(doc, rows):
		frappe.msgprint(
			"<br>".join(
				_message(account, leaf, nature, amount) for account, leaf, nature, _c, amount in rows
			),
			title=_("Account Nature"),
			indicator="orange",
		)


def check_voucher(doc, method=None):
	"""``on_submit`` of every submittable document: refuse or warn when an account ends on the wrong side."""
	if _exempt(doc):
		return
	found = contrary_rows(doc)
	if not found:
		return
	blocked = [row for row in found if row[3] == BLOCK]
	if blocked:
		# A dry run still learns of the warned rows of a voucher that is refused.
		_collected(doc, [row for row in found if row[3] != BLOCK])
		frappe.throw(
			"<br>".join(
				_message(account, leaf, nature, amount) for account, leaf, nature, _c, amount in blocked
			),
			title=_("Account Nature"),
		)
	_warn(doc, found)


def warn_on_cancel(doc, method=None):
	"""``on_cancel``: a cancellation that leaves an account on the wrong side only warns."""
	if _exempt(doc):
		return
	_warn(doc, contrary_rows(doc, cancelled=True))
