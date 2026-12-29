"""The data of the accounting document print (سند حسابداری): the description of a numbered voucher, its ledger rows with account codes,
Tafsili codes and titles, party, cost center and the totals, and its memorandum rows (انتظامی) with their own totals."""

import frappe

from rahparvaz.memorandum import posting as memorandum
from rahparvaz.tafsili import settings
from rahparvaz.tafsili.leaves import leaf_labels

# Where a voucher keeps its description, in the order they are tried.
DESCRIPTION_FIELDS = ("user_remark", "remarks", "remark")


def document_rows(voucher_type, voucher_no):
	"""{"rows": [...], "debit": total, "credit": total} for the voucher's own ledger rows, in posting order, the same three
	named ``memorandum_...`` for its memorandum rows, which are outside the general ledger and never in its totals, and the
	voucher's ``description``.

	A cancelled voucher (باطل) prints the rows it posted. ERPNext's cancellation marks them cancelled and adds reversing
	rows remarked "On cancellation of <voucher>" (or keeps both live, with the immutable ledger); those are left out.
	Its memorandum rows are only flagged, so there is nothing to leave out of them.
	"""
	frappe.has_permission(voucher_type, "read", voucher_no, throw=True)
	columns = settings.layer_fieldnames()
	rows = frappe.db.sql(
		f"""select gl.account, acc.account_number, acc.account_name, gl.party_type, gl.party, gl.cost_center, gl.project, gl.debit, gl.credit,
		gl.account_currency, gl.debit_in_account_currency, gl.credit_in_account_currency, gl.remarks, {", ".join(f"gl.`{column}`" for column in columns)}
		from `tabGL Entry` gl inner join `tabAccount` acc on acc.name = gl.account
		where gl.voucher_type = %s and gl.voucher_no = %s and ifnull(gl.remarks, '') != concat('On cancellation of ', gl.voucher_no)
		order by gl.creation, gl.name""",  # nosec B608 - column names come from settings
		(voucher_type, voucher_no),
		as_dict=True,
	)
	memorandum_rows = memorandum.voucher_rows(voucher_type, voucher_no)
	texts = description_fields(voucher_type)
	voucher = frappe.db.get_value(voucher_type, voucher_no, texts, as_dict=True) if texts else None
	return {
		"description": description_of(voucher or {}),
		"rows": with_tafsili_labels(rows),
		"debit": _total(rows, "debit"),
		"credit": _total(rows, "credit"),
		"memorandum_rows": with_tafsili_labels(memorandum_rows),
		"memorandum_debit": _total(memorandum_rows, "debit"),
		"memorandum_credit": _total(memorandum_rows, "credit"),
	}


def _total(rows, side):
	return round(sum(row[side] for row in rows), 6)


def description_fields(voucher_type):
	"""The fields of a voucher type that may hold its description (``description_of``)."""
	meta = frappe.get_meta(voucher_type)
	return [field for field in DESCRIPTION_FIELDS if meta.has_field(field)]


def description_of(voucher):
	"""A voucher's own description: the first of its ``description_fields`` that is filled."""
	texts = ((voucher.get(field) or "").strip() for field in DESCRIPTION_FIELDS)
	return next(filter(None, texts), "")


def with_tafsili_labels(rows):
	"""The rows, each with ``tafsili``: the code and title of its Tafsili accounts in the order of the layers."""
	columns = settings.layer_fieldnames()
	labels = leaf_labels([row[column] for row in rows for column in columns if row.get(column)])
	for row in rows:
		row["tafsili"] = [labels[row[column]] for column in columns if row.get(column) in labels]
	return rows
