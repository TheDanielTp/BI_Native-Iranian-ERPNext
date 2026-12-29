"""Correcting the Tafsili of posted vouchers (design 7): replace, merge, move.

ERPNext offers only cancel-and-amend, which an accounting office will not do to a year of vouchers to fix a wrong person.
A Tafsili Correction document lists the postings it will change (the preview), checks them, and on submit changes the
Tafsili cell of each ledger row and of the voucher row it came from, in one transaction. Amounts are never touched. The
document keeps the old and the new value of every line and a tie-out (per account, layer and Tafsili account, before and
after), so cancelling it restores everything, and nothing is left to trust.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from rahparvaz.tafsili import completion, settings
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.leaves import leaf_text

MAX_LINES = 5000
GL, MEMORANDUM = "GL Entry", "Memorandum Ledger Entry"

JOURNAL = "Journal Entry"


# --- The scope ---------------------------------------------------------------------------------------------------------


def correction_role():
	"""The role that may submit (apply) a correction; Accounts Manager unless the company chose another."""
	return frappe.db.get_single_value("Tafsili Settings", "correction_role") or "Accounts Manager"


def check_header(doc):
	"""The rules of the correction as a whole (before any posting is looked at)."""
	if doc.from_leaf == doc.to_leaf:
		frappe.throw(_("The two Tafsili accounts must be different."))
	source = frappe.db.get_value("Tafsili Leaf", doc.from_leaf, ["company", "tafsili_group"], as_dict=True)
	target = frappe.db.get_value(
		"Tafsili Leaf", doc.to_leaf, ["company", "tafsili_group", "disabled"], as_dict=True
	)
	if not source or not target:
		frappe.throw(_("Tafsili account does not exist."))
	if source.company != doc.company or target.company != doc.company:
		frappe.throw(_("Both Tafsili accounts must belong to company {0}.").format(doc.company))
	if doc.correction_type == "Merge" and source.tafsili_group != target.tafsili_group:
		frappe.throw(
			_("A merge joins two accounts of the same group; use Move for an account of another group.")
		)
	if doc.correction_type == "Move" and source.tafsili_group == target.tafsili_group:
		frappe.throw(
			_("A move is for an account that sits in the wrong group; use Replace or Merge inside one group.")
		)
	if cint(doc.layer) < 0 or cint(doc.layer) > settings.max_layers():
		frappe.throw(
			_("Tafsili layers are numbered 1 to {0}; 0 means every layer.").format(settings.max_layers())
		)
	from erpnext.accounts.utils import is_immutable_ledger_enabled

	if is_immutable_ledger_enabled():
		frappe.throw(
			_(
				"The immutable ledger is on: a Tafsili Correction would have to post reversing rows, which is not supported yet."
			)
		)


def layer_numbers(doc):
	return [cint(doc.layer)] if cint(doc.layer) else list(range(1, settings.max_layers() + 1))


def candidate_rows(doc):
	"""The ledger rows (GL and memorandum) the scope selects: [{ledger, name, voucher_type, ... layer}]."""
	accounts = [row.account for row in doc.get("accounts") or []]
	rows = []
	for ledger in (GL, MEMORANDUM):
		for layer in layer_numbers(doc):
			column = f"tafsili_{layer}"
			if not frappe.db.has_column(ledger, column):
				continue
			conditions, values = (
				["company = %(company)s", "is_cancelled = 0", f"`{column}` = %(leaf)s"],
				{
					"company": doc.company,
					"leaf": doc.from_leaf,
				},
			)
			if doc.from_date:
				conditions.append("posting_date >= %(from_date)s")
				values["from_date"] = doc.from_date
			if doc.to_date:
				conditions.append("posting_date <= %(to_date)s")
				values["to_date"] = doc.to_date
			if doc.voucher_type:
				conditions.append("voucher_type = %(voucher_type)s")
				values["voucher_type"] = doc.voucher_type
			if accounts:
				conditions.append("account in %(accounts)s")
				values["accounts"] = tuple(accounts)
			party = ", party_type, party" if ledger == GL else ", null as party_type, null as party"
			for row in frappe.db.sql(
				f"""select name, voucher_type, voucher_no, voucher_detail_no, posting_date, account, debit, credit{party}
				from `tab{ledger}` where {" and ".join(conditions)} order by posting_date, voucher_no, name
				limit {MAX_LINES + 1}""",  # nosec B608 - column names are fixed, values bound
				values,
				as_dict=True,
			):
				rows.append({**row, "ledger": ledger, "layer": layer})
	return rows


def build_lines(doc):
	"""Replace the preview of a draft correction: one line per posting in scope, each checked."""
	check_header(doc)
	rows = candidate_rows(doc)
	if len(rows) > MAX_LINES:
		frappe.throw(
			_(
				"More than {0} postings match: narrow the dates, the accounts or the voucher type, and correct in several documents."
			).format(MAX_LINES)
		)
	doc.set("lines", [])
	for row in rows:
		line = doc.append(
			"lines",
			{
				"apply": 1,
				"ledger": row["ledger"],
				"voucher_type": row["voucher_type"],
				"voucher_no": row["voucher_no"],
				"posting_date": row["posting_date"],
				"account": row["account"],
				"layer": row["layer"],
				"old_leaf": doc.from_leaf,
				"new_leaf": doc.to_leaf,
				"debit": flt(row["debit"]),
				"credit": flt(row["credit"]),
				"ledger_row": row["name"],
				"voucher_detail_no": row["voucher_detail_no"],
			},
		)
		line.problem = problem_of(doc, line)
		line.note = party_note(doc, line, row)
	doc.line_count = len(doc.lines)
	doc.blocked_count = sum(1 for line in doc.lines if line.problem)
	doc.tie_out = json.dumps({"before": tie_out(doc.lines, "old"), "after": None})
	return doc


# --- Checking a line -------------------------------------------------------------------------------------------------------


def problem_of(doc, line):
	"""Why a line cannot be corrected, or None."""
	layers = rules.get_layers(line.account)
	layer = layers.get(cint(line.layer))
	target = rules.leaf_identity(doc.to_leaf)
	if not target or target.company != doc.company:
		return _("The new Tafsili account belongs to another company.")
	if target.group_disabled or target.disabled:
		return _("The new Tafsili account is disabled.")
	if not layer:
		return _("Account {0} has no Tafsili layer {1}.").format(line.account, line.layer)
	if not allowed_after(doc, layer, target.tafsili_group):
		return _("Layer {0} of account {1} does not accept the new Tafsili account.").format(
			line.layer, line.account
		)
	return period_problem(doc.company, line.posting_date) or register_problem(
		line.voucher_type, line.voucher_no
	)


def register_problem(voucher_type, voucher_no):
	"""A reviewed voucher waits until its review is taken back, a permanent one changes only through the changer role, a final
	one not at all."""
	from rahparvaz.register import status

	return status.correction_problem(voucher_type, voucher_no)


def refuse_locked_vouchers(doc):
	"""Reversing a correction changes its vouchers as applying it did: the register is asked about each of them again."""
	problems = {
		problem
		for voucher in {(line.voucher_type, line.voucher_no) for line in included(doc)}
		if (problem := register_problem(*voucher))
	}
	if problems:
		frappe.throw("<br>".join(sorted(problems)))


def note_reversal(doc):
	"""The register's trail of each voucher says that the correction was reversed, as it says that it was made."""
	from rahparvaz.register import status

	for voucher_type, voucher_no in {(line.voucher_type, line.voucher_no) for line in included(doc)}:
		status.note_correction(
			voucher_type, voucher_no, _("Tafsili correction {0} reversed").format(doc.name)
		)


def allowed_after(doc, layer, target_group):
	"""Whether the layer accepts the new leaf. For a merge the leaf lists are brought along, so an Only Selected list that
	names the old leaf will name the new one."""
	if layer.allows(target_group, doc.to_leaf):
		return True
	target = layer.targets.get(target_group)
	return bool(
		doc.correction_type == "Merge"
		and target
		and target.scope == rules.ONLY
		and doc.from_leaf in target.leaves
	)


def period_problem(company, posting_date):
	"""A posting date in a frozen or closed period cannot be corrected."""
	from erpnext.accounts.general_ledger import check_freezing_date, validate_against_pcv

	try:
		check_freezing_date(posting_date, company)
		validate_against_pcv(False, posting_date, company)
	except frappe.ValidationError as error:
		return str(error)
	except Exception as error:  # ERPNext raises its own types for a closed period
		return str(error)
	return None


def party_note(doc, line, row):
	"""Say when the new account is not the one the posting's party is connected to (shown, never blocking)."""
	if not row.get("party") or not row.get("party_type"):
		return None
	group = frappe.db.get_value("Tafsili Leaf", doc.to_leaf, "tafsili_group")
	expected = frappe.db.get_value(
		"Tafsili Leaf Reference",
		{
			"tafsili_group": group,
			"reference_doctype": row["party_type"],
			"reference_name": row["party"],
			"parenttype": "Tafsili Leaf",
		},
		"parent",
	)
	if expected and expected != doc.to_leaf:
		return _("{0} {1} is connected to Tafsili account {2}, not to the new one.").format(
			_(row["party_type"]), row["party"], leaf_text(expected)
		)
	return None


# --- Tie-out -----------------------------------------------------------------------------------------------------------------


def tie_out(lines, which):
	"""{"account|layer|leaf": [debit, credit]} over the included lines with the old or the new leaf."""
	result = {}
	for line in lines:
		if not cint(line.apply):
			continue
		leaf = line.old_leaf if which == "old" else line.new_leaf
		key = f"{line.account}|{line.layer}|{leaf}"
		debit, credit = result.get(key, [0.0, 0.0])
		result[key] = [round(debit + flt(line.debit), 6), round(credit + flt(line.credit), 6)]
	return result


def ledger_totals(lines):
	"""The ledger's own figures for the lines' rows right now: {"account|layer|leaf": [debit, credit]} and the amounts."""
	result, amounts = {}, [0.0, 0.0]
	for ledger in (GL, MEMORANDUM):
		by_layer = {}
		for line in lines:
			if cint(line.apply) and line.ledger == ledger:
				by_layer.setdefault(cint(line.layer), []).append(line.ledger_row)
		for layer, names in by_layer.items():
			column = f"tafsili_{layer}"
			for account, leaf, debit, credit in frappe.db.sql(
				f"select account, `{column}`, sum(debit), sum(credit) from `tab{ledger}` where name in %s group by account, `{column}`",  # nosec B608
				(tuple(names),),
			):
				key = f"{account}|{layer}|{leaf}"
				old = result.get(key, [0.0, 0.0])
				result[key] = [round(old[0] + flt(debit), 6), round(old[1] + flt(credit), 6)]
				amounts[0] += flt(debit)
				amounts[1] += flt(credit)
	return result, [round(amounts[0], 6), round(amounts[1], 6)]


# --- Applying and reversing --------------------------------------------------------------------------------------------------


def included(doc):
	return [line for line in doc.get("lines") or [] if cint(line.apply)]


def before_submit(doc):
	"""Who may apply, and a last look at every included line against the ledger as it is now."""
	if correction_role() not in frappe.get_roles():
		frappe.throw(
			_("Only users with the role {0} can apply a Tafsili Correction.").format(correction_role())
		)
	check_header(doc)
	lines = included(doc)
	if not lines:
		frappe.throw(_("Preview the postings and keep at least one line before submitting."))
	blocked = [line for line in lines if problem_of(doc, line)]
	if blocked:
		frappe.throw(
			_(
				"{0} included postings cannot be corrected (see the Problem column): untick them or fix the cause."
			).format(len(blocked))
		)
	for line in lines:
		column = f"tafsili_{cint(line.layer)}"
		current = frappe.db.get_value(line.ledger, line.ledger_row, [column, "is_cancelled"], as_dict=True)
		if not current or current.is_cancelled or current.get(column) != line.old_leaf:
			frappe.throw(
				_("Row {0}: the ledger row {1} no longer carries Tafsili account {2}; preview again.").format(
					line.idx, line.ledger_row, leaf_text(line.old_leaf)
				)
			)


def apply(doc):
	"""Change the Tafsili of every included line (ledger row, voucher row), prove the totals did not move, keep the state."""
	lines = included(doc)
	before_figures, before_amounts = ledger_totals(lines)
	vouchers = {}
	for line in lines:
		column = f"tafsili_{cint(line.layer)}"
		frappe.db.sql(
			f"update `tab{line.ledger}` set `{column}` = %s where name = %s and `{column}` = %s",
			(line.new_leaf, line.ledger_row, line.old_leaf),
		)  # nosec B608
		vouchers.setdefault((line.voucher_type, line.voucher_no), []).append(line)
	recorded = []
	for (voucher_type, voucher_no), voucher_lines in vouchers.items():
		changes = _change_voucher(doc, voucher_type, voucher_no, voucher_lines)
		recorded.extend(changes)
		for line in voucher_lines:
			line.db_set("voucher_rows_changed", len(changes), update_modified=False)
		frappe.clear_document_cache(voucher_type, voucher_no)
	# Exactly which voucher rows changed, so the reversal puts back those rows and no others.
	doc.db_set("voucher_state", json.dumps(recorded), update_modified=False)
	state = {}
	if doc.correction_type == "Merge":
		state = merge_leaves(doc)
	doc.db_set("merge_state", json.dumps(state), update_modified=False)
	after_figures, after_amounts = ledger_totals(lines)
	# Proof: amounts untouched, and every figure that left the old account arrived in the new one.
	if after_amounts != before_amounts:
		frappe.throw(_("The amounts of the corrected rows changed: the correction was stopped."))
	expected = {}
	for key, (debit, credit) in before_figures.items():
		account, layer, _leaf = key.split("|")
		target = f"{account}|{layer}|{doc.to_leaf}"
		old = expected.get(target, [0.0, 0.0])
		expected[target] = [round(old[0] + debit, 6), round(old[1] + credit, 6)]
	if {key: value for key, value in after_figures.items()} != expected:
		frappe.throw(_("The ledger does not match what the correction promised: it was stopped."))
	doc.db_set(
		"tie_out", json.dumps({"before": before_figures, "after": after_figures}), update_modified=False
	)
	from rahparvaz.register import status

	for key in vouchers:
		_comment(
			doc,
			key[0],
			key[1],
			_("Tafsili account {0} replaced by {1} (correction {2}: {3})").format(
				leaf_text(doc.from_leaf), leaf_text(doc.to_leaf), doc.name, doc.reason
			),
		)
		status.note_correction(key[0], key[1], _("Tafsili correction {0}: {1}").format(doc.name, doc.reason))
	rules.clear_cache()


def reverse(doc):
	"""Cancelling a correction puts back exactly what it changed.

	Each ledger row is the one the correction changed or, after ERPNext reposted the voucher (which rebuilds its rows
	under new names), the live row it became: same voucher, account, voucher row and amount, still carrying the new
	account. The voucher rows are the ones the correction recorded. The reversal is refused when a row has been changed
	again since, or when the voucher was cancelled (its rows, and their mirror, would keep the new account).
	"""
	lines = included(doc)
	targets = _live_rows(lines)
	recorded = json.loads(doc.get("voucher_state") or "[]")
	for change in recorded:
		current = frappe.db.get_value(change["doctype"], change["name"], change["column"])
		if current != change["new"]:
			frappe.throw(
				_(
					"{0} {1} of {2} now carries {3}, not {4}; the correction cannot be reversed without undoing a later change first."
				).format(
					_(change["doctype"]),
					change["name"],
					change["parent"],
					leaf_text(current) if current else _("(none)"),
					leaf_text(change["new"]),
				)
			)
	vouchers = {}
	for line in lines:
		column = f"tafsili_{cint(line.layer)}"
		frappe.db.sql(
			f"update `tab{line.ledger}` set `{column}` = %s where name = %s and `{column}` = %s",
			(line.old_leaf, targets[line.name], line.new_leaf),
		)  # nosec B608
		vouchers.setdefault((line.voucher_type, line.voucher_no), []).append(line)
	for change in recorded:
		marker = f", `{change['marker']}` = %(marker_old)s" if change.get("marker") else ""
		frappe.db.sql(
			f"update `tab{change['doctype']}` set `{change['column']}` = %(old)s{marker} where name = %(name)s",  # nosec B608
			change,
		)
	for voucher_type, voucher_no in vouchers:
		frappe.clear_document_cache(voucher_type, voucher_no)
		_comment(
			doc,
			voucher_type,
			voucher_no,
			_("Correction {0} reversed: Tafsili account {1} restored").format(
				doc.name, leaf_text(doc.from_leaf)
			),
		)
	if doc.correction_type == "Merge" and doc.merge_state:
		unmerge_leaves(doc, json.loads(doc.merge_state))
	rules.clear_cache()


def _live_rows(lines):
	"""{line name: the live ledger row the line's change is on now}, or a refusal naming the line."""
	claimed, targets = set(), {}
	for line in lines:
		column = f"tafsili_{cint(line.layer)}"
		row = frappe.db.get_value(line.ledger, line.ledger_row, [column, "is_cancelled"], as_dict=True)
		if row and not row.is_cancelled and row.get(column) == line.new_leaf:
			name = line.ledger_row
		else:
			# Reposted: the same voucher row, account and amount, live, still carrying the new account.
			candidates = frappe.db.sql(
				f"""select name, debit, credit from `tab{line.ledger}`
				where voucher_type = %s and voucher_no = %s and account = %s and ifnull(voucher_detail_no, '') = %s
				and `{column}` = %s and is_cancelled = 0 order by creation, name""",  # nosec B608
				(
					line.voucher_type,
					line.voucher_no,
					line.account,
					line.get("voucher_detail_no") or "",
					line.new_leaf,
				),
				as_dict=True,
			)
			name = next(
				(
					candidate.name
					for candidate in candidates
					if candidate.name not in claimed
					and abs(flt(candidate.debit) - flt(line.debit)) < 0.005
					and abs(flt(candidate.credit) - flt(line.credit)) < 0.005
				),
				None,
			)
		if not name:
			frappe.throw(
				_(
					"Row {0}: no live ledger row of {1} {2} carries {3} any more (changed again, or the voucher was cancelled); the correction cannot be reversed without undoing that first."
				).format(line.idx, _(line.voucher_type), line.voucher_no, leaf_text(line.new_leaf))
			)
		claimed.add(name)
		targets[line.name] = name
	return targets


def _comment(doc, voucher_type, voucher_no, text):
	if frappe.db.exists(voucher_type, voucher_no):
		frappe.get_doc(
			{
				"doctype": "Comment",
				"comment_type": "Info",
				"reference_doctype": voucher_type,
				"reference_name": voucher_no,
				"content": text,
			}
		).insert(ignore_permissions=True)


def _change_voucher(doc, voucher_type, voucher_no, lines):
	"""Bring the voucher's own rows in line with the ledger rows just changed (so a repost reproduces the correction).

	Only done when no ledger row of that account in the voucher keeps the old account, so the voucher rows and the ledger
	cannot disagree; otherwise the ledger rows are corrected alone and the voucher keeps what was typed. Returns the voucher
	rows changed, each with what it held before, for the reversal.
	"""
	old, new = doc.from_leaf, doc.to_leaf
	changed = []
	for account, layer in {(line.account, cint(line.layer)) for line in lines}:
		column = f"tafsili_{layer}"
		bit = 1 << (layer - 1)
		if any(
			frappe.db.exists(
				ledger,
				{
					"voucher_type": voucher_type,
					"voucher_no": voucher_no,
					"account": account,
					column: old,
					"is_cancelled": 0,
				},
			)
			for ledger in (GL, MEMORANDUM)
		):
			continue  # a ledger row of this account in this voucher keeps the old account: the voucher rows stay as typed
		if voucher_type == JOURNAL:
			changed += _update_rows(
				"Journal Entry Account", voucher_no, "account", account, column, old, new, bit
			)
			changed += _update_rows(
				"Journal Entry Memorandum Account", voucher_no, "account", account, column, old, new, bit
			)
		elif voucher_type == "Sales Invoice":
			if frappe.db.get_value(voucher_type, voucher_no, "debit_to") == account:
				changed += _update_header(
					voucher_type, voucher_no, f"receivable_{column}", "receivable_tafsili_auto", old, new, bit
				)
			changed += _update_rows(
				"Sales Invoice Item", voucher_no, "income_account", account, column, old, new, bit
			)
			changed += _update_rows(
				"Sales Invoice Item", voucher_no, "deferred_revenue_account", account, column, old, new, bit
			)
			changed += _update_rows(
				"Sales Taxes and Charges", voucher_no, "account_head", account, column, old, new, bit
			)
		elif voucher_type == "Purchase Invoice":
			if frappe.db.get_value(voucher_type, voucher_no, "credit_to") == account:
				changed += _update_header(
					voucher_type, voucher_no, f"payable_{column}", "payable_tafsili_auto", old, new, bit
				)
			changed += _update_rows(
				"Purchase Invoice Item", voucher_no, "expense_account", account, column, old, new, bit
			)
			changed += _update_rows(
				"Purchase Taxes and Charges", voucher_no, "account_head", account, column, old, new, bit
			)
		elif voucher_type == "Payment Entry":
			sides = (
				frappe.db.get_value(voucher_type, voucher_no, ["paid_from", "paid_to"], as_dict=True) or {}
			)
			for prefix, field in (("paid_from_", "paid_from"), ("paid_to_", "paid_to")):
				if sides.get(field) == account:
					changed += _update_header(
						voucher_type, voucher_no, f"{prefix}{column}", f"{prefix}tafsili_auto", old, new, bit
					)
			changed += _update_rows(
				"Payment Entry Deduction", voucher_no, "account", account, column, old, new, bit
			)
			changed += _update_rows(
				"Advance Taxes and Charges", voucher_no, "account_head", account, column, old, new, bit
			)
	return changed


def _update_rows(table, parent, account_field, account, column, old, new, bit):
	"""Change the voucher's child rows of the account that carry ``old``; returns them, with what they held before."""
	if not frappe.db.has_column(table, column) or not frappe.db.has_column(table, account_field):
		return []
	marker = "tafsili_auto" if frappe.db.has_column(table, "tafsili_auto") else None
	rows = frappe.db.sql(
		f"select name, {_marker_sql(marker)} from `tab{table}` where parent = %s and `{account_field}` = %s and `{column}` = %s",  # nosec B608
		(parent, account, old),
	)
	return _set(table, parent, rows, column, marker, old, new, bit)


def _update_header(doctype, name, column, marker, old, new, bit):
	"""Change a header-level cell (an invoice's receivable, a payment's side); returns it, with what it held before."""
	if not frappe.db.has_column(doctype, column):
		return []
	marker = marker if frappe.db.has_column(doctype, marker) else None
	rows = frappe.db.sql(
		f"select name, {_marker_sql(marker)} from `tab{doctype}` where name = %s and `{column}` = %s",  # nosec B608
		(name, old),
	)
	return _set(doctype, name, rows, column, marker, old, new, bit)


def _marker_sql(marker):
	return f"ifnull(`{marker}`, 0)" if marker else "0"


def _set(doctype, parent, rows, column, marker, old, new, bit):
	"""The cells become ``new`` and are no longer automatic (a correction is a decision)."""
	changes = []
	for name, marker_old in rows:
		extra = f", `{marker}` = ifnull(`{marker}`, 0) & ~{int(bit)}" if marker else ""
		frappe.db.sql(f"update `tab{doctype}` set `{column}` = %s{extra} where name = %s", (new, name))  # nosec B608
		changes.append(
			{
				"doctype": doctype,
				"name": name,
				"parent": parent,
				"column": column,
				"old": old,
				"new": new,
				"marker": marker,
				"marker_old": cint(marker_old),
			}
		)
	return changes


# --- Merge: the rest of what joining two accounts means --------------------------------------------------------------------------


def merge_leaves(doc):
	"""The old account's connections join the new one, the account lists that named it name the new one, the old is disabled.

	Returns what was changed so a reversal can put it back.
	"""
	state = {"references": [], "lists": [], "defaults": [], "disabled": 0}
	source = frappe.get_doc("Tafsili Leaf", doc.from_leaf)
	target = frappe.get_doc("Tafsili Leaf", doc.to_leaf)
	taken = {(row.reference_doctype, row.reference_name) for row in target.get("references") or []}
	moved = []
	for row in list(source.get("references") or []):
		if (row.reference_doctype, row.reference_name) not in taken:
			moved.append((row.reference_doctype, row.reference_name))
	if moved:
		source.set(
			"references",
			[
				row
				for row in source.references
				if (row.reference_doctype, row.reference_name) not in set(moved)
			],
		)
		source.flags.ignore_permissions = True
		source.save()
		target.reload()
		for doctype, name in moved:
			target.append("references", {"reference_doctype": doctype, "reference_name": name})
		target.flags.ignore_permissions = True
		target.save()
		state["references"] = moved
	for row in frappe.db.sql(
		"select name, parent, layer_number, tafsili_group from `tabAccount Tafsili Leaf` where tafsili_leaf = %s and parenttype = 'Account'",
		doc.from_leaf,
		as_dict=True,
	):
		duplicate = frappe.db.exists(
			"Account Tafsili Leaf",
			{
				"parent": row.parent,
				"layer_number": row.layer_number,
				"tafsili_group": row.tafsili_group,
				"tafsili_leaf": doc.to_leaf,
			},
		)
		if duplicate:
			frappe.db.delete("Account Tafsili Leaf", {"name": row.name})
			state["lists"].append(
				{
					"name": row.name,
					"parent": row.parent,
					"layer": row.layer_number,
					"group": row.tafsili_group,
					"removed": 1,
				}
			)
		else:
			frappe.db.set_value("Account Tafsili Leaf", row.name, "tafsili_leaf", doc.to_leaf)
			state["lists"].append(
				{
					"name": row.name,
					"parent": row.parent,
					"layer": row.layer_number,
					"group": row.tafsili_group,
					"removed": 0,
				}
			)
	for name in frappe.db.sql_list(
		"select name from `tabAccount Tafsili Layer` where default_leaf = %s and parenttype = 'Account'",
		doc.from_leaf,
	):
		frappe.db.set_value("Account Tafsili Layer", name, "default_leaf", doc.to_leaf)
		state["defaults"].append(name)
	if not frappe.db.get_value("Tafsili Leaf", doc.from_leaf, "disabled"):
		frappe.db.set_value("Tafsili Leaf", doc.from_leaf, "disabled", 1)
		state["disabled"] = 1
	return state


def unmerge_leaves(doc, state):
	for name in state.get("defaults", []):
		frappe.db.set_value("Account Tafsili Layer", name, "default_leaf", doc.from_leaf)
	for row in state.get("lists", []):
		if row["removed"]:
			frappe.get_doc(
				{
					"doctype": "Account Tafsili Leaf",
					"name": row["name"],
					"parent": row["parent"],
					"parenttype": "Account",
					"parentfield": "tafsili_leaves",
					"layer_number": row["layer"],
					"tafsili_group": row["group"],
					"tafsili_leaf": doc.from_leaf,
				}
			).db_insert()
		else:
			frappe.db.set_value("Account Tafsili Leaf", row["name"], "tafsili_leaf", doc.from_leaf)
	if state.get("references"):
		target = frappe.get_doc("Tafsili Leaf", doc.to_leaf)
		back = set(map(tuple, state["references"]))
		target.set(
			"references",
			[row for row in target.references if (row.reference_doctype, row.reference_name) not in back],
		)
		target.flags.ignore_permissions = True
		target.save()
		source = frappe.get_doc("Tafsili Leaf", doc.from_leaf)
		for doctype, name in state["references"]:
			source.append("references", {"reference_doctype": doctype, "reference_name": name})
		source.flags.ignore_permissions = True
		source.save()
	if state.get("disabled"):
		frappe.db.set_value("Tafsili Leaf", doc.from_leaf, "disabled", 0)
