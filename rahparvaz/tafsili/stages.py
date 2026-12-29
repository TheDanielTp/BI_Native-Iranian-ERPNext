"""Where completion runs (design 4.3): the voucher (stage A), the GL dict (stage B, in posting.py) and the GL
Entry (stage C), with the GL Entry check as the authority.

Stage A stores the completed values on the voucher's rows (with the automatic bit of every layer completion
filled), so the person sees them and a copy or an amendment recomputes them. Stage C fills what is still empty
when the GL row is made (round-off, offsetting and exchange rows, vouchers without columns, reposts) and
recomputes the automatic cells only when the GL row's keys differ from the ones they were derived from.
"""

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili import completion, refusals, settings
from rahparvaz.tafsili import layers as rules

# What a layer is derived from at the GL: the account and the row's party, cost center and project.
GL_KEY_FIELDS = ("account", "party_type", "party", "cost_center", "project")
# What a change of cost center or project on a submitted voucher can break: the row no longer agrees with its Tafsili.
ROW_CONTEXT_PROBLEMS = (
	completion.CONTRADICTION_A,
	completion.CONTRADICTION_B,
	completion.NO_USABLE_LEAF,
	completion.MANDATORY,
)


# --- Small helpers -----------------------------------------------------------------------------------


def gl_keys(entry):
	"""The keys an automatic value was derived from, as one string."""
	return "\x1f".join(str(entry.get(field) or "") for field in GL_KEY_FIELDS)


def is_repost(entry):
	"""ERPNext rebuilds ledgers without the user's input: a repost fills what it can and never refuses.

	Repost Item Valuation marks the GL rows it makes ``from_repost``. A Repost Accounting Ledger only sets a
	request-wide flag that it never clears, so after one repost in a job every later row would pass as a repost and
	never be refused; that flag counts only for a voucher a repost is working on.
	"""
	if (entry.flags.get("from_repost") if hasattr(entry, "flags") else False) or frappe.flags.get(
		"through_repost_item_valuation"
	):
		return True
	return bool(
		frappe.flags.get("through_repost_accounting_ledger")
		and _being_reposted(entry.get("voucher_type"), entry.get("voucher_no"))
	)


def _being_reposted(voucher_type, voucher_no):
	return bool(
		frappe.db.sql(
			"""select 1 from `tabRepost Accounting Ledger Items` item
			inner join `tabRepost Accounting Ledger` repost on repost.name = item.parent
			where repost.docstatus = 1 and repost.status = 'In Progress' and item.voucher_type = %s and item.voucher_no = %s
			limit 1""",
			(voucher_type, voucher_no),
		)
	)


def is_reversal(entry):
	"""A cancellation's mirror rows (also in the immutable-ledger mode, where they are ordinary rows)."""
	if cint(entry.get("is_cancelled")):
		return True
	voucher_no = entry.get("voucher_no")
	return bool(voucher_no) and entry.get("remarks") == f"On cancellation of {voucher_no}"


def store(target, values, filled, prefix=""):
	"""Write completed values (and the automatic bits) to a row, a document header or a GL Entry."""
	for number in range(1, settings.max_layers() + 1):
		column = f"{prefix}tafsili_{number}"
		if target.get(column) != values.get(number):
			target.set(column, values.get(number))
	bits = completion.auto_bits(filled)
	marker = f"{prefix}tafsili_auto"
	if target.get(marker) != bits:
		target.set(marker, bits)


# --- Stage C: the GL Entry ---------------------------------------------------------------------------------


def complete_gl_entry(doc, method=None):
	"""GL Entry ``before_validate``: fill what is empty, recompute automatic cells only when their keys changed."""
	if doc.flags.get("skip_tafsili_validation") or doc.get("_tafsili_mirror") or not doc.get("account"):
		return
	layers = rules.get_layers(doc.account)
	values = rules.row_values(doc)
	if is_reversal(doc):
		if layers and not values:
			mirror_original(doc)
		return
	if not layers and not values:
		return
	snapshot = doc.get("_tafsili_keys")
	keys_changed = snapshot is None or snapshot != gl_keys(doc)
	context = {
		"party_type": doc.get("party_type"),
		"party": doc.get("party"),
		"cost_center": doc.get("cost_center"),
		"project": doc.get("project"),
	}
	result = completion.complete_row(
		doc.company,
		doc.account,
		values,
		context,
		completion.STAGE_C,
		completion.auto_layers(doc.get("_tafsili_auto")),
		keys_changed,
	)
	if result.problem:
		if is_repost(doc):
			return  # a repost never refuses: whatever the row holds stays
		_refuse(doc, result.problem, f"{_(doc.voucher_type or '')} {doc.voucher_no or ''}: ")
	store(doc, result.values, result.filled)


def mirror_original(doc):
	"""A cancellation mirror row takes the Tafsili of the row it mirrors.

	ERPNext builds the mirror from the stored GL rows (they carry their Tafsili) for most vouchers, but a Payment
	Entry or a Journal Entry rebuilds the ledger from the document, whose rows hold only what the person typed: a
	derived Tafsili would be missing and the reversal would not cancel the original per Tafsili account.
	"""
	rows = frappe.db.sql(
		"""select debit, credit, {columns} from `tabGL Entry`
		where voucher_type = %(voucher_type)s and voucher_no = %(voucher_no)s and account = %(account)s
			and ifnull(party_type, '') = %(party_type)s and ifnull(party, '') = %(party)s
			and ifnull(cost_center, '') = %(cost_center)s and ifnull(project, '') = %(project)s
			and ifnull(remarks, '') != %(mirror_remark)s""".format(
			columns=", ".join(f"`{column}`" for column in settings.layer_fieldnames())
		),
		{
			"voucher_type": doc.voucher_type,
			"voucher_no": doc.voucher_no,
			"account": doc.account,
			"party_type": doc.get("party_type") or "",
			"party": doc.get("party") or "",
			"cost_center": doc.get("cost_center") or "",
			"project": doc.get("project") or "",
			"mirror_remark": f"On cancellation of {doc.voucher_no}",
		},
		as_dict=True,
	)
	if not rows:
		return
	exact = [
		row for row in rows if flt_eq(row.debit, doc.get("credit")) and flt_eq(row.credit, doc.get("debit"))
	]
	candidates = exact or rows
	shapes = {tuple(row.get(column) or None for column in settings.layer_fieldnames()) for row in candidates}
	if len(shapes) != 1:
		return  # the rows with these keys disagree and none matches the amounts: leave it alone
	for column, value in zip(settings.layer_fieldnames(), shapes.pop(), strict=False):
		doc.set(column, value)


def flt_eq(left, right):
	return abs((left or 0) - (right or 0)) < 0.005


def _refuse(doc, problem, prefix=""):
	refusals.refuse(
		f"{prefix}{problem.message}",
		company=doc.get("company"),
		voucher_type=doc.get("voucher_type"),
		voucher_no=doc.get("voucher_no"),
		account=doc.get("account"),
		layer=problem.layer,
		code=problem.code,
	)


def validate_gl_entry(doc, method=None):
	"""GL Entry ``validate``: the authority. Mirror rows, year-end rows and ERPNext's own reposts are not re-checked."""
	if (
		is_reversal(doc)
		or is_repost(doc)
		or doc.flags.get("skip_tafsili_validation")
		or doc.get("_tafsili_mirror")
	):
		return
	layers = rules.get_layers(doc.account)
	values = rules.row_values(doc)
	if not layers and not values:
		return
	problem = rules.check_values(doc.company, doc.account, values, layers)
	if problem:
		message = f"{_(doc.voucher_type or '')} {doc.voucher_no or ''}: {problem}"
		refusals.refuse(
			message,
			company=doc.company,
			voucher_type=doc.voucher_type,
			voucher_no=doc.voucher_no,
			account=doc.account,
			code="check",
		)


# --- Stage A: the voucher ----------------------------------------------------------------------------------


class PostingRow:
	"""A voucher row (or an invoice header) that posts to one account with Tafsili values."""

	def __init__(self, label, account, target, context, prefix="", previous=None):
		self.label, self.account, self.target, self.context, self.prefix = (
			label,
			account,
			target,
			context,
			prefix,
		)
		self.previous = previous  # the same row as last saved, if it was saved before

	def has_columns(self):
		return (
			bool(self.target.meta.has_field(f"{self.prefix}tafsili_1"))
			if hasattr(self.target, "meta")
			else False
		)

	def values(self):
		return rules.row_values(_Prefixed(self.target, self.prefix))

	@property
	def auto(self):
		"""The layers whose value completion filled earlier. A cell edited since it was saved is typed."""
		bits = completion.auto_layers(self.target.get(f"{self.prefix}tafsili_auto"))
		if self.previous is None:
			return bits
		return frozenset(
			number
			for number in bits
			if (self.target.get(f"{self.prefix}tafsili_{number}") or None)
			== (self.previous.get(f"{self.prefix}tafsili_{number}") or None)
		)

	def store(self, values, filled):
		store(self.target, values, filled, self.prefix)


class _Prefixed:
	"""A row read through a column prefix: ``tafsili_<n>`` is ``<prefix>tafsili_<n>``."""

	def __init__(self, target, prefix):
		self.target, self.prefix = target, prefix

	def get(self, fieldname):
		return self.target.get(f"{self.prefix}{fieldname}")


def _previous(doc, table, row):
	"""The row as it was last saved (None for a new row or a new document)."""
	before = doc.get_doc_before_save() if not doc.is_new() else None
	if before is None:
		return None
	if table is None:
		return before
	return next((old for old in before.get(table) or [] if old.name == row.name), None)


def _with_cheque(context, cheque):
	"""A row that names a cheque also carries the cheque as a master, and the cheque's person when the row has none (a
	notes account takes no party row, but its person layer can still follow the cheque)."""
	if not cheque:
		return context
	out = {**context, "cheque": cheque}
	if not out.get("party"):
		values = frappe.db.get_value("Cheque", cheque, ["party_type", "party"], as_dict=True)
		if values:
			out["party_type"], out["party"] = values.party_type, values.party
	return out


def voucher_rows(doc):
	"""The PostingRows of a voucher, by doctype. Rows without Tafsili columns are left out by the caller."""
	if doc.doctype == "Journal Entry":
		for row in doc.get("accounts") or []:
			yield PostingRow(
				_("Row {0}").format(row.idx),
				row.account,
				row,
				_with_cheque(
					{
						"party_type": row.get("party_type"),
						"party": row.get("party"),
						"cost_center": row.get("cost_center"),
						"project": row.get("project"),
						"bank_account": row.get("bank_account"),
					},
					row.get("cheque"),
				),
				previous=_previous(doc, "accounts", row),
			)
		for row in doc.get("memorandum_accounts") or []:
			yield PostingRow(
				_("Memorandum row {0}").format(row.idx),
				row.account,
				row,
				{},
				previous=_previous(doc, "memorandum_accounts", row),
			)
	elif doc.doctype == "Sales Invoice":
		yield PostingRow(
			_("Receivable"),
			doc.get("debit_to"),
			doc,
			{
				"party_type": "Customer",
				"party": doc.get("customer"),
				"cost_center": doc.get("cost_center"),
				"project": doc.get("project"),
			},
			"receivable_",
			_previous(doc, None, doc),
		)
		for row in doc.get("items") or []:
			deferred = row.get("enable_deferred_revenue") and not doc.get("is_return")
			yield PostingRow(
				_("Item row {0}").format(row.idx),
				row.get("deferred_revenue_account") if deferred else row.get("income_account"),
				row,
				{"cost_center": row.get("cost_center"), "project": row.get("project") or doc.get("project")},
				previous=_previous(doc, "items", row),
			)
		for row in doc.get("taxes") or []:
			yield PostingRow(
				_("Tax row {0}").format(row.idx),
				row.get("account_head"),
				row,
				{"cost_center": row.get("cost_center"), "project": doc.get("project")},
				previous=_previous(doc, "taxes", row),
			)
	elif doc.doctype == "Purchase Invoice":
		yield PostingRow(
			_("Payable"),
			doc.get("credit_to"),
			doc,
			{
				"party_type": "Supplier",
				"party": doc.get("supplier"),
				"cost_center": doc.get("cost_center"),
				"project": doc.get("project"),
			},
			"payable_",
			_previous(doc, None, doc),
		)
		for row in doc.get("items") or []:
			yield PostingRow(
				_("Item row {0}").format(row.idx),
				row.get("expense_account"),
				row,
				{"cost_center": row.get("cost_center"), "project": row.get("project") or doc.get("project")},
				previous=_previous(doc, "items", row),
			)
		for row in doc.get("taxes") or []:
			yield PostingRow(
				_("Tax row {0}").format(row.idx),
				row.get("account_head"),
				row,
				{"cost_center": row.get("cost_center"), "project": doc.get("project")},
				previous=_previous(doc, "taxes", row),
			)
	elif doc.doctype == "Payment Entry":
		party_account = payment_party_account(doc)
		for prefix, field, label in (
			("paid_from_", "paid_from", _("Paid From")),
			("paid_to_", "paid_to", _("Paid To")),
		):
			account = doc.get(field)
			common = {"cost_center": doc.get("cost_center"), "project": doc.get("project")}
			if account and account == party_account:
				context = {**common, "party_type": doc.get("party_type"), "party": doc.get("party")}
			else:
				context = {**common, "bank_account": doc.get("bank_account")}
			yield PostingRow(
				label,
				account,
				doc,
				_with_cheque(context, doc.get("cheque")),
				prefix,
				_previous(doc, None, doc),
			)
		for row in doc.get("deductions") or []:
			yield PostingRow(
				_("Deduction row {0}").format(row.idx),
				row.get("account"),
				row,
				{"cost_center": row.get("cost_center"), "project": doc.get("project")},
				previous=_previous(doc, "deductions", row),
			)
		for row in doc.get("taxes") or []:
			yield PostingRow(
				_("Tax row {0}").format(row.idx),
				row.get("account_head"),
				row,
				{"cost_center": row.get("cost_center"), "project": doc.get("project")},
				previous=_previous(doc, "taxes", row),
			)


def payment_party_account(doc):
	"""The side of a payment that is the party's account (the receivable or payable), None for an internal transfer."""
	if doc.get("party_account"):
		return doc.party_account
	if doc.get("payment_type") == "Receive":
		return doc.get("paid_from")
	if doc.get("payment_type") == "Pay":
		return doc.get("paid_to")
	return None


def complete_voucher(doc, method=None):
	"""Stage A: complete every posting row of a voucher and store the result on it.

	A year-end entry's rows that repeat a ledger tuple (``flags.tafsili_mirror_rows``, by row idx) are left exactly as they
	are; its balancing row is completed like any other.
	"""
	mirrored = doc.flags.get("tafsili_mirror_rows") or ()
	for posting in voucher_rows(doc):
		if not posting.account or not posting.has_columns():
			continue
		if mirrored and posting.target.get("idx") in mirrored:
			continue
		layers = rules.get_layers(posting.account)
		explicit = posting.values()
		if not layers and not explicit:
			posting.store({}, [])
			continue
		result = completion.complete_row(
			doc.company,
			posting.account,
			explicit,
			_stage_a_context(doc, posting),
			completion.STAGE_A,
			posting.auto,
		)
		if result.problem:
			refusals.refuse(
				f"{posting.label}: {result.problem.message}",
				company=doc.company,
				voucher_type=doc.doctype,
				voucher_no=doc.name,
				account=posting.account,
				layer=result.problem.layer,
				code=result.problem.code,
			)
		posting.store(result.values, result.filled)


def _row_signature(posting):
	"""What a row's automatic Tafsili is derived from: its account and its context (party, cost center, project...)."""
	return posting.account, tuple(sorted((key, value or None) for key, value in posting.context.items()))


def _stage_a_context(doc, posting):
	"""The row's context, marked when a Cost Center Allocation splits the row later: stage C then derives each part."""
	context = dict(posting.context)
	cost_center = context.get("cost_center")
	if cost_center and completion.has_active_allocation(doc.company, doc.get("posting_date"), cost_center):
		context["will_split"] = True
	return context


def _columns(prefix):
	return [f"{prefix}tafsili_{number}" for number in range(1, settings.max_layers() + 1)] + [
		f"{prefix}tafsili_auto"
	]


def complete_after_submit(doc, method=None):
	"""``before_update_after_submit`` of a Journal Entry, a Sales or Purchase Invoice and a Payment Entry.

	ERPNext lets a submitted voucher change a row's cost center or project (an invoice item also its income or expense
	account) and then reposts the ledger from the rows' stored Tafsili. A row whose account or context changed gets its
	automatic cells recomputed, and a typed cell it now contradicts is refused. Every other row is left alone, so a
	save that changes nothing of the kind (payment reconciliation, a title) never fails on history that today's rules
	would not accept. A row moved to another account keeps no leaf the new account does not take: it described the
	account the row left.
	"""
	before = doc.get_doc_before_save()
	if before is None:
		return
	previous = {(p.target.doctype, p.target.name, p.prefix): _row_signature(p) for p in voucher_rows(before)}
	for posting in voucher_rows(doc):
		key = (posting.target.doctype, posting.target.name, posting.prefix)
		if (
			not posting.account
			or key not in previous
			or previous[key] == _row_signature(posting)
			or not posting.has_columns()
		):
			continue
		moved = previous[key][0] != posting.account
		if not rules.get_layers(posting.account):
			if moved:
				_store_after_submit(posting, {}, [])
			continue
		result = _complete_after_submit(doc, posting, moved)
		if result.problem and result.problem.code not in ROW_CONTEXT_PROBLEMS:
			continue  # history that today's rules would not accept is not this edit's business
		if result.problem:
			refusals.refuse(
				f"{posting.label}: {result.problem.message}",
				company=doc.company,
				voucher_type=doc.doctype,
				voucher_no=doc.name,
				account=posting.account,
				layer=result.problem.layer,
				code=result.problem.code,
			)
		_store_after_submit(posting, result.values, result.filled)


def _complete_after_submit(doc, posting, moved):
	"""The recomputed cells. A row moved to another account loses the typed leaves the new account does not take."""
	values = posting.values()
	while True:
		result = completion.complete_row(
			doc.company,
			posting.account,
			dict(values),
			_stage_a_context(doc, posting),
			completion.STAGE_A,
			posting.auto,
		)
		problem = result.problem
		stale = moved and problem and problem.code in (completion.NOT_ALLOWED, completion.NO_LAYER)
		if not stale or not values.pop(problem.layer, None):
			return result


def _store_after_submit(posting, values, filled):
	"""Write the cells of a submitted row to the row and straight to the database.

	The columns are not editable after submit. Writing them to both keeps Frappe's update-after-submit check, which
	compares with the database, satisfied; a change typed by hand still fails that check, by design.
	"""
	columns = _columns(posting.prefix)
	old = {column: posting.target.get(column) for column in columns}
	posting.store(values, filled)
	changed = {
		column: posting.target.get(column)
		for column in columns
		if (posting.target.get(column) or None) != (old[column] or None)
	}
	if changed:
		frappe.db.set_value(posting.target.doctype, posting.target.name, changed, update_modified=False)
