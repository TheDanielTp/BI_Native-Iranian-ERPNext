"""The review (بررسی) of posted documents: a second person goes through them before they become permanent (HK-A5 in
docs/hamkaran_gap_analysis.md; docs/voucher_register_design.md, section 7).

A review covers what the reviewer saw. While it stands, the voucher is not cancelled, reposted or corrected
(``status.guard_voucher``), and it lapses when ERPNext writes new ledger rows for the voucher. The reviewer role takes a review
back with a reason; both go to the entry's trail. Whether a company requires the review, and whether people may review what they
issued themselves, is the company's own choice (``status.review_policy``).

The rest of the module is what the review screen (rah_parvaz/page/voucher_review) reads.
"""

import frappe
from frappe import _
from frappe.utils import cint, get_fullname, getdate, now_datetime

from rahparvaz.memorandum import posting as memorandum
from rahparvaz.register import LIVE, OPEN, REVIEWED, TEMPORARY
from rahparvaz.register.core import ENTRY, enabled, latest_committed
from rahparvaz.register.printing import document_rows, with_tafsili_labels
from rahparvaz.register.status import NO_REVIEW, _where, may_review, review_policy, reviewer_role, trail_line

PAGE_ROWS = 50
# Where a voucher keeps its description, in the order they are tried.
DESCRIPTION_FIELDS = ("user_remark", "remarks", "remark")
_ENTRY_FIELDS = (
	"name",
	"company",
	"fiscal_year",
	"register_number",
	"daily_number",
	"posting_date",
	"voucher_type",
	"voucher_no",
	"status",
	"state",
	"reviewed_by",
	"reviewed_on",
	"owner",
)


# --- The review and taking it back ---------------------------------------------------------------------------------------


@frappe.whitelist()
def review(entries, comment=None):
	"""Mark Temporary documents as reviewed. Returns {"done": [entry names], "problems": [why the others were left]}."""
	comment = (comment or "").strip()
	return _move(
		entries,
		TEMPORARY,
		{"status": REVIEWED, "reviewed_by": frappe.session.user, "reviewed_on": now_datetime()},
		_("reviewed: {0}").format(comment) if comment else _("reviewed"),
	)


@frappe.whitelist()
def take_back(entries, reason):
	"""Take the review of documents back, with a reason: they are Temporary again. Returns the same as ``review``."""
	if not (reason or "").strip():
		frappe.throw(_("Give the reason."))
	return _move(
		entries,
		REVIEWED,
		{"status": TEMPORARY, **NO_REVIEW},
		_("review taken back: {0}").format(reason.strip()),
	)


def lapse(entry_name):
	"""New ledger rows were written for a reviewed voucher: it is Temporary again."""
	_write([entry_name], {"status": TEMPORARY, **NO_REVIEW}, _("review ended: its ledger rows changed"))


def _move(entries, from_status, values, line):
	if not enabled():
		frappe.throw(_("The voucher register is switched off."))
	if not may_review():
		frappe.throw(_("Only {0} can review documents.").format(_(reviewer_role())), frappe.PermissionError)
	names = frappe.parse_json(entries) or []
	if not names:
		return {"done": [], "problems": []}
	# The rows are locked as they are now, so that two people never move the same document.
	with latest_committed():
		rows = frappe.db.sql(
			f"select {', '.join(_ENTRY_FIELDS)} from `tab{ENTRY}` where name in %(names)s order by name for update",  # nosec B608
			{"names": names},
			as_dict=True,
		)
	vouchers = _vouchers(rows)
	done, problems = [], []
	for row in sorted(rows, key=lambda row: (row.fiscal_year, row.register_number)):
		problem = _problem(row, from_status, vouchers.get((row.voucher_type, row.voucher_no)))
		if problem:
			problems.append(problem)
		else:
			done.append(row.name)
	if done:
		_write(done, values, line)
	return {"done": done, "problems": problems}


def _problem(row, from_status, voucher):
	"""Why a document is left as it is, or None."""
	if not voucher:
		return _("{0} {1}: you are not allowed to read it.").format(_(row.voucher_type), row.voucher_no)
	if row.state != LIVE:
		return _("{0} {1} is cancelled.").format(_(row.voucher_type), row.voucher_no)
	if row.status != from_status:
		return _where(row.voucher_type, row.voucher_no, row)
	if from_status == TEMPORARY and _own(row, voucher):
		return _("You issued {0} {1}: in {2}, someone else reviews it.").format(
			_(row.voucher_type), row.voucher_no, row.company
		)
	return None


def _own(row, voucher):
	"""Whether the user issued the voucher (made it, or posted it) in a company where someone else has to review it."""
	return frappe.session.user in (voucher.owner, row.owner) and bool(
		cint(review_policy(row.company).separate_reviewer)
	)


def _write(names, values, line):
	columns = ", ".join(f"{column} = %({column})s" for column in values)
	frappe.db.sql(
		f"""update `tab{ENTRY}` set {columns}, trail = concat_ws('\\n', nullif(trail, ''), %(line)s)
		where name in %(names)s""",  # nosec B608 - fixed columns, values bound
		{**values, "line": trail_line(line), "names": names},
	)


# --- The review screen ---------------------------------------------------------------------------------------------------


def _may_look(company):
	frappe.has_permission(ENTRY, "read", throw=True)
	frappe.get_doc("Company", company).check_permission("read")


def _vouchers(rows):
	"""{(voucher type, voucher): owner and description} of the entries' vouchers that the user may read."""
	names = {}
	for row in rows:
		names.setdefault(row.voucher_type, []).append(row.voucher_no)
	found = {}
	for voucher_type, vouchers in names.items():
		if not frappe.has_permission(voucher_type, "read"):
			continue
		meta = frappe.get_meta(voucher_type)
		texts = [field for field in DESCRIPTION_FIELDS if meta.has_field(field)]
		for voucher in frappe.get_list(
			voucher_type, filters={"name": ("in", vouchers)}, fields=["name", "owner", *texts], limit=0
		):
			description = next((voucher[field] for field in texts if voucher[field]), "")
			found[(voucher_type, voucher.name)] = frappe._dict(
				owner=voucher.owner, description=(description or "").strip()
			)
	return found


def _readable_types(company):
	"""The voucher types in the company's register that the user may read."""
	types = frappe.get_all(ENTRY, filters={"company": company}, pluck="voucher_type", distinct=True)
	return [voucher_type for voucher_type in types if frappe.has_permission(voucher_type, "read")]


@frappe.whitelist()
def documents(
	company,
	fiscal_year=None,
	status=None,
	from_date=None,
	to_date=None,
	voucher_type=None,
	issued_by=None,
	register_number=None,
	after=None,
):
	"""The open documents of a company in the order of their numbers, ``PAGE_ROWS`` at a time.

	``after`` is the (fiscal year, number) of the last one shown: the next page starts behind it, whatever was reviewed since."""
	_may_look(company)
	types = [name for name in _readable_types(company) if not voucher_type or name == voucher_type]
	result = {
		"rows": [],
		"count": 0,
		"after": None,
		"enabled": enabled(),
		"may_review": may_review(),
		"reviewer_role": reviewer_role(),
		"review_required": cint(review_policy(company).review_required),
	}
	if not types:
		return result
	conditions = ["e.company = %(company)s", "e.state = %(live)s", "e.status in %(statuses)s"]
	values = {
		"company": company,
		"live": LIVE,
		"statuses": [status] if status in OPEN else OPEN,
		"fiscal_year": fiscal_year,
		"from_date": from_date and getdate(from_date),
		"to_date": to_date and getdate(to_date),
		"register_number": cint(register_number),
		"issued_by": issued_by,
		"rows": PAGE_ROWS + 1,
	}
	for key, condition in (
		("fiscal_year", "e.fiscal_year = %(fiscal_year)s"),
		("from_date", "e.posting_date >= %(from_date)s"),
		("to_date", "e.posting_date <= %(to_date)s"),
		("register_number", "e.register_number = %(register_number)s"),
	):
		if values[key]:
			conditions.append(condition)
	# The one who issued a voucher is its owner; the entry's own owner is who posted it (or numbered the old ones).
	of_types = []
	for index, name in enumerate(types):
		values[f"type_{index}"] = name
		mine = (
			f" and e.voucher_no in (select name from `tab{name}` where owner = %(issued_by)s)"
			if issued_by
			else ""
		)
		of_types.append(f"(e.voucher_type = %(type_{index})s{mine})")
	conditions.append(f"({' or '.join(of_types)})")
	where = " and ".join(conditions)
	result["count"] = frappe.db.sql(f"select count(*) from `tab{ENTRY}` e where {where}", values)[0][0]  # nosec B608
	if after:
		year, number = frappe.parse_json(after)
		values["after_year"], values["after_number"] = year, cint(number)
		where += " and (e.fiscal_year, e.register_number) > (%(after_year)s, %(after_number)s)"
	rows = frappe.db.sql(
		f"""select {", ".join(f"e.{field}" for field in _ENTRY_FIELDS)},
		(select ifnull(sum(gl.debit), 0) from `tabGL Entry` gl
			where gl.voucher_type = e.voucher_type and gl.voucher_no = e.voucher_no and gl.is_cancelled = 0) as total
		from `tab{ENTRY}` e where {where} order by e.fiscal_year, e.register_number limit %(rows)s""",  # nosec B608
		values,
		as_dict=True,
	)
	if len(rows) > PAGE_ROWS:
		rows = rows[:PAGE_ROWS]
		result["after"] = [rows[-1].fiscal_year, rows[-1].register_number]
	vouchers = _vouchers(rows)
	# A voucher with memorandum rows only has nothing in the general ledger: its amount is theirs.
	memorandum_totals = memorandum.voucher_totals([row.voucher_no for row in rows if not row.total])
	for row in rows:
		voucher = vouchers.get((row.voucher_type, row.voucher_no))
		if not voucher:
			continue
		row.total = row.total or memorandum_totals.get((row.voucher_type, row.voucher_no), 0)
		result["rows"].append(_shown(row, voucher))
	return result


def _shown(row, voucher):
	"""What the screen shows of a document, in the list and beside it."""
	shown = frappe._dict({field: row[field] for field in _ENTRY_FIELDS if field != "owner"})
	shown.total = row.get("total")
	shown.description = voucher.description
	shown.issued_by = get_fullname(voucher.owner)
	shown.reviewed_by = get_fullname(row.reviewed_by) if row.reviewed_by else None
	return shown


@frappe.whitelist()
def document(entry):
	"""A document for the reviewer: its ledger and memorandum rows, its attachments and its trail."""
	row = frappe.db.get_value(ENTRY, entry, [*_ENTRY_FIELDS, "trail"], as_dict=True)
	if not row:
		frappe.throw(_("The document is not in the register."), frappe.DoesNotExistError)
	_may_look(row.company)
	frappe.has_permission(row.voucher_type, "read", row.voucher_no, throw=True)
	voucher = _vouchers([row])[(row.voucher_type, row.voucher_no)]
	ledger = document_rows(row.voucher_type, row.voucher_no)
	memorandum_rows = memorandum.voucher_rows(row.voucher_type, row.voucher_no)
	shown = _shown(row, voucher)
	shown.update(
		rows=ledger["rows"],
		debit=ledger["debit"],
		credit=ledger["credit"],
		memorandum_rows=with_tafsili_labels(memorandum_rows),
		currency=frappe.get_cached_value("Company", row.company, "default_currency"),
		attachments=frappe.get_all(
			"File",
			filters={"attached_to_doctype": row.voucher_type, "attached_to_name": row.voucher_no},
			fields=["file_name", "file_url"],
			order_by="creation",
		),
		trail=row.trail,
		may_review=may_review(),
		own=_own(row, voucher),
	)
	return shown
