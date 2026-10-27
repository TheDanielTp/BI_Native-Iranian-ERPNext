"""Account-selected view retaining ERPNext General Ledger balance semantics."""

from collections import defaultdict

import frappe
from erpnext.accounts.report.general_ledger import general_ledger as stock
from erpnext.accounts.report.general_ledger.general_ledger import get_translated_labels_for_totals
from frappe.utils import getdate

from rahparvaz.accounting.document_kinds import drop_excluded, excluded_kinds
from rahparvaz.ledger_reports.columns import TRANSACTION_FIELDS, build_catalog, requested
from rahparvaz.ledger_reports.core import amount, validate_common_filters
from rahparvaz.ledger_reports.presentation import add_account_values, load_tafsili_columns
from rahparvaz.tafsili.reporting import add_layer_values, get_max_layers


def stock_general_ledger_within_period(filters):
	"""ERPNext's General Ledger, minus opening rows dated after the period.

	Stock selects ``posting_date in range or is_opening = 'Yes'``. With one opening
	voucher per fiscal year, later years' opening vouchers then leak into an earlier
	period's opening balance (or into its rows when "show opening entries" is on).
	The pipeline below is the stock ``execute`` using its own public functions; the
	only addition is dropping entries posted after the report's end date, which
	keeps this book consistent with the strict date range of the other views.
	"""
	account_details = {
		account.name: account for account in frappe.db.sql("select name, is_group from tabAccount", as_dict=1)
	}
	if filters.get("party"):
		filters.party = frappe.parse_json(filters.get("party"))
	stock.validate_filters(filters, account_details)
	stock.validate_party(filters)
	filters = stock.set_account_currency(filters)
	columns = stock.get_columns(filters)
	dimensions = stock.get_accounting_dimensions()
	end = getdate(filters.to_date)
	entries = [
		entry for entry in stock.get_gl_entries(filters, dimensions) if getdate(entry.posting_date) <= end
	]
	entries = drop_excluded(entries, excluded_kinds(filters))
	if filters.get("add_values_in_transaction_currency"):
		# The stock totals add these up and fail on rows that never had a value.
		for entry in entries:
			for field in TRANSACTION_FIELDS[:2]:
				entry[field] = entry.get(field) or 0
	data = stock.get_data_with_opening_closing(filters, account_details, dimensions, entries)
	return columns, stock.get_result_as_list(data, filters)


def _is_spacer_row(row):
	"""ERPNext inserts presentation-only blank rows around grouped vouchers."""
	return not any(
		row.get(field) for field in ("account", "posting_date", "voucher_no", "gl_entry", "debit", "credit")
	)


def _format_voucher_groups(rows):
	"""Style voucher subtotals like the daybook, without changing GL amounts."""
	total_label = get_translated_labels_for_totals()["total"]
	total_indices = [index for index, row in enumerate(rows) if row.get("account") == total_label]
	# ERPNext appends one report-wide total after the per-voucher totals.
	voucher_total_indices = set(total_indices[:-1])
	grand_total_index = total_indices[-1] if total_indices else None
	formatted = []
	last_posting = None
	for index, row in enumerate(rows):
		if _is_spacer_row(row):
			continue
		if row.get("gl_entry"):
			last_posting = row
		if index in voucher_total_indices:
			row["ledger_row_type"] = "voucher_total"
			row["account_title"] = "جمع ردیف‌های نمایش‌داده‌شده"
			if last_posting:
				for field in ("posting_date", "voucher_no", "voucher_type", "voucher_type_title"):
					row[field] = last_posting.get(field)
			last_posting = None
		elif index == grand_total_index:
			row["ledger_row_type"] = "grand_total"
			row["account_title"] = "جمع کل"
		formatted.append(row)
	return formatted


def _format_consolidated_vouchers(rows):
	"""Group upstream consolidated postings by voucher and add display subtotals.

	Only the presentation order and running balances change. The upstream
	consolidation and its debit/credit values remain the source of truth.
	"""
	posting_indices = [index for index, row in enumerate(rows) if row.get("gl_entry")]
	if not posting_indices:
		return rows
	first, last = posting_indices[0], posting_indices[-1]
	prefix, suffix = rows[:first], rows[last + 1 :]
	for row in suffix:
		if row.get("account") == get_translated_labels_for_totals()["total"]:
			row["ledger_row_type"] = "grand_total"
			row["account_title"] = "جمع کل"
	groups = defaultdict(list)
	for row in rows[first : last + 1]:
		key = (
			str(row.get("posting_date") or ""),
			row.get("voucher_type") or "",
			row.get("voucher_no") or "",
		)
		groups[key].append(row)

	def posting_order(key):
		# Same order as the daybook: by date, then by the voucher's first GL posting.
		# Rows without a creation stamp keep their upstream relative order.
		creations = [row.get("creation") for row in groups[key] if row.get("creation")]
		return (key[0], str(min(creations)) if creations else "", first_seen[key])

	first_seen = {key: index for index, key in enumerate(groups)}
	running_balance = amount(prefix[-1].get("balance") if prefix else 0)
	formatted = list(prefix)
	for key in sorted(groups, key=posting_order):
		voucher_rows = groups[key]
		debit = credit = amount(0)
		for row in voucher_rows:
			debit += amount(row.get("debit"))
			credit += amount(row.get("credit"))
			running_balance += amount(row.get("debit")) - amount(row.get("credit"))
			row["balance"] = float(running_balance)
			formatted.append(row)
		last_row = voucher_rows[-1]
		formatted.append(
			{
				"ledger_row_type": "voucher_total",
				"posting_date": last_row.get("posting_date"),
				"voucher_type": last_row.get("voucher_type"),
				"voucher_type_title": last_row.get("voucher_type_title"),
				"voucher_no": last_row.get("voucher_no"),
				"account_title": "جمع ردیف‌های نمایش‌داده‌شده",
				"debit": float(debit),
				"credit": float(credit),
				"balance": float(running_balance),
				"presentation_currency": last_row.get("presentation_currency"),
			}
		)
	return formatted + list(suffix)


def _mark_summary_rows(rows):
	"""Give stock opening, totals and closing rows the shared ledger styling."""
	labels = get_translated_labels_for_totals()
	total_indices = [
		index
		for index, row in enumerate(rows)
		if row.get("account") == labels["total"] and not row.get("ledger_row_type")
	]
	last_total = total_indices[-1] if total_indices else None
	for index, row in enumerate(rows):
		if row.get("ledger_row_type"):
			continue
		if row.get("account") == labels["opening"]:
			row["ledger_row_type"] = "opening"
		elif row.get("account") == labels["closing"]:
			row["ledger_row_type"] = "closing"
		elif index in total_indices:
			row["ledger_row_type"] = "grand_total" if index == last_total else "account_total"
	return rows


def _labels_to_remarks(rows):
	"""Opening, total and closing labels live in the description column.

	That column cannot be hidden in this book, whereas the account columns can.
	ERPNext's own Persian wording for them ("اختتامیه (افتتاحیه + کل)", where اختتامیه
	means a closing *document*) is replaced by the terms the Kol and Tafsili books use.
	"""
	stock_labels = get_translated_labels_for_totals()
	wording = {
		stock_labels["opening"].strip("'"): "مانده اول دوره",
		stock_labels["total"].strip("'"): "جمع گردش دوره",
		stock_labels["closing"].strip("'"): "مانده پایان دوره",
	}
	for row in rows:
		if row.get("ledger_row_type") and not row.get("gl_entry"):
			label = row.get("remarks") or row.get("account_title") or ""
			row["remarks"] = wording.get(label, label)
			row["account_title"] = ""
			row["account_code"] = ""
	return rows


def execute(filters):
	filters = validate_common_filters(filters)
	max_layers = get_max_layers(filters.company)
	consolidated = filters.get("categorize_by") == "Categorize by Voucher (Consolidated)"
	columns = build_catalog("Moein", 0 if consolidated else max_layers)
	# The column editor replaced these checkboxes: dimensions and descriptions are
	# always read (the stock grouping keeps its default), transaction-currency
	# values only when the user asked for those columns.
	filters["include_dimensions"] = 1
	filters["show_remarks"] = 1
	filters["add_values_in_transaction_currency"] = int(requested("Moein", columns, TRANSACTION_FIELDS))
	_, rows = stock_general_ledger_within_period(filters)
	if not consolidated:
		load_tafsili_columns(rows, filters.company)
		add_layer_values(rows, max_layers, split_code_and_title=True)
	add_account_values(rows, filters.company)
	if filters.get("categorize_by") == "Categorize by Voucher":
		rows = _format_voucher_groups(rows)
	if consolidated:
		rows = _format_consolidated_vouchers(rows)
		rows = _labels_to_remarks(_mark_summary_rows(rows))
		return (
			columns,
			rows,
			(
				"ردیف‌های تجمیعی سند ممکن است چند تفصیلی متفاوت را دربر گیرند. "
				"ستون‌های تفصیلی در این حالت نمایش داده نمی‌شوند. برای نمایش لایه‌های تفصیلی، "
				"حالت بدون دسته‌بندی یا دسته‌بندی غیرتجمیعی را انتخاب کنید."
			),
		)
	return columns, _labels_to_remarks(_mark_summary_rows(rows))
