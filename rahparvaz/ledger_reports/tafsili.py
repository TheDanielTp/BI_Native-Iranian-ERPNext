"""Tafsili-selected view, keeping each Moein's balance independent."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint, getdate

from rahparvaz.ledger_reports.core import (
	add_display_values,
	amount,
	get_postings,
	validate_common_filters,
	validate_tafsili,
)
from rahparvaz.ledger_reports.presentation import add_account_values, get_ledger_columns
from rahparvaz.tafsili.reporting import get_max_layers


def execute(filters):
	filters = validate_common_filters(filters)
	validate_tafsili(filters)
	show_summary_rows = cint(filters.get("show_tafsili_summary_rows", 0))
	# Opening and movement use identical company, Finance Book and dimensions.
	opening_start = filters.from_date if filters.get("disable_opening_balance_calculation") else "1900-01-01"
	entries = get_postings(filters, from_date=opening_start, tafsili_leaf=filters.get("tafsili_leaf"))
	add_display_values(entries, filters.company)
	selected_leaf = filters.get("tafsili_leaf")
	leaf_by_allocation = {} if selected_leaf else _get_group_leaves(entries, filters)
	for entry in entries:
		entry["selected_tafsili_leaf"] = selected_leaf or leaf_by_allocation.get(entry.tafsili_allocation)
		if not entry.selected_tafsili_leaf:
			frappe.throw(_("A selected Tafsili posting has no matching Tafsili account."))
	if not filters.get("show_remarks"):
		for entry in entries:
			entry["remarks"] = None
	from_date = getdate(filters.from_date)
	currency = filters.get("presentation_currency") or frappe.db.get_value("Company", filters.company, "default_currency")
	by_account = defaultdict(lambda: {"opening": amount(0), "lines": []})
	for entry in entries:
		group = by_account[(entry.selected_tafsili_leaf, entry.account)]
		if entry.posting_date < from_date or (
			entry.is_opening == "Yes"
			and not filters.get("show_opening_entries")
			and not filters.get("disable_opening_balance_calculation")
		):
			group["opening"] += amount(entry.debit) - amount(entry.credit)
		else:
			group["lines"].append(entry)

	account_codes = dict(frappe.get_all(
		"Account", filters={"company": filters.company},
		fields=["name", "account_number"], as_list=True, limit_page_length=0,
	))
	leaf_ids = {leaf for leaf, _account in by_account}
	leaves = {
		leaf.name: leaf for leaf in frappe.get_all(
			"Tafsili Leaf", filters={"company": filters.company, "name": ("in", list(leaf_ids))},
			fields=["name", "full_code", "leaf_title"], limit_page_length=0,
		)
	} if leaf_ids else {}
	rows = []
	previous_leaf = None
	for leaf, account in sorted(
		by_account,
		key=lambda key: (
			(leaves[key[0]].full_code or "") if key[0] in leaves else "",
			account_codes.get(key[1]) or "", key[1],
		),
	):
		if not selected_leaf and leaf != previous_leaf:
			identity = leaves.get(leaf)
			rows.append({
				"ledger_row_type": "tafsili_section",
				"account_title": "تفصیلی: {0} - {1}".format(
					identity.full_code or "", identity.leaf_title or ""
				) if identity else "تفصیلی",
				"selected_tafsili_leaf": leaf,
			})
		previous_leaf = leaf
		group = by_account[(leaf, account)]
		running = group["opening"]
		if show_summary_rows:
			rows.append(_summary_row(account, leaf, "opening", running, currency))
		movement_debit = movement_credit = amount(0)
		for entry in group["lines"]:
			entry["voucher_type_title"] = _(entry.voucher_type)
			movement_debit += amount(entry.debit)
			movement_credit += amount(entry.credit)
			running += amount(entry.debit) - amount(entry.credit)
			entry["company_currency"] = currency
			entry["balance_debit"], entry["balance_credit"] = _balance_sides(running)
			entry["balance"] = float(running)
			rows.append(entry)
		if show_summary_rows:
			closing = _summary_row(account, leaf, "closing", running, currency)
			closing["debit"] = float(movement_debit)
			closing["credit"] = float(movement_credit)
			rows.append(closing)
	add_account_values(rows, filters.company)
	return get_columns(get_max_layers(filters.company), filters), rows


def _balance_sides(net):
	return float(max(net, amount(0))), float(max(-net, amount(0)))


def _summary_row(account, leaf, kind, net, currency):
	debit, credit = _balance_sides(net)
	return {
		"account": account,
		"selected_tafsili_leaf": leaf,
		"ledger_row_type": kind,
		"remarks": "مانده اول دوره" if kind == "opening" else "جمع گردش و مانده پایان دوره",
		"balance_debit": debit,
		"balance_credit": credit,
		"balance": float(net),
		"company_currency": currency,
		"presentation_currency": currency,
	}


def get_columns(max_layers, filters=None):
	return get_ledger_columns(max_layers, currency_field="presentation_currency", filters=filters)


def _get_group_leaves(entries, filters):
	"""Resolve one selected-group leaf for each allocation without multiplying GL rows."""
	allocations = list({entry.tafsili_allocation for entry in entries if entry.tafsili_allocation})
	by_allocation = defaultdict(set)
	for start in range(0, len(allocations), 500):
		conditions = {
			"parent": ("in", allocations[start : start + 500]),
			"tafsili_group": filters.tafsili_group,
		}
		if filters.get("layer_number"):
			conditions["layer_number"] = filters.layer_number
		for detail in frappe.get_all(
			"Tafsili Allocation Detail", filters=conditions,
			fields=["parent", "tafsili_leaf"], limit_page_length=0,
		):
			by_allocation[detail.parent].add(detail.tafsili_leaf)
	if any(len(leaves) != 1 for leaves in by_allocation.values()):
		frappe.throw(_(
			"Some postings contain multiple Tafsili accounts from this group. "
			"Select a Tafsili layer or a specific Tafsili account to avoid double counting."
		))
	return {allocation: next(iter(leaves)) for allocation, leaves in by_allocation.items()}
