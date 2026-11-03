"""Bulk connection of masters and Tafsili accounts (design 3.4): connect many, disconnect many, create masters from
accounts, link by title. They run in the background in batches, keep a record (Tafsili Bulk Run) with counters and the
masters that failed, and can be retried. Nothing is done without the company choosing the group and starting the run.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from rahparvaz.tafsili import connection, correction, registry, safety
from rahparvaz.tafsili.text import normalize_text

BATCH = 200
MAX_FAILURES = 5000
# A run commits after every batch and is queued for a worker. Tests switch this off: they run inside a savepoint and
# call ``run`` themselves.
BACKGROUND = True
CONNECT, DISCONNECT, CREATE, LINK = "Connect masters", "Disconnect masters", "Create masters", "Link pairs"


# --- Which masters are left --------------------------------------------------------------------------------------


def _master_conditions(company, doctype):
	info = registry.master_info(doctype)
	meta = frappe.get_meta(doctype)
	conditions = []
	if info["company_field"] and meta.has_field(info["company_field"]):
		conditions.append(f"m.`{info['company_field']}` = %(company)s")
	for field, wanted in info["eligible"].items():
		if meta.has_field(field):
			conditions.append(f"ifnull(m.`{field}`, 0) = {cint(wanted)}")
	return info, conditions


def unconnected(company, doctype, group, limit=BATCH, after=None, names=None, count=False):
	"""[(name, title)] of the masters with no leaf in ``group`` (and no recorded None), in name order after ``after``.

	With ``count`` the number of them. ``names`` restricts the masters to a list (a retry).
	"""
	info, conditions = _master_conditions(company, doctype)
	title_field = info["title_field"]
	values = {
		"company": company,
		"group": group,
		"doctype": doctype,
		"after": after or "",
		"limit": cint(limit),
	}
	if names is not None:
		conditions.append("m.name in %(names)s")
		values["names"] = tuple(names) or ("",)
	if after:
		conditions.append("m.name > %(after)s")
	where = (" and " + " and ".join(conditions)) if conditions else ""
	select = (
		"count(*)" if count else f"m.name, m.`{title_field}`" if title_field != "name" else "m.name, m.name"
	)
	rows = frappe.db.sql(
		f"""select {select} from `tab{doctype}` m
		left join `tabTafsili Leaf Reference` ref on ref.tafsili_group = %(group)s
			and ref.reference_doctype = %(doctype)s and ref.reference_name = m.name
		left join `tabTafsili Connection Skip` skip on skip.company = %(company)s
			and skip.master_doctype = %(doctype)s and skip.master_name = m.name
		where ref.name is null and skip.name is null {where}
		{"" if count else "order by m.name limit %(limit)s"}""",  # nosec B608 - doctype from a validated link
		values,
	)
	return cint(rows[0][0]) if count else [(row[0], row[1] or row[0]) for row in rows]


def preview_connect(company, doctype, group):
	"""What "connect many" would do: how many masters have no account in the group, and the first few."""
	_check(company, doctype, group, write=False)
	return {
		"count": unconnected(company, doctype, group, count=True),
		"sample": [
			{"name": name, "title": title} for name, title in unconnected(company, doctype, group, limit=10)
		],
	}


def _check(company, doctype, group, write=True):
	"""Who may look at, or make, a mass change in a company's group.

	Looking needs read on the company, the masters and the Tafsili accounts. A run (or confirmed links) writes up to
	thousands of rows under the run's own rights, so it also needs to create Tafsili accounts and the correction role
	(Accounts Manager unless the settings name another; a System Manager always).
	"""
	frappe.get_doc("Company", company).check_permission("read")
	connection._check_group(group, company, doctype)
	frappe.has_permission(doctype, "read", throw=True)
	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	if not write:
		return
	frappe.has_permission("Tafsili Leaf", "create", throw=True)
	roles = set(frappe.get_roles())
	if correction.correction_role() not in roles and "System Manager" not in roles:
		frappe.throw(
			_("Only users with the role {0} can change Tafsili accounts in bulk.").format(
				correction.correction_role()
			),
			frappe.PermissionError,
		)


# --- Runs -------------------------------------------------------------------------------------------------------------


def _make_run(kind, company, doctype, group, options=None):
	run = frappe.get_doc(
		{
			"doctype": "Tafsili Bulk Run",
			"company": company,
			"kind": kind,
			"master_doctype": doctype,
			"tafsili_group": group,
			"status": "Queued",
			"options": json.dumps(options or {}),
		}
	)
	run.insert(ignore_permissions=True)
	return run


def start_connect(company, doctype, group, names=None):
	"""Queue "connect many": a leaf in ``group`` for every master that has none. Returns the run's name."""
	_check(company, doctype, group)
	run = _make_run(CONNECT, company, doctype, group, {"names": list(names) if names is not None else None})
	_enqueue(run.name)
	return run.name


def start_disconnect(company, doctype, group, names):
	"""Queue "disconnect many": remove the connections of the named masters in the group (the leaves stay)."""
	_check(company, doctype, group)
	run = _make_run(DISCONNECT, company, doctype, group, {"names": list(names)})
	_enqueue(run.name)
	return run.name


def start_create_masters(company, doctype, group):
	"""Queue "create masters from accounts": a master of ``doctype`` for each account of the group that has none."""
	_check(company, doctype, group)
	frappe.has_permission("Tafsili Leaf", "write", throw=True)
	frappe.has_permission(doctype, "create", throw=True)
	run = _make_run(CREATE, company, doctype, group)
	_enqueue(run.name)
	return run.name


def _commit():
	if BACKGROUND:
		frappe.db.commit()  # nosemgrep - a long job commits per batch so progress survives a crash


def _enqueue(run_name):
	if not BACKGROUND:
		return
	frappe.enqueue(
		"rahparvaz.tafsili.bulk.run", run_name=run_name, queue="long", timeout=3600, enqueue_after_commit=True
	)


def cancel(run_name):
	frappe.has_permission("Tafsili Bulk Run", "read", throw=True)
	run = frappe.get_doc("Tafsili Bulk Run", run_name)
	run.check_permission("read")
	# Stopping a run takes the same rights as starting one.
	_check(run.company, run.master_doctype, run.tafsili_group)
	if run.status in ("Queued", "Running"):
		frappe.db.set_value("Tafsili Bulk Run", run_name, "status", "Cancelled")


def retry(run_name):
	"""A new run over the masters that failed in ``run_name``."""
	frappe.has_permission("Tafsili Bulk Run", "read", throw=True)
	run = frappe.get_doc("Tafsili Bulk Run", run_name)
	run.check_permission("read")
	names = [row.master_name for row in run.failures]
	if not names:
		frappe.throw(_("Nothing failed in this run."))
	if run.kind == CONNECT:
		return start_connect(run.company, run.master_doctype, run.tafsili_group, names)
	if run.kind == DISCONNECT:
		return start_disconnect(run.company, run.master_doctype, run.tafsili_group, names)
	frappe.throw(_("This kind of run cannot be retried: start it again."))


def run(run_name):
	"""The background job: process a run in batches, committing after each so progress survives a crash."""
	doc = frappe.get_doc("Tafsili Bulk Run", run_name)
	if doc.status != "Queued":
		return
	options = json.loads(doc.options or "{}")
	doc.db_set(
		{"status": "Running", "started_at": now_datetime(), "done": 0, "failed": 0, "skipped": 0},
		commit=BACKGROUND,
	)
	try:
		{CONNECT: _run_connect, DISCONNECT: _run_disconnect, CREATE: _run_create}[doc.kind](doc, options)
	except Exception:
		if BACKGROUND:
			frappe.db.rollback()
		frappe.db.set_value("Tafsili Bulk Run", run_name, {"status": "Failed", "finished_at": now_datetime()})
		_commit()
		frappe.log_error(title="Tafsili bulk run")
		raise
	state = frappe.db.get_value("Tafsili Bulk Run", run_name, ["status", "failed"], as_dict=True)
	status = (
		state.status
		if state.status == "Cancelled"
		else ("Completed with failures" if cint(state.failed) else "Completed")
	)
	frappe.db.set_value("Tafsili Bulk Run", run_name, {"status": status, "finished_at": now_datetime()})
	_commit()


def _cancelled(run_name):
	return frappe.db.get_value("Tafsili Bulk Run", run_name, "status") == "Cancelled"


def _fail(run_name, doctype, name, error):
	count = frappe.db.count("Tafsili Bulk Run Failure", {"parent": run_name})
	if count < MAX_FAILURES:
		frappe.get_doc(
			{
				"doctype": "Tafsili Bulk Run Failure",
				"parent": run_name,
				"parenttype": "Tafsili Bulk Run",
				"parentfield": "failures",
				"master_doctype": doctype,
				"master_name": name,
				"message": str(error)[:500],
				"idx": count + 1,
			}
		).db_insert()


def _progress(run_name, done=0, failed=0, skipped=0):
	frappe.db.sql(
		"update `tabTafsili Bulk Run` set done = done + %s, failed = failed + %s, skipped = skipped + %s where name = %s",
		(done, failed, skipped, run_name),
	)
	_commit()
	frappe.publish_realtime(
		"tafsili_bulk_run", {"run": run_name}, doctype="Tafsili Bulk Run", docname=run_name
	)


def _run_connect(doc, options):
	names = options.get("names")
	total = unconnected(doc.company, doc.master_doctype, doc.tafsili_group, count=True, names=names)
	frappe.db.set_value("Tafsili Bulk Run", doc.name, "total", total)
	after = None
	while not _cancelled(doc.name):
		rows = unconnected(doc.company, doc.master_doctype, doc.tafsili_group, BATCH, after, names)
		if not rows:
			break
		done = failed = 0
		for name, title in rows:
			after = name
			_leaf, error = safety.run_in_savepoint(
				"bulk", connection.create_leaf, doc.tafsili_group, title, doc.master_doctype, name
			)
			if error:
				failed += 1
				_fail(doc.name, doc.master_doctype, name, error)
			else:
				done += 1
		_progress(doc.name, done=done, failed=failed)


def _run_disconnect(doc, options):
	names = options.get("names") or []
	frappe.db.set_value("Tafsili Bulk Run", doc.name, "total", len(names))
	for start in range(0, len(names), BATCH):
		if _cancelled(doc.name):
			break
		done = skipped = 0
		for name in names[start : start + BATCH]:
			if connection.disconnect(doc.master_doctype, name, doc.tafsili_group):
				done += 1
			else:
				skipped += 1
		_progress(doc.name, done=done, skipped=skipped)


def _run_create(doc, options):
	"""A master for every account of the group without one of this doctype; those needing a form are listed."""
	leaves = frappe.db.sql(
		"""select leaf.name from `tabTafsili Leaf` leaf
		where leaf.tafsili_group = %s and leaf.disabled = 0 and not exists (
			select 1 from `tabTafsili Leaf Reference` ref where ref.parent = leaf.name and ref.reference_doctype = %s)
		order by leaf.code_number""",
		(doc.tafsili_group, doc.master_doctype),
		pluck=True,
	)
	frappe.db.set_value("Tafsili Bulk Run", doc.name, "total", len(leaves))
	for start in range(0, len(leaves), BATCH):
		if _cancelled(doc.name):
			break
		done = failed = skipped = 0
		for leaf in leaves[start : start + BATCH]:
			result, error = safety.run_in_savepoint(
				"bulk_master", connection.create_master, leaf, doc.master_doctype
			)
			if error:
				failed += 1
				_fail(doc.name, "Tafsili Leaf", leaf, error)
			elif result["status"] == "created":
				done += 1
			else:
				skipped += 1  # needs its own form: listed for one-at-a-time work
				_fail(
					doc.name, "Tafsili Leaf", leaf, result.get("message") or _("Needs the master's own form.")
				)
		_progress(doc.name, done=done, failed=failed, skipped=skipped)


# --- Linking by title ---------------------------------------------------------------------------------------------


def propose_pairs(company, doctype, group, limit=500):
	"""[{leaf, master, leaf_title, master_title}] pairs of an unconnected master and an unconnected account of the group
	whose titles are the same after normalisation. Nothing is linked: the person confirms each pair."""
	_check(company, doctype, group, write=False)
	unmatched = {}
	for leaf, title in frappe.db.sql(
		"""select leaf.name, leaf.title_key from `tabTafsili Leaf` leaf
		where leaf.tafsili_group = %s and leaf.disabled = 0 and not exists (
			select 1 from `tabTafsili Leaf Reference` ref where ref.parent = leaf.name and ref.reference_doctype = %s)""",
		(group, doctype),
	):
		unmatched.setdefault(title, []).append(leaf)
	pairs, after = [], None
	while len(pairs) < limit:
		rows = unconnected(company, doctype, group, 1000, after)
		if not rows:
			break
		for name, title in rows:
			after = name
			leaves = unmatched.get(normalize_text(title)) or []
			if len(leaves) == 1:  # a title shared by two accounts is ambiguous: left for a person
				pairs.append(
					{
						"leaf": leaves[0],
						"master": name,
						"master_title": title,
						"leaf_title": frappe.db.get_value("Tafsili Leaf", leaves[0], "leaf_title"),
					}
				)
	return pairs[:limit]


def apply_pairs(company, doctype, group, pairs):
	"""Link each confirmed pair; returns {"linked": n, "failed": [(master, message)]}."""
	_check(company, doctype, group)
	linked, failed = 0, []
	for pair in pairs:
		_result, error = safety.run_in_savepoint(
			"pair", connection.link_master, pair["leaf"], doctype, pair["master"]
		)
		if error:
			failed.append((pair["master"], str(error)))
		else:
			linked += 1
	return {"linked": linked, "failed": failed}
