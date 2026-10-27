"""Transactional acceptance probes for the development accounting ledger.

The probes use the approved sample company and roll back all generated records.
They report missing Tafsili rather than concealing it behind a passing GL total.
"""

from collections import Counter
from decimal import Decimal

import frappe
from frappe.utils import nowdate

from rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger import (
	execute as accounting_ledger,
)
from rahparvaz.tafsili.convert import set_account_layers
from rahparvaz.tafsili.sample_data import (
	COMPANY,
	INTER_COMPANY,
	TAFSILI_FIELDS,
	_account_by_number,
	_carried,
	_create_sample_purchase_invoice,
	_create_sample_sales_invoice,
	_group_names,
	_leaf_names,
	_transaction_master_names,
	get_or_create_allocation,
)


def _amount(value):
	return Decimal(str(value or 0))


def _check_voucher(voucher):
	posted = frappe.get_all(
		"GL Entry",
		filters={
			"company": COMPANY,
			"voucher_type": voucher.doctype,
			"voucher_no": voucher.name,
			"is_cancelled": 0,
		},
		fields=["name", "account", "debit", "credit", *TAFSILI_FIELDS],
		limit_page_length=0,
	)
	assert posted, f"No GL postings for {voucher.doctype} {voucher.name}"
	_, report_rows = accounting_ledger(
		{
			"company": COMPANY,
			"from_date": voucher.posting_date,
			"to_date": voucher.posting_date,
			"voucher_no": voucher.name,
			"include_default_book_entries": 1,
			"show_voucher_totals": 1,
		}
	)[:2]
	visible = [row for row in report_rows if row.get("gl_entry")]
	assert Counter(row.gl_entry for row in visible) == Counter(row.name for row in posted)
	for side in ("debit", "credit"):
		assert sum((_amount(row.get(side)) for row in visible), Decimal(0)) == sum(
			(_amount(row.get(side)) for row in posted), Decimal(0)
		)
	_, tafsili_rows = accounting_ledger(
		{
			"company": COMPANY,
			"from_date": voucher.posting_date,
			"to_date": voucher.posting_date,
			"voucher_no": voucher.name,
			"tafsili_group": _group_names()["people"],
			"include_default_book_entries": 1,
		}
	)[:2]
	return {
		"voucher": voucher.name,
		"postings": len(posted),
		"debit": str(sum((_amount(row.debit) for row in posted), Decimal(0))),
		"credit": str(sum((_amount(row.credit) for row in posted), Decimal(0))),
		"people_tafsili_postings": sum(bool(row.get("gl_entry")) for row in tafsili_rows),
		"missing_tafsili_accounts": sorted({row.account for row in posted if not _carried(row)}),
	}


def run_automatic_voucher_probe():
	"""Create real invoices and a payment, reconcile each against the report, roll back."""
	frappe.db.savepoint("iranian_ledger_auto_voucher_probe")
	try:
		accounts = {
			"cash": _account_by_number("110202"),
			"receivable": _account_by_number("110203"),
			"payable": _account_by_number("210101"),
			"income": _account_by_number("410101"),
			"expense": _account_by_number("510101"),
		}
		masters = _transaction_master_names()
		sales = _create_sample_sales_invoice(masters["customer"], accounts, masters, 1000)
		purchase = _create_sample_purchase_invoice(masters["supplier"], accounts, masters)
		evidence = {
			"sales_invoice": _check_voucher(sales),
			"purchase_invoice": _check_voucher(purchase),
		}
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		payment = get_payment_entry(
			"Sales Invoice",
			sales.name,
			bank_account=accounts["cash"],
			reference_date=nowdate(),
		)
		payment.insert(ignore_permissions=True)
		# A Payment Entry has no Tafsili screen yet, so it cannot supply a mandatory layer of the
		# receivable: the GL-level rule refuses it instead of posting an incomplete entry.
		try:
			payment.submit()
		except frappe.ValidationError as exc:
			assert "mandatory" in str(exc), str(exc)
			evidence["payment_entry"] = (
				"refused: the receivable needs a Tafsili account the entry cannot carry"
			)
		else:
			raise AssertionError("A Payment Entry without the mandatory Tafsili layer was posted")
		evidence["required_account_allocations"] = {
			kind: [
				row.account
				for row in frappe.get_all(
					"GL Entry",
					filters={
						"company": COMPANY,
						"voucher_type": doc.doctype,
						"voucher_no": doc.name,
						"is_cancelled": 0,
						"account": ("in", [accounts["receivable"], accounts["payable"]]),
						"tafsili_1": ("is", "not set"),
					},
					fields=["account"],
					limit_page_length=0,
				)
			]
			for kind, doc in (("sales_invoice", sales), ("purchase_invoice", purchase))
		}
		return evidence
	finally:
		frappe.db.rollback(save_point="iranian_ledger_auto_voucher_probe")


def run_sales_invoice_tafsili_probe():
	"""Prove required, account-specific Tafsili on an automatic sales posting."""
	for doctype, fieldname in (
		("Sales Invoice", "receivable_tafsili_1"),
		("Sales Invoice Item", "tafsili_1"),
		("Sales Taxes and Charges", "tafsili_1"),
		("Purchase Invoice", "payable_tafsili_1"),
	):
		assert frappe.get_meta(doctype).get_field(fieldname), (doctype, fieldname)
	frappe.db.savepoint("sales_invoice_tafsili_probe")
	try:
		accounts = {
			"receivable": _account_by_number("110203"),
			"income": _account_by_number("410101"),
			"expense": _account_by_number("510101"),
		}
		masters = _transaction_master_names()
		try:
			_create_sample_sales_invoice(
				masters["customer"],
				accounts,
				masters,
				1000,
				receivable_allocation=None,
			)
		except Exception as exc:
			assert "mandatory" in str(exc), str(exc)
		else:
			raise AssertionError("A sales invoice without mandatory receivable Tafsili was posted")
		frappe.db.rollback(save_point="sales_invoice_tafsili_probe")
		frappe.db.savepoint("sales_invoice_tafsili_probe")

		invoice = _create_sample_sales_invoice(masters["customer"], accounts, masters, 1000)
		carried = _carried({field: invoice.get(f"receivable_{field}") for field in TAFSILI_FIELDS})
		posted = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Sales Invoice", "voucher_no": invoice.name, "is_cancelled": 0},
			fields=["name", "account", "debit", "credit", *TAFSILI_FIELDS],
		)
		assert len(posted) == 2, posted
		assert _carried(next(row for row in posted if row.account == accounts["receivable"])) == carried
		assert not _carried(next(row for row in posted if row.account == accounts["income"]))
		assert sum(_amount(row.debit) for row in posted) == sum(_amount(row.credit) for row in posted)
		ledger = _check_voucher(invoice)
		assert ledger["people_tafsili_postings"] == 1, ledger

		# A leaf of a group the receivable does not take is refused.
		try:
			_create_sample_sales_invoice(
				masters["customer"],
				accounts,
				masters,
				1000,
				receivable_allocation=get_or_create_allocation(
					COMPANY,
					_account_by_number("110103"),
					{"1": _leaf_names()["contract_a"]},
				)["name"],
			)
		except Exception as exc:
			assert "layer" in str(exc).lower() or "allowed" in str(exc).lower(), str(exc)
		else:
			raise AssertionError("A Tafsili account the receivable does not accept was posted")

		income = frappe.get_doc("Account", accounts["income"])
		set_account_layers(
			income,
			[
				{
					"layer_number": 1,
					"mandatory": 1,
					"restriction_type": "Entire Group",
					"tafsili_group": _group_names()["people"],
				}
			],
		)
		income.save(ignore_permissions=True)
		item_allocations = [
			get_or_create_allocation(COMPANY, accounts["income"], {"1": _leaf_names()[person]})["name"]
			for person in ("person_a", "person_b")
		]
		multi = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": masters["customer"],
				"debit_to": accounts["receivable"],
				**{f"receivable_{field}": leaf for field, leaf in carried.items()},
				"currency": "IRR",
				"conversion_rate": 1,
				"posting_date": nowdate(),
				"due_date": nowdate(),
				"items": [
					{
						"item_code": masters["service_item"],
						"qty": 1,
						"rate": 500,
						"warehouse": masters["warehouse"],
						"income_account": accounts["income"],
						"expense_account": accounts["expense"],
						"cost_center": masters["cost_center"],
						**item_allocation,
					}
					for item_allocation in item_allocations
				],
			}
		)
		multi.insert(ignore_permissions=True, set_name=f"TAFSILI-TEST-SINV-{frappe.generate_hash(length=10)}")
		multi.submit()
		multi_rows = frappe.get_all(
			"GL Entry",
			filters={
				"voucher_type": "Sales Invoice",
				"voucher_no": multi.name,
				"is_cancelled": 0,
			},
			fields=["account", "debit", "credit", *TAFSILI_FIELDS],
		)
		income_rows = [row for row in multi_rows if row.account == accounts["income"]]
		assert len(income_rows) == 2, multi_rows
		assert {_carried(row) for row in income_rows} == set(item_allocations)
		assert sum(_amount(row.debit) for row in multi_rows) == sum(_amount(row.credit) for row in multi_rows)
		_check_voucher(multi)
		return {
			"missing_required_rejected": True,
			"valid_receivable_propagated": True,
			"income_not_misclassified": True,
			"wrong_group_rejected": True,
			"different_item_allocations_not_merged": True,
			"report_reconciled": True,
			"posted_rows": len(posted) + len(multi_rows),
		}
	finally:
		frappe.db.rollback(save_point="sales_invoice_tafsili_probe")
