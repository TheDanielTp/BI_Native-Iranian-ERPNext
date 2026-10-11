"""Account-selected view retaining ERPNext General Ledger balance semantics."""

from collections import defaultdict

from erpnext.accounts.report.general_ledger.general_ledger import (
	execute as stock_general_ledger,
	get_translated_labels_for_totals,
)

from rahparvaz.ledger_reports.core import amount, validate_common_filters
from rahparvaz.ledger_reports.presentation import (
	add_account_values,
	get_ledger_columns,
	load_allocations,
)
from rahparvaz.tafsili.reporting import add_layer_values, get_max_layers


def _is_spacer_row(row):
	"""ERPNext inserts presentation-only blank rows around grouped vouchers."""
	return not any(
		row.get(field)
		for field in ("account", "posting_date", "voucher_no", "gl_entry", "debit", "credit")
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

	running_balance = amount(prefix[-1].get("balance") if prefix else 0)
	formatted = list(prefix)
	for key in sorted(groups):
		voucher_rows = groups[key]
		debit = credit = amount(0)
		for row in voucher_rows:
			debit += amount(row.get("debit"))
			credit += amount(row.get("credit"))
			running_balance += amount(row.get("debit")) - amount(row.get("credit"))
			row["balance"] = float(running_balance)
			formatted.append(row)
		last_row = voucher_rows[-1]
		formatted.append({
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
		})
	return formatted + list(suffix)


def _mark_summary_rows(rows):
	"""Give stock opening, totals and closing rows the shared ledger styling."""
	labels = get_translated_labels_for_totals()
	total_indices = [
		index for index, row in enumerate(rows)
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


def execute(filters):
	filters = validate_common_filters(filters)
	_, rows = stock_general_ledger(filters)
	max_layers = get_max_layers(filters.company)
	consolidated = filters.get("categorize_by") == "Categorize by Voucher (Consolidated)"
	columns = get_ledger_columns(
		0 if consolidated else max_layers, currency_field="presentation_currency", filters=filters
	)
	if not consolidated:
		load_allocations(rows, filters.company)
		add_layer_values(rows, max_layers, split_code_and_title=True)
	add_account_values(rows, filters.company)
	if filters.get("categorize_by") == "Categorize by Voucher":
		rows = _format_voucher_groups(rows)
	if consolidated:
		rows = _format_consolidated_vouchers(rows)
		return columns, _mark_summary_rows(rows), (
			"ردیف‌های تجمیعی سند ممکن است چند تفصیلی متفاوت را دربر گیرند. "
			"ستون‌های تفصیلی در این حالت نمایش داده نمی‌شوند. برای نمایش لایه‌های تفصیلی، "
			"حالت بدون دسته‌بندی یا دسته‌بندی غیرتجمیعی را انتخاب کنید."
		)
	return columns, _mark_summary_rows(rows)
