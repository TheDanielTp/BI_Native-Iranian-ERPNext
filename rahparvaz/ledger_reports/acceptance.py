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
from rahparvaz.tafsili.sample_data import (
	COMPANY,
	INTER_COMPANY,
	_account_by_number,
	_create_sample_purchase_invoice,
	_create_sample_sales_invoice,
	_group_names,
	_leaf_names,
	_transaction_master_names,
)


def _amount(value):
	return Decimal(str(value or 0))


def _check_voucher(voucher):
	posted = frappe.get_all(
		"GL Entry",
		filters={
			"company": COMPANY, "voucher_type": voucher.doctype,
			"voucher_no": voucher.name, "is_cancelled": 0,
		},
		fields=["name", "account", "debit", "credit", "tafsili_allocation"],
		limit_page_length=0,
	)
	assert posted, f"No GL postings for {voucher.doctype} {voucher.name}"
	_, report_rows = accounting_ledger({
		"company": COMPANY,
		"from_date": voucher.posting_date,
		"to_date": voucher.posting_date,
		"voucher_no": voucher.name,
		"include_default_book_entries": 1,
		"show_voucher_totals": 1,
	})[:2]
	visible = [row for row in report_rows if row.get("gl_entry")]
	assert Counter(row.gl_entry for row in visible) == Counter(row.name for row in posted)
	for side in ("debit", "credit"):
		assert sum((_amount(row.get(side)) for row in visible), Decimal(0)) == sum(
			(_amount(row.get(side)) for row in posted), Decimal(0)
		)
	_, tafsili_rows = accounting_ledger({
		"company": COMPANY,
		"from_date": voucher.posting_date,
		"to_date": voucher.posting_date,
		"voucher_no": voucher.name,
		"tafsili_group": _group_names()["people"],
		"include_default_book_entries": 1,
	})[:2]
	return {
		"voucher": voucher.name,
		"postings": len(posted),
		"debit": str(sum((_amount(row.debit) for row in posted), Decimal(0))),
		"credit": str(sum((_amount(row.credit) for row in posted), Decimal(0))),
		"people_tafsili_postings": sum(bool(row.get("gl_entry")) for row in tafsili_rows),
		"missing_tafsili_accounts": sorted({
			row.account for row in posted if not row.tafsili_allocation
		}),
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
			"Sales Invoice", sales.name,
			bank_account=accounts["cash"], reference_date=nowdate(),
		)
		payment.insert(ignore_permissions=True)
		payment.submit()
		evidence["payment_entry"] = _check_voucher(payment)
		evidence["required_account_allocations"] = {
			kind: [
				row.account for row in frappe.get_all(
					"GL Entry",
					filters={"company": COMPANY, "voucher_type": doc.doctype,
						"voucher_no": doc.name, "is_cancelled": 0,
						"account": ("in", [accounts["receivable"], accounts["payable"]]),
						"tafsili_allocation": ("is", "not set")},
					fields=["account"], limit_page_length=0,
				)
			] for kind, doc in (
				("sales_invoice", sales), ("purchase_invoice", purchase),
				("payment_entry", payment),
			)
		}
		return evidence
	finally:
		frappe.db.rollback(save_point="iranian_ledger_auto_voucher_probe")


def run_sales_invoice_tafsili_probe():
	"""Prove required, account-specific Tafsili on an automatic sales posting."""
	for doctype, allocation_field in (
		("Sales Invoice", "receivable_tafsili_allocation"),
		("Sales Invoice Item", "tafsili_allocation"),
		("Sales Taxes and Charges", "tafsili_allocation"),
	):
		meta = frappe.get_meta(doctype)
		assert meta.get_field(allocation_field) and not meta.get_field(allocation_field).hidden
		assert meta.get_field("select_tafsili") and not meta.get_field("select_tafsili").hidden
	assert frappe.get_meta("Sales Invoice").get_field("tafsili_allocation").hidden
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
				masters["customer"], accounts, masters, 1000, receivable_allocation=None,
			)
		except Exception as exc:
			assert "Tafsili is required" in str(exc), str(exc)
		else:
			raise AssertionError("A sales invoice without mandatory receivable Tafsili was posted")
		frappe.db.rollback(save_point="sales_invoice_tafsili_probe")
		frappe.db.savepoint("sales_invoice_tafsili_probe")

		invoice = _create_sample_sales_invoice(masters["customer"], accounts, masters, 1000)
		allocation = invoice.receivable_tafsili_allocation
		posted = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Sales Invoice", "voucher_no": invoice.name, "is_cancelled": 0},
			fields=["name", "account", "tafsili_allocation", "debit", "credit"],
		)
		assert len(posted) == 2, posted
		assert next(row for row in posted if row.account == accounts["receivable"]).tafsili_allocation == allocation
		assert next(row for row in posted if row.account == accounts["income"]).tafsili_allocation is None
		assert sum(_amount(row.debit) for row in posted) == sum(_amount(row.credit) for row in posted)
		ledger = _check_voucher(invoice)
		assert ledger["people_tafsili_postings"] == 1, ledger

		from rahparvaz.tafsili.api import get_or_create_allocation

		other_account = _account_by_number("110102")
		wrong_allocation = get_or_create_allocation(
			COMPANY, other_account, {"1": _leaf_names()["person_a"]},
			voucher_doctype="Sales Invoice",
		)["name"]
		try:
			_create_sample_sales_invoice(
				masters["customer"], accounts, masters, 1000,
				receivable_allocation=wrong_allocation,
			)
		except Exception as exc:
			assert "account" in str(exc).lower(), str(exc)
		else:
			raise AssertionError("A different account's Tafsili Allocation was accepted")

		income = frappe.get_doc("Account", accounts["income"])
		income.append("tafsili_layer_rules", {
			"layer_number": 1, "mandatory": 1,
			"restriction_type": "Entire Group", "tafsili_group": _group_names()["people"],
		})
		income.save(ignore_permissions=True)
		item_allocations = [
			get_or_create_allocation(
				COMPANY, accounts["income"], {"1": _leaf_names()[person]},
				voucher_doctype="Sales Invoice",
			)["name"] for person in ("person_a", "person_b")
		]
		multi = frappe.get_doc({
			"doctype": "Sales Invoice", "company": COMPANY,
			"customer": masters["customer"], "debit_to": accounts["receivable"],
			"receivable_tafsili_allocation": allocation, "currency": "IRR", "conversion_rate": 1,
			"posting_date": nowdate(), "due_date": nowdate(),
			"items": [{
				"item_code": masters["service_item"], "qty": 1, "rate": 500,
				"warehouse": masters["warehouse"],
				"income_account": accounts["income"], "expense_account": accounts["expense"],
				"cost_center": masters["cost_center"],
				"tafsili_allocation": item_allocation,
			} for item_allocation in item_allocations],
		})
		multi.insert(ignore_permissions=True, set_name=f"TAFSILI-TEST-SINV-{frappe.generate_hash(length=10)}")
		multi.submit()
		multi_rows = frappe.get_all("GL Entry", filters={
			"voucher_type": "Sales Invoice", "voucher_no": multi.name, "is_cancelled": 0,
		}, fields=["account", "tafsili_allocation", "debit", "credit"])
		income_rows = [row for row in multi_rows if row.account == accounts["income"]]
		assert len(income_rows) == 2, multi_rows
		assert {row.tafsili_allocation for row in income_rows} == set(item_allocations)
		assert sum(_amount(row.debit) for row in multi_rows) == sum(_amount(row.credit) for row in multi_rows)
		_check_voucher(multi)
		return {
			"missing_required_rejected": True,
			"valid_receivable_propagated": True,
			"income_not_misclassified": True,
			"wrong_account_rejected": True,
			"different_item_allocations_not_merged": True,
			"report_reconciled": True,
			"posted_rows": len(posted) + len(multi_rows),
		}
	finally:
		frappe.db.rollback(save_point="sales_invoice_tafsili_probe")


def run_restricted_user_probe():
	"""Check the report as a company-restricted Accounts User, then roll back."""
	frappe.db.savepoint("iranian_ledger_restricted_user_probe")
	previous_user = frappe.session.user
	user_id = f"ledger-probe-{frappe.generate_hash(length=12)}@example.invalid"
	try:
		user = frappe.get_doc({
			"doctype": "User", "email": user_id, "first_name": "Ledger Probe",
			"enabled": 1, "user_type": "System User", "send_welcome_email": 0,
			"roles": [{"role": "Accounts User"}],
		})
		user.insert(ignore_permissions=True)
		frappe.get_doc({
			"doctype": "User Permission", "user": user_id,
			"allow": "Company", "for_value": COMPANY,
			"apply_to_all_doctypes": 1,
	}).insert(ignore_permissions=True)
		frappe.clear_cache(user=user_id)
		frappe.set_user(user_id)
		_, rows = accounting_ledger({
			"company": COMPANY, "from_date": "2026-01-01",
			"to_date": "2027-01-01", "include_default_book_entries": 1,
	})[:2]
		own_count = sum(bool(row.get("gl_entry")) for row in rows)
		assert own_count > 0
		other_denied = False
		try:
			accounting_ledger({
				"company": INTER_COMPANY, "from_date": "2026-01-01",
				"to_date": "2027-01-01", "include_default_book_entries": 1,
			})
		except frappe.PermissionError:
			other_denied = True
		from io import BytesIO

		from openpyxl import load_workbook
		from rahparvaz.localization.report_export import _export_query

		params = dict(
			report_name="Iranian Accounting Ledger",
			filters={"company": COMPANY, "from_date": "2026-01-01",
				"to_date": "2027-01-01", "include_default_book_entries": 1},
			applied_filters={}, custom_columns=[], include_indentation=0,
			include_filters=0, visible_idx=[], ignore_visible_idx=1,
			include_hidden_columns=0,
		)
		exports = {}
		for file_format in ("CSV", "Excel"):
			_name, _extension, content = _export_query(
				frappe._dict(params | {"file_format_type": file_format}),
				{}, populate_response=False,
			)
			if file_format == "CSV":
				text = content.decode("utf-8-sig")
				assert "۱۴۰۵/۰۷/۰۷" in text and "2026-09-29" not in text
				exports[file_format] = {"jalali_date": True, "bytes": len(content)}
			else:
				cells = [cell for row in load_workbook(BytesIO(content), read_only=True).active.values
					for cell in row]
				assert "۱۴۰۵/۰۷/۰۷" in cells and "2026-09-29" not in cells
				assert any(type(cell) in (int, float) for cell in cells)
				exports[file_format] = {"jalali_date": True, "numeric_cells": True,
					"bytes": len(content)}
		other_export_denied = False
		try:
			_export_query(frappe._dict(params | {
				"file_format_type": "CSV",
				"filters": {**params["filters"], "company": INTER_COMPANY},
			}), {}, populate_response=False)
		except frappe.PermissionError:
			other_export_denied = True
		return {"own_postings": own_count, "other_company_denied": other_denied,
			"other_company_export_denied": other_export_denied, "exports": exports}
	finally:
		frappe.set_user(previous_user)
		frappe.db.rollback(save_point="iranian_ledger_restricted_user_probe")
		frappe.clear_cache(user=user_id)


def check_probe_cleanup():
	"""Confirm the temporary acceptance records did not persist."""
	return {
		"sales_invoices": frappe.db.count("Sales Invoice", {
			"name": ("like", "TAFSILI-TEST-SINV-%")}),
		"purchase_invoices": frappe.db.count("Purchase Invoice", {
			"name": ("like", "TAFSILI-TEST-PINV-%")}),
		"restricted_users": frappe.db.count("User", {
			"name": ("like", "ledger-probe-%@example.invalid")}),
	}
