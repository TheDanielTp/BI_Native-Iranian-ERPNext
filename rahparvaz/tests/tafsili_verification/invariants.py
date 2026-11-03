"""Read-only invariants of the Tafsili ledger (V-H1), written independently of the code under test (plain SQL plus ``check_values``).

``sweep(company)`` never writes, so it may run on any company including the real ones. Counts of live ledger rows:

* ``stray``       a value in a layer the row's account does not have;
* ``foreign``     a Tafsili account of another company;
* ``outside``     the tuple that today's rules of the account would refuse (mandatory missing, not allowed, disabled …);
* ``unnetted``    a cancelled voucher that does not net to zero (within one unit of currency: imported fractions round on reversal) per account and tuple;
* ``voucher_gl``  a Journal Entry row whose stored Tafsili differs from the ledger row it posted.
"""

import frappe

from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili import settings


def _columns():
	return settings.layer_fieldnames()


def sweep(company, samples=5):
	columns = _columns()
	out = {"company": company, "rows": 0, "stray": 0, "foreign": 0, "outside": 0, "unnetted": 0, "voucher_gl": 0, "samples": {}}
	out["rows"] = frappe.db.sql(
		"select count(*) from `tabGL Entry` where company = %s and is_cancelled = 0", (company,)
	)[0][0]

	for number, column in enumerate(columns, start=1):
		stray = frappe.db.sql(
			f"""select count(*), min(gl.voucher_no) from `tabGL Entry` gl
			where gl.company = %s and gl.is_cancelled = 0 and ifnull(gl.`{column}`, '') != ''
			and not exists (select 1 from `tabAccount Tafsili Layer` l where l.parent = gl.account and l.layer_number = {number})""",  # nosec B608
			(company,),
		)[0]
		out["stray"] += stray[0]
		if stray[0]:
			out["samples"].setdefault("stray", []).append((column, stray[1]))
		foreign = frappe.db.sql(
			f"""select count(*), min(gl.voucher_no) from `tabGL Entry` gl inner join `tabTafsili Leaf` leaf on leaf.name = gl.`{column}`
			where gl.company = %s and gl.is_cancelled = 0 and leaf.company != gl.company""",  # nosec B608
			(company,),
		)[0]
		out["foreign"] += foreign[0]
		if foreign[0]:
			out["samples"].setdefault("foreign", []).append((column, foreign[1]))

	# The tuple of every distinct (account, values) against today's rules; mirror rows of a cancellation are history and skipped.
	select = ", ".join(f"ifnull(`{c}`, '')" for c in columns)
	groups = ", ".join(f"`{c}`" for c in columns)
	combos = frappe.db.sql(
		f"""select account, {select}, count(*), min(voucher_no) from `tabGL Entry`
		where company = %s and is_cancelled = 0 and ifnull(remarks, '') not like 'On cancellation of%%' group by account, {groups}""",  # nosec B608
		(company,),
	)
	for row in combos:
		account, values, count, voucher = row[0], row[1 : 1 + len(columns)], row[-2], row[-1]
		if not rules.get_layers(account) and not any(values):
			continue
		found = {number: leaf for number, leaf in enumerate(values, start=1) if leaf}
		problem = rules.check_values(company, account, found)
		if problem:
			out["outside"] += count
			if len(out["samples"].setdefault("outside", [])) < samples:
				out["samples"]["outside"].append((account, voucher, str(problem)[:120]))

	# A cancelled voucher nets to zero per account and tuple (every row, live or cancelled, of vouchers fully cancelled).
	totals = frappe.db.sql(
		f"""select gl.voucher_type, gl.voucher_no, gl.account, {', '.join(f'ifnull(gl.`{c}`, "")' for c in columns)}, sum(gl.debit - gl.credit)
		from `tabGL Entry` gl where gl.company = %s and gl.voucher_no in (
			select voucher_no from `tabGL Entry` where company = %s and is_cancelled = 1)
		and not exists (select 1 from `tabGL Entry` live where live.voucher_no = gl.voucher_no and live.voucher_type = gl.voucher_type and live.is_cancelled = 0
			and ifnull(live.remarks, '') not like 'On cancellation of%%')
		group by gl.voucher_type, gl.voucher_no, gl.account, {groups}
		having abs(round(sum(gl.debit - gl.credit), 2)) >= 1""",  # nosec B608
		(company, company),
	)
	out["unnetted"] = len(totals)
	if totals:
		out["samples"]["unnetted"] = [(t[0], t[1], t[2], t[-1]) for t in totals[:samples]]

	# A submitted Journal Entry row's stored Tafsili equals the ledger row it posted (matched by voucher_detail_no).
	jcols = " or ".join(f"ifnull(jea.`{c}`, '') != ifnull(gl.`{c}`, '')" for c in columns)
	mismatch = frappe.db.sql(
		f"""select count(*), min(jea.parent) from `tabJournal Entry Account` jea
		inner join `tabJournal Entry` je on je.name = jea.parent and je.docstatus = 1 and je.company = %s
		inner join `tabGL Entry` gl on gl.voucher_type = 'Journal Entry' and gl.voucher_no = jea.parent and gl.voucher_detail_no = jea.name and gl.is_cancelled = 0
		where ({jcols}) and ifnull(jea.`{columns[0]}`, '') != ''""",  # nosec B608
		(company,),
	)[0]
	out["voucher_gl"] = mismatch[0]
	if mismatch[0]:
		out["samples"]["voucher_gl"] = [mismatch[1]]
	return out


def run_all():
	"""The test company: no stray, foreign, unnetted or voucher/ledger mismatch (rows outside today's rules are advisory history)."""
	from rahparvaz.tafsili.sample_data import COMPANY

	result = sweep(COMPANY)
	bad = {key: result[key] for key in ("stray", "foreign", "unnetted", "voucher_gl") if result[key]}
	assert not bad, (bad, result["samples"])
	return {key: result[key] for key in ("rows", "outside")}


def sweep_all():
	"""Read-only sweep of every company (the real ones too); the result is written to /tmp/tafsili_sweep.json."""
	import json

	out = {}
	for company in frappe.get_all("Company", pluck="name"):
		out[company] = sweep(company)
	with open("/tmp/tafsili_sweep.json", "w", encoding="utf-8") as handle:
		json.dump(out, handle, ensure_ascii=False, indent=1, default=str)
	return {company: {k: v for k, v in r.items() if k not in ("samples", "company")} for company, r in out.items()}
