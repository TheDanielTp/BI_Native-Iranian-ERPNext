"""Advice about accounts that ERPNext itself posts to (round-off, exchange gain/loss, write-off, stock adjustment ...).

The rows ERPNext builds for such an account carry no party, and often no cost center or project, so a layer that is
mandatory there and has nothing to fill it would refuse the whole document. The company decides what an account
needs; this only says what the choice would do. Advisory: it never blocks.
"""

import frappe
from frappe import _

# Company fields that name accounts people post to by hand, where a party or a cost center is normally present.
ORDINARY = {
	"default_receivable_account",
	"default_payable_account",
	"default_cash_account",
	"default_bank_account",
	"default_income_account",
	"default_expense_account",
	"default_inventory_account",
	"default_advance_received_account",
	"default_advance_paid_account",
	"default_employee_advance_account",
	"default_payroll_payable_account",
}


def system_account_labels(account):
	"""The labels of the Company default-account fields that name ``account`` (round-off, exchange gain/loss ...)."""
	company = frappe.db.get_value("Account", account, "company")
	if not company:
		return []
	meta = frappe.get_meta("Company")
	fields = [
		df
		for df in meta.fields
		if df.fieldtype == "Link" and df.options == "Account" and df.fieldname not in ORDINARY
	]
	if not fields:
		return []
	values = frappe.db.get_value("Company", company, [df.fieldname for df in fields], as_dict=True) or {}
	return [_(df.label or df.fieldname) for df in fields if values.get(df.fieldname) == account]


def layer_risks(account, layers=None):
	"""Messages for the layers of ``account`` that a system-built row could not satisfy (empty when none)."""
	from rahparvaz.tafsili import layers as rules

	layers = rules.get_layers(account) if layers is None else layers
	risky = [
		number
		for number, layer in sorted(layers.items())
		if layer.mandatory and not layer.default_leaf and layer.policy() == rules.REFUSE
	]
	if not risky:
		return []
	labels = system_account_labels(account)
	if not labels:
		return []
	return [
		_(
			"{0} is the company's {1}: rows ERPNext builds for it carry no party, so mandatory layer {2} would refuse the "
			"document unless the layer has a default Tafsili account (with the setting to use it) or is optional."
		).format(account, ", ".join(labels), ", ".join(str(number) for number in risky))
	]


def system_account_risks(company):
	"""[(account, message)] for every system account of the company whose layers could refuse a system row."""
	from rahparvaz.tafsili import layers as rules

	rows = []
	for account in frappe.get_all(
		"Account Tafsili Layer",
		filters={"parenttype": "Account"},
		pluck="parent",
		distinct=True,
		limit_page_length=0,
	):
		if frappe.db.get_value("Account", account, "company") != company:
			continue
		rules.clear_cache(account)
		for message in layer_risks(account):
			rows.append((account, message))
	return rows
