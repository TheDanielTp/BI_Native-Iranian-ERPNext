"""The data of the accounting document print (سند حسابداری): the ledger rows of a numbered voucher with account codes, Tafsili codes
and titles, party, cost center and the totals."""

import frappe

from rahparvaz.tafsili import settings
from rahparvaz.tafsili.leaves import leaf_labels


def document_rows(voucher_type, voucher_no):
	"""{"rows": [...], "debit": total, "credit": total} for the voucher's own ledger rows, in posting order.

	A cancelled voucher (باطل) prints the rows it posted. ERPNext's cancellation marks them cancelled and adds reversing
	rows remarked "On cancellation of <voucher>" (or keeps both live, with the immutable ledger); those are left out.
	"""
	frappe.has_permission(voucher_type, "read", voucher_no, throw=True)
	columns = settings.layer_fieldnames()
	rows = frappe.db.sql(
		f"""select gl.account, acc.account_number, acc.account_name, gl.party_type, gl.party, gl.cost_center, gl.project, gl.debit, gl.credit,
		gl.remarks, {", ".join(f"gl.`{column}`" for column in columns)}
		from `tabGL Entry` gl inner join `tabAccount` acc on acc.name = gl.account
		where gl.voucher_type = %s and gl.voucher_no = %s and ifnull(gl.remarks, '') != concat('On cancellation of ', gl.voucher_no)
		order by gl.creation, gl.name""",  # nosec B608 - column names come from settings
		(voucher_type, voucher_no),
		as_dict=True,
	)
	labels = leaf_labels([row[column] for row in rows for column in columns])
	for row in rows:
		row["tafsili"] = [
			labels[row[column]] for column in columns if row.get(column) and row[column] in labels
		]
	return {
		"rows": rows,
		"debit": round(sum(row.debit for row in rows), 6),
		"credit": round(sum(row.credit for row in rows), 6),
	}
