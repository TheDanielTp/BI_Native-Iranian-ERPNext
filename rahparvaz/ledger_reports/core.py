"""Posted-GL selection and presentation shared by the Iranian ledgers.

The source of truth remains GL Entry.  In particular, a Journal Entry document is
not required: invoices, payments, stock and other submitted transactions appear
as soon as they have posted GL rows.
"""

from decimal import Decimal

import frappe
from erpnext.accounts.report import utils as report_utils
from erpnext.accounts.report.general_ledger.general_ledger import get_conditions
from erpnext.accounts.report.utils import convert_to_presentation_currency, get_currency
from frappe import _
from frappe.utils import cint, flt, getdate

from rahparvaz.accounting.document_kinds import excluded_kinds, exclusion_sql
from rahparvaz.ledger_reports.presentation import add_account_values
from rahparvaz.tafsili import settings as tafsili_settings
from rahparvaz.tafsili.reporting import add_layer_values, get_max_layers


def amount(value):
	"""Keep arithmetic independent of float summation order until report output."""
	return Decimal(str(value or 0))


def validate_common_filters(filters):
	filters = frappe._dict(filters or {})
	for fieldname in ("company", "from_date", "to_date"):
		if not filters.get(fieldname):
			frappe.throw(_("{0} is required.").format(_(fieldname.replace("_", " ").title())))
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("You do not have permission to read accounting entries."), frappe.PermissionError)
	frappe.get_doc("Company", filters.company).check_permission("read")
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date cannot be after To Date."))

	for fieldname in ("account", "party", "cost_center", "project"):
		value = filters.get(fieldname)
		if isinstance(value, str):
			value = frappe.parse_json(value) if value.startswith("[") else [value]
			filters[fieldname] = value
	if filters.get("account"):
		for account in filters.account:
			if frappe.db.get_value("Account", account, "company") != filters.company:
				frappe.throw(_("Account does not belong to the selected company: {0}").format(account))
	if filters.get("finance_book") and filters.get("include_default_book_entries"):
		default_book = frappe.db.get_value("Company", filters.company, "default_finance_book")
		if default_book and filters.finance_book != default_book:
			frappe.throw(_("To use a different finance book, uncheck Include Default FB Entries."))
	return filters


def validate_tafsili(filters):
	leaf = filters.get("tafsili_leaf")
	group = filters.get("tafsili_group")
	if not leaf and not group:
		frappe.throw(_("Select a Tafsili group or account."))
	if group and frappe.db.get_value("Tafsili Group", group, "company") != filters.company:
		frappe.throw(_("Tafsili group does not belong to the selected company."))
	identity = None
	if leaf:
		identity = frappe.db.get_value("Tafsili Leaf", leaf, ["company", "tafsili_group"], as_dict=True)
		if not identity or identity.company != filters.company:
			frappe.throw(_("Tafsili account does not belong to the selected company."))
		if group and group != identity.tafsili_group:
			frappe.throw(_("The selected Tafsili account does not belong to this Tafsili group."))
	if filters.get("layer_number"):
		try:
			layer = int(filters.layer_number)
		except (TypeError, ValueError):
			frappe.throw(_("Invalid Tafsili layer."))
		if layer < 1 or layer > get_max_layers(filters.company):
			frappe.throw(_("Invalid Tafsili layer."))
		filters.layer_number = layer
	return identity


def get_postings(filters, *, from_date=None, to_date=None, tafsili_leaf=None):
	"""Apply ERPNext's GL conditions plus a same-detail Tafsili predicate.

	An explicit date bound is required because upstream intentionally reads older
	rows for opening-balance calculations when filtering on an account or party.
	All extra SQL values are parameterized; the dimension clauses and row-level
	match conditions come from ERPNext itself.
	"""
	query_filters = frappe._dict(filters.copy())
	query_filters.company_fb = frappe.db.get_value("Company", query_filters.company, "default_finance_book")
	if from_date is not None:
		query_filters.from_date = from_date
	if to_date is not None:
		query_filters.to_date = to_date
	query_filters.range_start = getdate(query_filters.from_date)
	query_filters.range_end = getdate(query_filters.to_date)
	# get_conditions expands account and cost-center subtrees on its own copy.
	conditions = get_conditions(query_filters)
	layer_columns = tafsili_settings.layer_fieldnames()
	condition_tail = _tafsili_conditions(query_filters, tafsili_leaf, layer_columns)

	condition_tail += _journal_conditions(query_filters)
	# Opening, closing and account-closing documents the user asked to leave out.
	condition_tail += exclusion_sql(excluded_kinds(query_filters))

	from rahparvaz.ledger_reports.presentation import get_visible_dimensions

	dimension_fields = ", ".join(
		[dimension.fieldname for dimension in get_visible_dimensions()] + list(layer_columns)
	)
	extra_fields = f", {dimension_fields}" if dimension_fields else ""
	# Match the stock report's Accounts Settings limit on long remarks.
	remarks_length = cint(frappe.get_single_value("Accounts Settings", "general_ledger_remarks_length"))
	remarks_field = f"substr(remarks, 1, {remarks_length}) as remarks" if remarks_length > 0 else "remarks"
	# is_reversal: ERPNext writes this exact remark on the counter-entries it creates
	# when a voucher is cancelled, which is the only marker separating them from the
	# original (also is_cancelled) lines.
	entries = frappe.db.sql(
		f"""select name as gl_entry, posting_date, account, party_type, party,
			voucher_type, voucher_subtype, voucher_no, against, against_voucher,
			against_voucher_type, voucher_detail_no, debit, credit, debit_in_account_currency,
			credit_in_account_currency, debit_in_transaction_currency,
			credit_in_transaction_currency, transaction_currency,
			account_currency, cost_center, project,
			is_opening, creation, {remarks_field}, is_cancelled,
			(is_cancelled = 1 and remarks = concat('On cancellation of ', voucher_no)) as is_reversal
			{extra_fields}
		from `tabGL Entry`
		where company = %(company)s {conditions}
			and posting_date between %(range_start)s and %(range_end)s
			{condition_tail}
		order by posting_date, voucher_type, voucher_no, creation, name""",  # nosec B608
		query_filters,
		as_dict=True,
	)
	order_postings(entries)
	currency = get_currency(filters)
	if currency["presentation_currency"] != currency["company_currency"]:
		# ERPNext's converter falls back to a rate of 1 when none is available.
		# That would silently relabel Rial amounts as another currency.
		rate = report_utils.get_exchange_rate(
			currency["presentation_currency"],
			currency["company_currency"],
			currency["report_date"],
		)
		if not rate or rate <= 0:
			frappe.throw(_("No exchange rate is available for the selected presentation currency."))
		entries = convert_to_presentation_currency(entries, currency, filters)
	for entry in entries:
		entry["presentation_currency"] = currency["presentation_currency"]
	return entries


def _tafsili_conditions(query_filters, tafsili_leaf, layer_columns):
	"""Postings carrying the selected Tafsili account, or any account of the selected group.

	A layer is a column of the GL row, so "in layer 2" is a test on that one column; without a
	layer the test is any of them. The group test goes through the leaf's group.
	"""
	if not tafsili_leaf and not query_filters.get("tafsili_group"):
		return ""
	columns = layer_columns
	if query_filters.get("layer_number"):
		columns = [f"tafsili_{int(query_filters.layer_number)}"]
		if columns[0] not in layer_columns:
			return " and 1 = 0"
	if tafsili_leaf:
		query_filters.selected_tafsili_leaf = tafsili_leaf
		tests = [f"`tabGL Entry`.`{column}` = %(selected_tafsili_leaf)s" for column in columns]
	else:
		tests = [
			f"`tabGL Entry`.`{column}` in (select name from `tabTafsili Leaf` where tafsili_group = %(tafsili_group)s)"
			for column in columns
		]
	return " and (" + " or ".join(tests) + ")"


def _journal_conditions(query_filters):
	"""Line-level Journal filters, all parameterized; unset filters add nothing."""
	conditions = ""
	if query_filters.get("remarks_search"):
		backslash = "\\"
		escaped = str(query_filters.remarks_search).strip()
		for special in (backslash, "%", "_"):
			escaped = escaped.replace(special, backslash + special)
		query_filters.remarks_search_like = f"%{escaped}%"
		# MariaDB reads '\\' as one backslash, the declared LIKE escape character.
		conditions += " and remarks like %(remarks_search_like)s escape '" + backslash * 2 + "'"
	if query_filters.get("recorded_by"):
		conditions += " and `tabGL Entry`.owner = %(recorded_by)s"
	if flt(query_filters.get("min_amount")):
		conditions += " and greatest(debit, credit) >= %(min_amount)s"
	if flt(query_filters.get("max_amount")):
		conditions += " and greatest(debit, credit) <= %(max_amount)s"
	return conditions


def order_postings(entries):
	"""Keep each voucher contiguous in deterministic first-posting order.

	Imported GL rows may lack voucher_detail_no; in that case source-line order
	cannot be recovered, and creation/name is the stable posting order.
	"""
	first_posting = {}
	for entry in entries:
		key = (entry.posting_date, entry.voucher_type, entry.voucher_no)
		first_posting[key] = min(first_posting.get(key, entry.creation), entry.creation)
	entries.sort(
		key=lambda entry: (
			entry.posting_date,
			first_posting[(entry.posting_date, entry.voucher_type, entry.voucher_no)],
			entry.voucher_type or "",
			entry.voucher_no or "",
			entry.creation,
			entry.gl_entry,
		)
	)
	return entries


def is_group_account(account, company):
	"""Any group account of the company, at any level of the chart (root included).

	The Kol ledger sums the postings of the whole subtree, so it does not matter
	whether the group owns posting accounts or further groups.
	"""
	identity = frappe.db.get_value("Account", account, ["company", "is_group"], as_dict=True)
	return bool(identity and identity.company == company and identity.is_group)


def add_display_values(rows, company):
	"""Enrich both ledger views with the same account and layered Tafsili labels."""
	add_layer_values(rows, get_max_layers(company), split_code_and_title=True)
	add_account_values(rows, company)
	return rows
