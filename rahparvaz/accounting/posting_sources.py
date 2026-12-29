"""Posting sources (منابع مجاز ثبت): which parts of the system may post to an account (HK-A6, docs/posting_sources_design.md).

A company can say of an account that only the ticked sources may post to it: a bank account only from receipts, payments and
cheques, an inventory account only from stock documents. Without the restriction (the default) an account takes everything. With
the restriction and nothing ticked it takes only what is always allowed (``ALWAYS``), which suits retained earnings.

The source of most documents is their doctype. A Journal Entry is posted by many parts of the system, so its source is read from
what the part that made it leaves on it (``journal_sources``): a cheque on its rows, a reference to an asset or a payroll run, the
mark of a system-made entry. One that carries none of them was entered by hand. The marks are stored, so the check at posting and
the report on past vouchers give the same answer.

Never refused: openings and closings, exchange revaluation, entries the system makes to match payments with invoices, and imported
vouchers. The check runs once per voucher, on its ledger rows (``on_submit``), so cancelling and reposting are free.

The changer role may post outside the sources by giving a reason, as into a locked period (``register/lock.py``): "Submit with a
Reason". The reason goes to the register's trail.

Other apps name the source of their own documents in their hooks:

* ``rahparvaz_posting_doctypes = {"Loan Disbursement": "treasury"}``;
* ``rahparvaz_posting_journal_links = {"payroll_document": "payroll"}``: a Journal Entry with that field filled is from there.
"""

import frappe
from frappe import _
from frappe.utils import cint, create_batch, flt

from rahparvaz.accounting.document_kinds import ACCOUNT_CLOSING_ENTRY, CLOSING_ENTRY, OPENING_ENTRY

JOURNAL, ROW = "Journal Entry", "Journal Entry Account"

MANUAL, TREASURY, SALES, PURCHASE = "manual", "treasury", "sales", "purchase"
STOCK, ASSETS, PAYROLL, OTHER = "stock", "assets", "payroll", "other"
SOURCES = (MANUAL, TREASURY, SALES, PURCHASE, STOCK, ASSETS, PAYROLL, OTHER)
# Always allowed, so they have no tick.
SYSTEM, IMPORTED = "system", "imported"
ALWAYS = (SYSTEM, IMPORTED)
LABELS = {
	MANUAL: "Vouchers Entered by Hand",
	TREASURY: "Receipts, Payments and Cheques",
	SALES: "Sales Documents",
	PURCHASE: "Purchase Documents",
	STOCK: "Stock Documents",
	ASSETS: "Fixed Asset Documents",
	PAYROLL: "Payroll and Personnel Documents",
	OTHER: "Other Documents",
	SYSTEM: "Openings, Closings and System Entries",
	IMPORTED: "Imported Vouchers",
}

RESTRICT_FIELD = "rahparvaz_restrict_sources"
OWN_FIELD = "rahparvaz_own_sources"
SOURCE_FIELDS = {source: f"rahparvaz_from_{source}" for source in SOURCES}
INHERITED_FIELDS = (RESTRICT_FIELD, *SOURCE_FIELDS.values())

DOCTYPE_SOURCES = {
	"Payment Entry": TREASURY,
	"Invoice Discounting": TREASURY,
	"Sales Invoice": SALES,
	"POS Invoice": SALES,
	"Purchase Invoice": PURCHASE,
	"Purchase Receipt": STOCK,
	"Delivery Note": STOCK,
	"Stock Entry": STOCK,
	"Stock Reconciliation": STOCK,
	"Subcontracting Receipt": STOCK,
	"Landed Cost Voucher": STOCK,
	"Asset": ASSETS,
	"Asset Capitalization": ASSETS,
	"Asset Repair": ASSETS,
	"Expense Claim": PAYROLL,
	"Gratuity": PAYROLL,
	"Leave Encashment": PAYROLL,
	"Period Closing Voucher": SYSTEM,
}
# A Journal Entry whose rows name such a document was made from it. An invoice or an order is not here: a voucher typed by hand
# to settle one names it too.
REFERENCE_SOURCES = {
	"Asset": ASSETS,
	"Payroll Entry": PAYROLL,
	"Full and Final Statement": PAYROLL,
	"Employee Advance": PAYROLL,
	"Invoice Discounting": TREASURY,
	"Bank Transaction": TREASURY,
}
SYSTEM_TYPES = (OPENING_ENTRY, CLOSING_ENTRY, ACCOUNT_CLOSING_ENTRY)
REVALUATION = "Exchange Rate Revaluation"
REVALUATION_TYPES = (REVALUATION, "Exchange Gain Or Loss")
# The type itself says what the entry is for: spreading an invoice over its months, and the stock entry of periodic inventory.
TYPE_SOURCES = {
	"Deferred Revenue": SALES,
	"Deferred Expense": PURCHASE,
	"Periodic Accounting Entry": STOCK,
}
FINGERPRINT = "accounting_import_fingerprint"
BATCH = 5000

EXEMPT_FLAGS = ("in_import", "in_patch", "in_migrate", "in_install", "in_setup_wizard")


# --- The settings on Account ----------------------------------------------------------------------------------------


def _has_fields():
	return frappe.get_meta("Account").has_field(RESTRICT_FIELD)


def apply_inheritance(doc, method=None):
	"""Account ``validate``: the settings of the parent account, or the account's own."""
	from rahparvaz.financial_reporting.inheritance import inherit_fields

	if not _has_fields():
		return
	inherit_fields(doc, INHERITED_FIELDS, OWN_FIELD)
	if not cint(doc.get(RESTRICT_FIELD)):
		# Ticks without the restriction would mean nothing now and surprise later.
		doc.update(dict.fromkeys(SOURCE_FIELDS.values(), 0))


def propagate(doc, method=None):
	"""Account ``on_update``: the accounts below a group that follow it take its settings."""
	from rahparvaz.financial_reporting.inheritance import propagate_fields

	propagate_fields(doc, INHERITED_FIELDS, OWN_FIELD)


def allowed_sources(row):
	"""The sources ticked on an account's row, in their fixed order."""
	return [source for source in SOURCES if cint(row.get(SOURCE_FIELDS[source]))]


def restrictions(accounts):
	"""{account: its allowed sources} for the restricted ones among ``accounts``."""
	accounts = list(set(accounts))
	if not accounts or not _has_fields():
		return {}
	rows = frappe.get_all(
		"Account",
		filters={"name": ("in", accounts), RESTRICT_FIELD: 1},
		fields=["name", *SOURCE_FIELDS.values()],
	)
	return {row.name: allowed_sources(row) for row in rows}


def label(source):
	return _(LABELS[source])


def sources_text(sources):
	return "، ".join(label(source) for source in sources) or label(SYSTEM)


# --- Where a voucher comes from ---------------------------------------------------------------------------------------


def _hooked(name):
	"""{key: source} from other apps' hooks; an unknown source is a mistake in that app and is named."""
	found = {}
	for key, values in (frappe.get_hooks(name) or {}).items():
		value = values[-1] if isinstance(values, list | tuple) else values
		if value not in LABELS:
			frappe.throw(
				_("{0}: {1} is not a posting source ({2}).").format(name, value, ", ".join(LABELS)),
				title=_("Posting Sources"),
			)
		found[key] = value
	return found


def doctype_source(doctype):
	return {**DOCTYPE_SOURCES, **_hooked("rahparvaz_posting_doctypes")}.get(doctype, OTHER)


def journal_sources(names):
	"""{Journal Entry: its source}, read from what is stored on each."""
	names = sorted({name for name in names if name})
	found = {}
	for batch in create_batch(names, BATCH):
		found.update(_journal_batch(batch))
	return found


def _journal_batch(names):
	meta = frappe.get_meta(JOURNAL)
	links = {
		field: source
		for field, source in _hooked("rahparvaz_posting_journal_links").items()
		if meta.has_field(field)
	}
	optional = [field for field in (FINGERPRINT, *links) if meta.has_field(field)]
	entries = frappe.get_all(
		JOURNAL,
		filters={"name": ("in", names)},
		fields=["name", "voucher_type", "is_opening", "is_system_generated", "reversal_of", *optional],
	)
	rows = {"parent": ("in", names), "parenttype": JOURNAL}
	references = {}
	for row in frappe.get_all(
		ROW,
		filters={**rows, "reference_type": ("in", [*REFERENCE_SOURCES, REVALUATION])},
		fields=["parent", "reference_type"],
		distinct=True,
	):
		references.setdefault(row.parent, set()).add(row.reference_type)
	with_cheque = (
		set(frappe.get_all(ROW, filters={**rows, "cheque": ("is", "set")}, pluck="parent", distinct=True))
		if frappe.get_meta(ROW).has_field("cheque")
		else set()
	)
	year_end = set(frappe.get_all("Year End Step", filters={"voucher_no": ("in", names)}, pluck="voucher_no"))
	# A reversal belongs where the entry it reverses does. ERPNext doesn't reverse a reversal, so this goes one step.
	originals = journal_sources(entry.reversal_of for entry in entries)

	def source(entry):
		named = references.get(entry.name, set())
		if (
			entry.name in year_end
			or entry.voucher_type in SYSTEM_TYPES
			or entry.is_opening == "Yes"
			or cint(entry.is_system_generated)
			or (entry.voucher_type in REVALUATION_TYPES and REVALUATION in named)
		):
			return SYSTEM
		if entry.get(FINGERPRINT):
			return IMPORTED
		for field, linked in links.items():
			if entry.get(field):
				return linked
		if entry.name in with_cheque:
			return TREASURY
		if entry.reversal_of in originals:
			return originals[entry.reversal_of]
		if entry.voucher_type in TYPE_SOURCES:
			return TYPE_SOURCES[entry.voucher_type]
		candidates = {REFERENCE_SOURCES[name] for name in named if name in REFERENCE_SOURCES}
		# Rows from two different parts of the system: a person put them together.
		return candidates.pop() if len(candidates) == 1 else MANUAL

	return {entry.name: source(entry) for entry in entries}


def source_of(doc):
	"""The source of a voucher."""
	if doc.doctype != JOURNAL:
		return doctype_source(doc.doctype)
	# The year-end tool writes its own link to the voucher after posting it.
	if doc.flags.get("from_year_end"):
		return SYSTEM
	return journal_sources([doc.name]).get(doc.name, MANUAL)


# --- The check --------------------------------------------------------------------------------------------------------


def is_outside(source, allowed):
	"""Whether an account that takes only ``allowed`` refuses the source."""
	return source not in ALWAYS and source not in allowed


def refused_accounts(doc, accounts):
	"""(source, {account: its allowed sources}) for the ``accounts`` of a voucher that its source may not post to."""
	limits = restrictions(accounts)
	if not limits:
		return None, {}
	source = source_of(doc)
	return source, {
		account: allowed for account, allowed in sorted(limits.items()) if is_outside(source, allowed)
	}


def explain(source, refused):
	"""Why the voucher is refused, a line per account."""
	return [
		*(
			_("Account {0} takes postings only from: {1}.").format(account, sources_text(allowed))
			for account, allowed in refused.items()
		),
		_("This voucher counts as: {0}.").format(label(source)),
	]


def _posted_accounts(doc):
	return frappe.get_all(
		"GL Entry",
		filters={"voucher_type": doc.doctype, "voucher_no": doc.name, "is_cancelled": 0},
		pluck="account",
		distinct=True,
	)


def check_voucher(doc, method=None):
	"""``on_submit`` of every document, once its ledger rows exist: refuse it on an account that doesn't take its source, unless
	the changer gave a reason."""
	if any(getattr(frappe.flags, flag, False) for flag in EXEMPT_FLAGS) or not doc.get("company"):
		return
	source, refused = refused_accounts(doc, _posted_accounts(doc))
	if not refused:
		return
	from rahparvaz.register.status import changer_role, may_change

	reason = (frappe.flags.get("register_reason") or "").strip()
	if reason and may_change():
		_record(doc, source, refused, reason)
		return
	lines = [frappe.utils.escape_html(line) for line in explain(source, refused)]
	action = None
	if not may_change():
		lines.append(_("Only {0} can post it anyway, with a reason.").format(_(changer_role())))
	elif _is_the_open_form(doc):
		action = {
			"label": _("Submit with a Reason"),
			"client_action": "rahparvaz.register.submit_with_reason",
			"args": {"doctype": doc.doctype, "name": doc.name},
		}
	frappe.throw("<br>".join(lines), title=_("Posting Sources"), primary_action=action)


def _is_the_open_form(doc):
	"""Whether the request submits this voucher from its own form. One that another document makes, such as a cheque's step, is
	rolled back with the refusal, so there is nothing left to submit with a reason."""
	sent = frappe.form_dict.get("doc")
	if isinstance(sent, str):
		try:
			sent = frappe.parse_json(sent)
		except ValueError:
			return False
	return isinstance(sent, dict) and sent.get("doctype") == doc.doctype and str(sent.get("name")) == doc.name


def _record(doc, source, refused, reason):
	from rahparvaz.register.core import entry_of
	from rahparvaz.register.status import _trail

	line = _("posted outside the posting sources of {0} ({1}): {2}").format(
		"، ".join(refused), label(source), reason
	)
	entry = entry_of(doc.doctype, doc.name)
	if entry:
		_trail(entry.name, line)
	else:
		doc.add_comment("Info", frappe.utils.escape_html(line))


# --- Early notice on the form -------------------------------------------------------------------------------------------


@frappe.whitelist()
def draft_info(name):
	"""For a draft Journal Entry's form: why it would be refused, as lines of text, or None."""
	doc = frappe.get_doc(JOURNAL, name)
	doc.check_permission("read")
	if doc.docstatus != 0:
		return None
	accounts = [
		row.account
		for row in doc.accounts
		if row.account and (flt(row.debit_in_account_currency) or flt(row.credit_in_account_currency))
	]
	source, refused = refused_accounts(doc, accounts)
	return explain(source, refused) if refused else None
