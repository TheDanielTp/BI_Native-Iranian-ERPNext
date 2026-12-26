"""HK-T2a: the cheques registered before the new details existed get them: short-term, normal, the account that holds them, and
the supplier an endorsed one went to (named by its endorsement's voucher)."""

import frappe

from rahparvaz.cheque import ENDORSED, NORMAL, SHORT_TERM, is_open, vouchers


def execute():
	for cheque in frappe.get_all(
		"Cheque",
		filters={"docstatus": 1},
		fields=["name", "company", "cheque_type", "status", "term", "nature", "held_in", "endorsed_to"],
	):
		values = {}
		if not cheque.term:
			values["term"] = SHORT_TERM
		if not cheque.nature:
			values["nature"] = NORMAL
		if not cheque.held_in and is_open(cheque.cheque_type, cheque.status):
			held_in = _account(cheque)
			if held_in:
				values["held_in"] = held_in
		if cheque.status == ENDORSED and not cheque.endorsed_to:
			values["endorsed_to"] = _supplier(cheque.name)
		if values:
			frappe.db.set_value("Cheque", cheque.name, values, update_modified=False)


def _account(cheque):
	"""From the voucher of its last step, otherwise from Cheque Settings; None when neither says (the next step then asks)."""
	history = frappe.get_all(
		"Cheque History",
		filters={"parent": cheque.name, "parenttype": "Cheque", "undone": 0, "voucher_no": ["is", "set"]},
		fields=["voucher_type", "voucher_no"],
		order_by="idx desc",
		limit=1,
	)
	side = "debit" if cheque.cheque_type == "Received" else "credit"
	if history:
		accounts = frappe.get_all(
			"GL Entry",
			filters={
				"voucher_type": history[0].voucher_type,
				"voucher_no": history[0].voucher_no,
				"is_cancelled": 0,
				side: [">", 0],
			},
			pluck="account",
			distinct=True,
		)
		if len(accounts) == 1:
			return accounts[0]
	try:
		return vouchers.account_for(cheque.company, cheque.status, cheque.term)
	except frappe.ValidationError:
		frappe.clear_last_message()


def _supplier(name):
	voucher = frappe.get_all(
		"Cheque History",
		filters={"parent": name, "parenttype": "Cheque", "to_status": ENDORSED, "undone": 0},
		pluck="voucher_no",
		order_by="idx desc",
		limit=1,
	)
	if not voucher:
		return None
	return frappe.db.get_value(
		"Journal Entry Account", {"parent": voucher[0], "party_type": "Supplier"}, "party"
	)
