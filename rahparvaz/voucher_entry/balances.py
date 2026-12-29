"""The balance panel of a voucher row: the account, and the account with each thing the row names.

A person who enters a row wants to know what the account stands at: the account as a whole, with the row's party, and with each
of its Tafsili accounts. The balances here are as of the voucher's date and leave the voucher itself out, so the form can add
the rows on the screen, saved or not, and show what the voucher makes of them.

A balance-sheet account counts its whole history up to the date, an income or expense account the fiscal year of the date, like
ERPNext's own balances. Memorandum accounts are read from the memorandum ledger.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from rahparvaz.accounting import nature, posting_sources
from rahparvaz.memorandum import posting as memorandum_ledger
from rahparvaz.tafsili import settings
from rahparvaz.tafsili.leaves import leaf_labels


def row_balances(company, account, posting_date=None, voucher=None, party_type=None, party=None, leaves=None):
	"""{"date", "from_date", "only_from", "lines": [{"title", "match", "balance", "nature"}]}.

	``match`` holds the row fields that narrow the line down (none for the account itself): the form adds to the line's balance
	the rows of the voucher that have the same values. ``leaves`` is {layer: Tafsili account}. ``nature`` is given on the line
	that the account's nature is about, so that a balance on the wrong side can be marked. ``only_from`` names the posting sources
	of an account that takes no voucher entered by hand.
	"""
	info = frappe.get_cached_value(
		"Account",
		account,
		["account_name", "account_number", "company", "report_type", "is_memorandum"],
		as_dict=True,
	)
	if not info or info.company != company:
		frappe.throw(_("Account {0} does not belong to company {1}.").format(account, company))
	date = getdate(posting_date or nowdate())
	memorandum = bool(cint(info.is_memorandum))
	from_date = None
	if not memorandum and info.report_type == "Profit and Loss":
		from_date = _year_start(company, date)
	leaves = {
		cint(layer): leaf
		for layer, leaf in (leaves or {}).items()
		if leaf and 1 <= cint(layer) <= settings.max_layers()
	}
	lines = [{"title": " - ".join(filter(None, [info.account_number, info.account_name])), "match": {}}]
	if party_type and party and not memorandum:
		lines.append(
			{"title": _party_title(party_type, party), "match": {"party_type": party_type, "party": party}}
		)
	labels = leaf_labels(leaves.values())
	for layer, leaf in sorted(leaves.items()):
		label = labels.get(leaf)
		lines.append(
			{
				"title": f"{label.code} - {label.title}" if label else leaf,
				"match": {f"tafsili_{layer}": leaf},
			}
		)
	if len(lines) > 2:
		together = {}
		for line in lines:
			together.update(line["match"])
		lines.append({"title": _("All of these together"), "match": together})
	matches = [line["match"] for line in lines]
	found = (
		memorandum_ledger.matched_balances(account, date, matches, without=voucher)
		if memorandum
		else _ledger_balances(account, date, from_date, voucher, matches)
	)
	for line, balance in zip(lines, found, strict=True):
		line["balance"] = balance
		line["nature"] = None
	if not memorandum:
		_add_nature(account, leaves, lines)
	return {"date": date, "from_date": from_date, "only_from": _only_from(account), "lines": lines}


def _only_from(account):
	allowed = posting_sources.restrictions([account]).get(account)
	if allowed is None or posting_sources.MANUAL in allowed:
		return None
	return posting_sources.sources_text(allowed)


def _ledger_balances(account, date, from_date, voucher, matches):
	"""Debit minus credit of an account for each of ``matches``, in one pass over its ledger rows."""
	sums, values = memorandum_ledger.matched_sums(matches)
	row = frappe.db.sql(
		f"""select {sums} from `tabGL Entry`
		where account = %(account)s and is_cancelled = 0 and posting_date <= %(date)s
		{"and posting_date >= %(from_date)s" if from_date else ""}
		and not (voucher_type = 'Journal Entry' and voucher_no = %(voucher)s)""",  # nosec B608 - values bound
		{**values, "account": account, "date": date, "from_date": from_date, "voucher": voucher or ""},
	)
	return [flt(value) for value in row[0]]


def _year_start(company, date):
	from erpnext.accounts.utils import get_fiscal_year

	year = get_fiscal_year(date, company=company, as_dict=True, raise_on_missing=False)
	return getdate(year.year_start_date) if year else None


def _party_title(party_type, party):
	if not frappe.db.exists("Party Type", party_type):
		frappe.throw(_("{0} is not a party type.").format(party_type))
	field = frappe.get_meta(party_type).get_title_field()
	if field == "name" or not frappe.has_permission(party_type, "read", doc=party):
		return party
	title = frappe.get_cached_value(party_type, party, field)
	return f"{party} - {title}" if title and title != party else party


def _add_nature(account, leaves, lines):
	"""The account's nature, on the line of the Tafsili account when it is controlled per Tafsili account."""
	if not frappe.get_meta("Account").has_field(nature.NATURE_FIELD):
		return
	side, group = frappe.db.get_value("Account", account, [nature.NATURE_FIELD, nature.GROUP_FIELD])
	if side not in nature.NATURES:
		return
	layer = nature.group_layer(account, group)
	if layer and layer not in leaves:
		return
	match = {f"tafsili_{layer}": leaves[layer]} if layer else {}
	next(line for line in lines if line["match"] == match)["nature"] = side
