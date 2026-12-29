"""Health checks of the Tafsili data (design 8). Advisory: a report and a card, none of them blocks anything.

Each check returns rows ``{severity, account, object_type, object, detail, count, amount}``; ``run`` adds the name of
the check and caps every check at ``LIMIT`` rows with one line saying how many were left out. The checks only read.

The invariant behind all of them: for every account with layers, the leaves of a layer plus the postings with no value
in that layer add up to the account's balance. The remainder (postings without a value) is what the first check lists.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili import settings
from rahparvaz.tafsili.leaves import leaf_text, leaf_texts
from rahparvaz.tafsili.registry import master_info

LIMIT = 100
SAMPLE = 20
ERROR, WARNING, INFO = "Error", "Warning", "Info"
PARTY_DOCTYPES = ("Customer", "Supplier", "Employee", "Shareholder")
DEBIT_NATURE = ("Asset", "Expense")


def tolerance(company):
	"""The smallest difference worth reporting: one unit of the ledger's precision (a rial when it has no decimals).

	Rounding in a currency without fractions leaves differences below one unit that nobody can or should chase.
	"""
	from frappe.model.meta import get_field_precision

	currency = frappe.get_cached_value("Company", company, "default_currency")
	precision = cint(get_field_precision(frappe.get_meta("GL Entry").get_field("debit"), currency=currency))
	return max(0.005, 10**-precision)


def _row(severity, detail, *, account=None, object_type=None, object=None, count=None, amount=None):
	return {
		"severity": severity,
		"account": account,
		"object_type": object_type,
		"object": object,
		"detail": detail,
		"count": count,
		"amount": amount,
	}


def _dates(filters, alias="gl"):
	clause, values = "", {}
	if filters.get("from_date"):
		clause += f" and {alias}.posting_date >= %(from_date)s"
		values["from_date"] = filters["from_date"]
	if filters.get("to_date"):
		clause += f" and {alias}.posting_date <= %(to_date)s"
		values["to_date"] = filters["to_date"]
	return clause, values


def layered_accounts(company):
	"""[(account, root_type, [(layer number, mandatory)])] of the company's accounts that define layers."""
	found = {}
	for row in frappe.db.sql(
		"""select layer.parent, account.root_type, layer.layer_number, layer.mandatory
		from `tabAccount Tafsili Layer` layer inner join `tabAccount` account on account.name = layer.parent
		where layer.parenttype = 'Account' and account.company = %s order by layer.parent, layer.layer_number""",
		company,
	):
		found.setdefault((row[0], row[1]), []).append((cint(row[2]), cint(row[3])))
	return [(account, root, layers) for (account, root), layers in found.items()]


# --- The checks ---------------------------------------------------------------------------------------------


def postings_outside_rules(company, filters):
	"""Postings the account's current layers would not accept: a mandatory layer left empty, a leaf it does not allow."""
	rows = []
	clause, dates = _dates(filters)
	for account, _root, layers in layered_accounts(company):
		rules.clear_cache(account)
		defined = rules.get_layers(account)
		used = rules.used_leaves(account)
		for number, mandatory in layers:
			column = f"tafsili_{number}"
			if not frappe.db.has_column("GL Entry", column):
				continue
			if mandatory:
				count, amount = frappe.db.sql(
					f"""select count(*), coalesce(sum(gl.debit - gl.credit), 0) from `tabGL Entry` gl
					where gl.company = %(company)s and gl.account = %(account)s and gl.is_cancelled = 0
						and (gl.`{column}` is null or gl.`{column}` = '') {clause}""",  # nosec B608
					{"company": company, "account": account, **dates},
				)[0]
				if count:
					rows.append(
						_row(
							WARNING,
							_(
								"Layer {0} is mandatory and {1} postings carry no Tafsili account in it (the remainder)."
							).format(number, count),
							account=account,
							object_type="Account",
							object=account,
							count=count,
							amount=flt(amount),
						)
					)
			layer = defined.get(number)
			for leaf in sorted(used.get(number, ())):
				identity = rules.leaf_identity(leaf)
				if (
					identity
					and layer
					and layer.allows(identity.tafsili_group, leaf)
					and identity.company == company
				):
					continue
				count, amount = frappe.db.sql(
					f"""select count(*), coalesce(sum(gl.debit - gl.credit), 0) from `tabGL Entry` gl
					where gl.company = %(company)s and gl.account = %(account)s and gl.is_cancelled = 0
						and gl.`{column}` = %(leaf)s {clause}""",  # nosec B608
					{"company": company, "account": account, "leaf": leaf, **dates},
				)[0]
				if count:
					rows.append(
						_row(
							WARNING,
							_(
								"Tafsili account {0} is not allowed in layer {1} any more ({2} postings)."
							).format(leaf_text(leaf), number, count),
							account=account,
							object_type="Tafsili Leaf",
							object=leaf,
							count=count,
							amount=flt(amount),
						)
					)
	return rows


def party_vs_leaf(company, filters):
	"""Postings of a party whose Tafsili account is not the one the party is connected to in that group."""
	rows = []
	clause, dates = _dates(filters)
	for account, _root, layers in layered_accounts(company):
		defined = rules.get_layers(account)
		for number, _mandatory in layers:
			column = f"tafsili_{number}"
			layer = defined.get(number)
			if not layer or not frappe.db.has_column("GL Entry", column):
				continue
			for group in layer.targets:
				connected = [
					row.master_doctype
					for row in frappe.get_all(
						"Tafsili Group Master",
						filters={
							"parent": group,
							"master_doctype": ["in", PARTY_DOCTYPES],
							"voucher_behavior": ["!=", "Off"],
						},
						fields=["master_doctype"],
						limit_page_length=0,
					)
				]
				if not connected:
					continue
				found = frappe.db.sql(
					f"""select gl.party_type, gl.party, ref.parent, gl.`{column}`, count(*), sum(gl.debit - gl.credit)
					from `tabGL Entry` gl
					inner join `tabTafsili Leaf Reference` ref on ref.tafsili_group = %(group)s
						and ref.reference_doctype = gl.party_type and ref.reference_name = gl.party
					inner join `tabTafsili Leaf` actual on actual.name = gl.`{column}` and actual.tafsili_group = %(group)s
					where gl.company = %(company)s and gl.account = %(account)s and gl.is_cancelled = 0
						and gl.party_type in %(types)s and gl.`{column}` != ref.parent {clause}
					group by gl.party_type, gl.party, ref.parent, gl.`{column}`""",  # nosec B608
					{
						"company": company,
						"account": account,
						"group": group,
						"types": tuple(connected),
						**dates,
					},
				)
				texts = leaf_texts(leaf for row in found for leaf in row[2:4])
				for party_type, party, expected, actual, count, amount in found:
					rows.append(
						_row(
							WARNING,
							_(
								"{0} {1} is connected to Tafsili account {2} but {3} postings carry {4}."
							).format(_(party_type), party, texts[expected], count, texts[actual]),
							account=account,
							object_type=party_type,
							object=party,
							count=count,
							amount=flt(amount),
						)
					)
	return rows


def masters_without_leaf(company, filters):
	"""Masters that a default group connects but that have no Tafsili account there (and were not skipped by choice)."""
	rows = []
	for group in frappe.get_all(
		"Tafsili Group",
		filters={"company": company, "disabled": 0},
		fields=["name", "group_title"],
		limit_page_length=0,
	):
		for master in frappe.get_all(
			"Tafsili Group Master",
			filters={"parent": group.name, "default_for_company": 1},
			fields=["master_doctype"],
			limit_page_length=0,
		):
			doctype = master.master_doctype
			info = master_info(doctype)
			meta = frappe.get_meta(doctype)
			conditions, values = [], {"group": group.name, "doctype": doctype, "company": company}
			if info["company_field"] and meta.has_field(info["company_field"]):
				conditions.append(f"m.`{info['company_field']}` = %(company)s")
			for field, wanted in info["eligible"].items():
				if meta.has_field(field):
					conditions.append(f"ifnull(m.`{field}`, 0) = {cint(wanted)}")
			where = (" and " + " and ".join(conditions)) if conditions else ""
			missing = frappe.db.sql(
				f"""select m.name from `tab{doctype}` m
				left join `tabTafsili Leaf Reference` ref on ref.tafsili_group = %(group)s
					and ref.reference_doctype = %(doctype)s and ref.reference_name = m.name
				left join `tabTafsili Connection Skip` skip on skip.company = %(company)s
					and skip.master_doctype = %(doctype)s and skip.master_name = m.name
				where ref.name is null and skip.name is null {where} limit {SAMPLE + 1}""",  # nosec B608 - doctype from a validated link
				values,
			)
			if missing:
				total = frappe.db.sql(
					f"""select count(*) from `tab{doctype}` m
					left join `tabTafsili Leaf Reference` ref on ref.tafsili_group = %(group)s
						and ref.reference_doctype = %(doctype)s and ref.reference_name = m.name
					left join `tabTafsili Connection Skip` skip on skip.company = %(company)s
						and skip.master_doctype = %(doctype)s and skip.master_name = m.name
					where ref.name is null and skip.name is null {where}""",  # nosec B608
					values,
				)[0][0]
				rows.append(
					_row(
						INFO,
						_("{0} {1} records have no Tafsili account in group {2} (for example {3}).").format(
							total, _(doctype), group.group_title, ", ".join(row[0] for row in missing[:3])
						),
						object_type="Tafsili Group",
						object=group.name,
						count=total,
					)
				)
	return rows


def leaves_without_master(company, filters):
	"""Accounts of a group that connects masters but that no master points to."""
	rows = []
	for group in frappe.get_all(
		"Tafsili Group",
		filters={"company": company, "disabled": 0},
		fields=["name", "group_title"],
		limit_page_length=0,
	):
		behaviours = frappe.get_all(
			"Tafsili Group Master",
			filters={"parent": group.name},
			pluck="voucher_behavior",
			limit_page_length=0,
		)
		if not behaviours or all(behaviour == "Off" for behaviour in behaviours):
			continue  # a manual group: no master is expected
		count = frappe.db.sql(
			"""select count(*) from `tabTafsili Leaf` leaf
			left join `tabTafsili Leaf Reference` ref on ref.parent = leaf.name
			where leaf.tafsili_group = %s and leaf.disabled = 0 and ref.name is null""",
			group.name,
		)[0][0]
		if count:
			rows.append(
				_row(
					INFO,
					_("{0} accounts of group {1} are connected to no master.").format(
						count, group.group_title
					),
					object_type="Tafsili Group",
					object=group.name,
					count=count,
				)
			)
	return rows


def duplicate_titles(company, filters):
	"""Two accounts of one group with the same title (after normalisation): probably the same person twice."""
	return [
		_row(
			WARNING,
			_('{0} accounts of one group have the title "{1}" (codes {2}).').format(count, title, codes),
			object_type="Tafsili Group",
			object=group,
			count=count,
		)
		for group, title, count, codes in frappe.db.sql(
			"""select tafsili_group, min(leaf_title), count(*), group_concat(leaf_code order by code_number separator ', ')
			from `tabTafsili Leaf` where company = %s and title_key is not null and title_key != ''
			group by tafsili_group, title_key having count(*) > 1""",
			company,
		)
	]


def master_state(company, filters):
	"""An enabled account whose master is disabled, and the reverse."""
	rows = []
	pairs = frappe.db.sql(
		"""select distinct ref.reference_doctype from `tabTafsili Leaf Reference` ref
		inner join `tabTafsili Leaf` leaf on leaf.name = ref.parent where leaf.company = %s""",
		company,
	)
	for (doctype,) in pairs:
		if not frappe.get_meta(doctype).has_field("disabled"):
			continue
		found = frappe.db.sql(
			f"""select leaf.name, ref.reference_name, leaf.disabled, m.disabled from `tabTafsili Leaf Reference` ref
			inner join `tabTafsili Leaf` leaf on leaf.name = ref.parent
			inner join `tab{doctype}` m on m.name = ref.reference_name
			where leaf.company = %s and ref.reference_doctype = %s and leaf.disabled != m.disabled limit {LIMIT}""",  # nosec B608
			(company, doctype),
		)
		texts = leaf_texts(row[0] for row in found)
		for leaf, master, leaf_disabled, master_disabled in found:
			rows.append(
				_row(
					INFO,
					_("Tafsili account {0} is {1} but {2} {3} is {4}.").format(
						texts[leaf],
						_("disabled") if leaf_disabled else _("enabled"),
						_(doctype),
						master,
						_("disabled") if master_disabled else _("enabled"),
					),
					object_type="Tafsili Leaf",
					object=leaf,
				)
			)
	return rows


def system_accounts(company, filters):
	"""System accounts whose mandatory layer would refuse the rows ERPNext builds for them (advice, see preflight)."""
	from rahparvaz.tafsili import preflight

	return [
		_row(WARNING, message, account=account, object_type="Account", object=account)
		for account, message in preflight.system_account_risks(company)
	]


def contrary_balances(company, filters):
	"""A Tafsili account whose balance goes against the nature of the account (a creditor customer on a receivable)."""
	rows = []
	clause, dates = _dates(filters)
	for account, root, layers in layered_accounts(company):
		# The account's own nature (accounting/nature.py) when it has one; otherwise its root type decides.
		own = _own_nature(account)
		debit_nature = own == "Debit" if own else root in DEBIT_NATURE
		for number, _mandatory in layers:
			column = f"tafsili_{number}"
			if not frappe.db.has_column("GL Entry", column):
				continue
			found = frappe.db.sql(
				f"""select gl.`{column}`, sum(gl.debit - gl.credit) bal from `tabGL Entry` gl
				where gl.company = %(company)s and gl.account = %(account)s and gl.is_cancelled = 0
					and gl.`{column}` is not null and gl.`{column}` != '' {clause}
				group by gl.`{column}` having sum(gl.debit - gl.credit) {"< -" + str(tolerance(company)) if debit_nature else "> " + str(tolerance(company))}
				order by abs(sum(gl.debit - gl.credit)) desc limit {LIMIT}""",  # nosec B608
				{"company": company, "account": account, **dates},
			)
			texts = leaf_texts(row[0] for row in found)
			for leaf, balance in found:
				rows.append(
					_row(
						INFO,
						_("Tafsili account {0} has a {1} balance on a {2} account.").format(
							texts[leaf],
							_("credit") if debit_nature else _("debit"),
							_("debit-nature") if debit_nature else _("credit-nature"),
						),
						account=account,
						object_type="Tafsili Leaf",
						object=leaf,
						amount=flt(balance),
					)
				)
	return rows


def _own_nature(account):
	from rahparvaz.accounting.nature import NATURE_FIELD

	if not frappe.get_meta("Account").has_field(NATURE_FIELD):
		return None
	return frappe.get_cached_value("Account", account, NATURE_FIELD) or None


def dormant_with_balance(company, filters):
	"""A disabled Tafsili account that still carries a balance."""
	rows = []
	clause, dates = _dates(filters)
	for account, _root, layers in layered_accounts(company):
		for number, _mandatory in layers:
			column = f"tafsili_{number}"
			if not frappe.db.has_column("GL Entry", column):
				continue
			found = frappe.db.sql(
				f"""select gl.`{column}`, sum(gl.debit - gl.credit) from `tabGL Entry` gl
				inner join `tabTafsili Leaf` leaf on leaf.name = gl.`{column}` and leaf.disabled = 1
				where gl.company = %(company)s and gl.account = %(account)s and gl.is_cancelled = 0 {clause}
				group by gl.`{column}` having abs(sum(gl.debit - gl.credit)) >= {tolerance(company)} limit {LIMIT}""",  # nosec B608
				{"company": company, "account": account, **dates},
			)
			texts = leaf_texts(row[0] for row in found)
			for leaf, balance in found:
				rows.append(
					_row(
						INFO,
						_("Disabled Tafsili account {0} still has a balance.").format(texts[leaf]),
						account=account,
						object_type="Tafsili Leaf",
						object=leaf,
						amount=flt(balance),
					)
				)
	return rows


def foreign_groups(company, filters):
	"""An account whose layers list a Tafsili group of another company."""
	return [
		_row(
			ERROR,
			_("Account {0} lists Tafsili group {1}, which belongs to {2}.").format(
				account, group, group_company
			),
			account=account,
			object_type="Tafsili Group",
			object=group,
		)
		for account, group, group_company in frappe.db.sql(
			"""select target.parent, target.tafsili_group, grp.company from `tabAccount Tafsili Target` target
			inner join `tabAccount` account on account.name = target.parent
			inner join `tabTafsili Group` grp on grp.name = target.tafsili_group
			where target.parenttype = 'Account' and account.company = %s and grp.company != account.company""",
			company,
		)
	]


def unbalanced_cancellations(company, filters):
	"""A fully cancelled voucher whose rows do not net to zero on a Tafsili account (the reversal lost a value)."""
	rows = []
	limit = tolerance(company)
	clause, dates = _dates(filters)
	for number in range(1, settings.max_layers() + 1):
		column = f"tafsili_{number}"
		if not frappe.db.has_column("GL Entry", column):
			continue
		found = frappe.db.sql(
			f"""select gl.voucher_type, gl.voucher_no, gl.account, gl.`{column}`, sum(gl.debit - gl.credit)
			from `tabGL Entry` gl
			where gl.company = %(company)s and gl.is_cancelled = 1 {clause}
				and not exists (select 1 from `tabGL Entry` live where live.voucher_type = gl.voucher_type
					and live.voucher_no = gl.voucher_no and live.is_cancelled = 0)
			group by gl.voucher_type, gl.voucher_no, gl.account, gl.`{column}`
			having abs(sum(gl.debit - gl.credit)) >= {tolerance(company)} limit {LIMIT}""",  # nosec B608
			{"company": company, **dates},
		)
		texts = leaf_texts(row[3] for row in found)
		for voucher_type, voucher_no, account, leaf, difference in found:
			if not leaf or not rules.get_layers(account):
				continue  # the empty side of a lost value is the same finding; a layer the account lacks is not ours
			total = frappe.db.sql(
				"select coalesce(sum(debit - credit), 0) from `tabGL Entry` where voucher_type = %s and voucher_no = %s",
				(voucher_type, voucher_no),
			)[0][0]
			if abs(flt(total)) >= limit:
				continue  # the voucher itself does not balance (rounding of an import): not a Tafsili finding
			rows.append(
				_row(
					ERROR,
					_(
						"{0} {1} is cancelled but its rows do not cancel on Tafsili account {2} (layer {3})."
					).format(_(voucher_type), voucher_no, texts[leaf], number),
					account=account,
					object_type=voucher_type,
					object=voucher_no,
					amount=flt(difference),
				)
			)
	return rows


def refusals(company, filters):
	"""What the Tafsili rules refused recently (the log is written after each rollback)."""
	return [
		_row(
			INFO,
			_("{0} refusals ({1}) in the last 30 days; the latest: {2}").format(count, code or "-", latest),
			object_type="Tafsili Refusal Log",
			count=count,
		)
		for code, count, latest in frappe.db.sql(
			"""select code, count(*), substring_index(group_concat(message order by creation desc separator '\\n'), '\\n', 1)
			from `tabTafsili Refusal Log` where company = %s and creation >= date_sub(now(), interval 30 day)
			group by code order by count(*) desc""",
			company,
		)
	]


LABELS = {
	"postings_outside_rules": "Postings outside the current rules",
	"party_vs_leaf": "Party and Tafsili account disagree",
	"masters_without_leaf": "Masters without a Tafsili account",
	"leaves_without_master": "Tafsili accounts without a master",
	"duplicate_titles": "Duplicate Tafsili titles",
	"master_state": "Master and Tafsili account state differ",
	"system_accounts": "System accounts with a mandatory layer",
	"contrary_balances": "Balances against the account's nature",
	"dormant_with_balance": "Disabled Tafsili accounts with a balance",
	"foreign_groups": "Groups of another company in a layer",
	"unbalanced_cancellations": "Cancellations that do not net to zero",
	"refusals": "Recent refusals",
}

CHECKS = {
	"postings_outside_rules": postings_outside_rules,
	"party_vs_leaf": party_vs_leaf,
	"masters_without_leaf": masters_without_leaf,
	"leaves_without_master": leaves_without_master,
	"duplicate_titles": duplicate_titles,
	"master_state": master_state,
	"system_accounts": system_accounts,
	"contrary_balances": contrary_balances,
	"dormant_with_balance": dormant_with_balance,
	"foreign_groups": foreign_groups,
	"unbalanced_cancellations": unbalanced_cancellations,
	"refusals": refusals,
}


def run(company, filters=None, only=None):
	"""Every check (or the named one) for a company: rows with the check's name, capped per check."""
	frappe.get_doc("Company", company).check_permission("read")
	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	filters = frappe._dict(filters or {})
	rows = []
	for name, check in CHECKS.items():
		if only and name != only:
			continue
		found = check(company, filters)
		for row in found[:LIMIT]:
			rows.append({**row, "check": name})
		if len(found) > LIMIT:
			rows.append(
				{
					**_row(INFO, _("{0} more rows of this check are not shown.").format(len(found) - LIMIT)),
					"check": name,
				}
			)
	return rows
