"""Repeatable test-only master data for the Tafsili implementation."""

from unittest.mock import patch

import frappe
from frappe.utils import getdate, nowdate

from rahparvaz.rah_parvaz.report.iranian_accounting_ledger.iranian_accounting_ledger import (
	execute as execute_report,
)
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.convert import set_account_layers
from rahparvaz.tafsili.leaves import leaf_labels
from rahparvaz.tafsili.validation import validate_journal_entry

TAFSILI_FIELDS = ["tafsili_1", "tafsili_2", "tafsili_3", "tafsili_4"]


class Selection(dict):
	"""The Tafsili columns of a posting row: {tafsili_<layer>: leaf}. Empty means none."""

	def __hash__(self):
		return hash(frozenset(self.items()))


def get_or_create_allocation(company, account, selections, voucher_doctype=None):
	"""The scenarios speak of "allocations"; now a selection is just the row's layer columns.

	Raises like a posting would when the selection breaks the account's rules.
	"""
	values = {int(layer): leaf for layer, leaf in (selections or {}).items() if leaf}
	rules.clear_cache(account)
	problem = rules.check_values(company, account, values)
	if problem:
		frappe.throw(problem)
	return {"name": Selection({f"tafsili_{layer}": leaf for layer, leaf in sorted(values.items())})}


def get_editor_data(account, company=None):
	"""The layers of an account as the scenarios assert on them."""
	rules.clear_cache(account)
	return {
		"rules": [
			{
				"layer_number": layer["layer"],
				"mandatory": layer["mandatory"],
				"allowed_targets": [
					{"restriction_type": target["scope"], "tafsili_group": target["group"]}
					for target in layer["targets"]
				],
			}
			for layer in rules.describe(account)["layers"]
		]
	}


def _carried(row):
	"""The Tafsili columns a posting row (document or dict) carries."""
	return Selection({field: row.get(field) for field in TAFSILI_FIELDS if row.get(field)})


COMPANY = "شرکت آزمایشی صندوق"
COMPANY_ABBR = "آز"
INTER_COMPANY = "شرکت آزمایشی بین‌شرکتی صندوق"
INTER_COMPANY_ABBR = "ب‌آز"

GROUPS = {
	"people": {"code": "10", "title": "اشخاص آزمایشی"},
	"contracts": {"code": "20", "title": "قراردادهای آزمایشی"},
	"branches": {"code": "30", "title": "شعب آزمایشی"},
	"disabled": {"code": "90", "title": "گروه تفصیلی غیرفعال آزمایشی"},
}

LEAVES = {
	"person_a": {"group": "people", "code": "10", "title": "شخص آزمایشی الف"},
	"person_b": {"group": "people", "code": "11", "title": "شخص آزمایشی ب"},
	"person_disabled": {
		"group": "people",
		"code": "99",
		"title": "شخص غیرفعال آزمایشی",
		"disabled": 1,
	},
	"contract_a": {"group": "contracts", "code": "10", "title": "قرارداد آزمایشی الف"},
	"contract_b": {"group": "contracts", "code": "12", "title": "قرارداد آزمایشی ب"},
	"branch_a": {"group": "branches", "code": "01", "title": "شعبه آزمایشی تهران"},
	"branch_b": {"group": "branches", "code": "02", "title": "شعبه آزمایشی مشهد"},
	"disabled_group_leaf": {
		"group": "disabled",
		"code": "01",
		"title": "تفصیلی متعلق به گروه غیرفعال",
	},
}

ACCOUNT_CASES = {
	"none": {
		"number": "110101",
		"title": "معین آزمایشی بدون تفصیلی",
		"rules": [],
	},
	"single_mandatory": {
		"number": "110102",
		"title": "معین آزمایشی یک تفصیلی اجباری",
		"rules": [("people", 1)],
	},
	"single_optional": {
		"number": "110103",
		"title": "معین آزمایشی یک تفصیلی اختیاری",
		"rules": [("contracts", 0)],
	},
	"multiple_mandatory": {
		"number": "110104",
		"title": "معین آزمایشی چند تفصیلی اجباری",
		"rules": [("people", 1), ("contracts", 1), ("branches", 1)],
	},
	"multiple_mixed": {
		"number": "110105",
		"title": "معین آزمایشی چند تفصیلی ترکیبی",
		"rules": [("people", 1), ("contracts", 0), ("branches", 1)],
	},
	"alternative_restricted": {
		"number": "110106",
		"title": "معین آزمایشی چند گروه مجاز و تفصیلی محدود",
		"rules": [],
	},
}

ORDINARY_MANUAL_ENTRY_TYPES = (
	"Journal Entry",
	"Bank Entry",
	"Cash Entry",
	"Credit Card Entry",
	"Contra Entry",
	"Excise Entry",
	"Opening Entry",
	"Debit Note",
	"Credit Note",
)

TRANSACTION_ACCOUNT_RULES = {
	"receivable": [("people", 1)],
	"payable": [("people", 1)],
	"foreign_bank_usd": [("people", 1)],
	"foreign_bank_eur": [("people", 1)],
}


def create():
	"""Create or repair the approved persistent test dataset."""
	company = _ensure_company()
	_ensure_root_accounts(company.name)
	account_names = _ensure_accounts(company)
	_set_company_defaults(company.name, account_names)
	company = frappe.get_doc("Company", company.name)
	company.create_default_warehouses()
	_ensure_fiscal_year(company.name)
	group_names = _ensure_tafsili_groups()
	leaf_names = _ensure_tafsili_leaves(group_names)
	_configure_account_cases(account_names, group_names, leaf_names)
	_configure_transaction_account_rules(account_names, group_names)
	allocation_names = _ensure_allocations(account_names, leaf_names)
	masters = _ensure_transaction_masters(company, account_names)
	inter_company = _ensure_inter_company_sample_data()

	frappe.db.commit()
	return {
		"company": company.name,
		"company_abbr": company.abbr,
		"accounts": account_names,
		"tafsili_groups": group_names,
		"tafsili_leaves": leaf_names,
		"allocations": allocation_names,
		"transaction_masters": masters,
		"inter_company": inter_company,
	}


def verify():
	"""Verify every persisted Tafsili shape and a complete Journal Entry cycle."""
	if not frappe.db.exists("Company", COMPANY):
		frappe.throw("Create the Tafsili sample dataset before running its verification.")

	accounts = _account_case_names()
	groups = _group_names()
	leaves = _leaf_names()

	assert len(get_editor_data(accounts["none"], company=COMPANY)["rules"]) == 0

	single_mandatory = get_editor_data(accounts["single_mandatory"], company=COMPANY)["rules"]
	assert len(single_mandatory) == 1 and single_mandatory[0]["mandatory"] == 1

	single_optional = get_editor_data(accounts["single_optional"], company=COMPANY)["rules"]
	assert len(single_optional) == 1 and single_optional[0]["mandatory"] == 0
	assert not get_or_create_allocation(COMPANY, accounts["single_optional"], {})["name"]

	multiple_mandatory = get_editor_data(accounts["multiple_mandatory"], company=COMPANY)["rules"]
	assert len(multiple_mandatory) == 3
	assert all(row["mandatory"] for row in multiple_mandatory)

	multiple_mixed = get_editor_data(accounts["multiple_mixed"], company=COMPANY)["rules"]
	assert [row["mandatory"] for row in multiple_mixed] == [1, 0, 1]

	alternative = get_editor_data(accounts["alternative_restricted"], company=COMPANY)["rules"]
	assert len(alternative) == 1
	assert len(alternative[0]["allowed_targets"]) == 2
	assert {target["restriction_type"] for target in alternative[0]["allowed_targets"]} == {
		"All Leaves",
		"Only Selected",
	}
	assert get_or_create_allocation(COMPANY, accounts["alternative_restricted"], {"1": leaves["person_b"]})[
		"name"
	]
	assert get_or_create_allocation(COMPANY, accounts["alternative_restricted"], {"1": leaves["contract_a"]})[
		"name"
	]
	restricted_leaf_rejected = False
	try:
		get_or_create_allocation(COMPANY, accounts["alternative_restricted"], {"1": leaves["contract_b"]})
	except frappe.ValidationError:
		restricted_leaf_rejected = True
	assert restricted_leaf_rejected

	labels = leaf_labels([leaves["person_a"], leaves["contract_a"]])
	assert labels[leaves["person_a"]].code == "10/10" and labels[leaves["contract_a"]].code == "20/10"
	assert frappe.db.get_value("Tafsili Group", groups["disabled"], "disabled") == 1
	assert frappe.db.get_value("Tafsili Leaf", leaves["person_disabled"], "disabled") == 1

	mandatory_allocation = get_or_create_allocation(
		COMPANY,
		accounts["multiple_mandatory"],
		{"1": leaves["person_a"], "2": leaves["contract_a"], "3": leaves["branch_a"]},
	)
	mixed_required_only = get_or_create_allocation(
		COMPANY,
		accounts["multiple_mixed"],
		{"1": leaves["person_b"], "3": leaves["branch_b"]},
	)
	assert mandatory_allocation["name"]
	assert mixed_required_only["name"]

	disabled_leaf_rejected = False
	try:
		get_or_create_allocation(
			COMPANY,
			accounts["single_mandatory"],
			{"1": leaves["person_disabled"]},
		)
	except frappe.ValidationError:
		disabled_leaf_rejected = True
	assert disabled_leaf_rejected

	frappe.db.savepoint("sample_tafsili_verification")
	try:
		missing = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": nowdate(),
				"accounts": [{"account": accounts["single_mandatory"], "debit_in_account_currency": 1}],
			}
		)
		mandatory_rejected = False
		try:
			validate_journal_entry(missing)
		except frappe.ValidationError:
			mandatory_rejected = True
		assert mandatory_rejected

		journal_entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"voucher_type": "Journal Entry",
				"company": COMPANY,
				"posting_date": nowdate(),
				"accounts": [
					{
						"account": accounts["multiple_mandatory"],
						"debit_in_account_currency": 1000,
						**mandatory_allocation["name"],
					},
					{
						"account": accounts["none"],
						"credit_in_account_currency": 1000,
					},
				],
			}
		).insert(ignore_permissions=True)
		journal_entry.submit()

		gl_rows = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": journal_entry.name},
			fields=["account", *TAFSILI_FIELDS, "is_cancelled"],
		)
		assert any(
			row.account == accounts["multiple_mandatory"] and _carried(row) == mandatory_allocation["name"]
			for row in gl_rows
		)
		assert any(row.account == accounts["none"] and not _carried(row) for row in gl_rows)

		_, report_rows = execute_report(
			{
				"company": COMPANY,
				"from_date": nowdate(),
				"to_date": nowdate(),
				"tafsili_leaf": leaves["person_a"],
			}
		)[:2]
		assert any(row["voucher_no"] == journal_entry.name for row in report_rows)

		journal_entry.cancel()
		cancelled_rows = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": journal_entry.name},
			fields=[*TAFSILI_FIELDS, "is_cancelled"],
		)
		assert any(
			_carried(row) == mandatory_allocation["name"] and row.is_cancelled for row in cancelled_rows
		)
	finally:
		frappe.db.rollback(save_point="sample_tafsili_verification")

	return {
		"company": COMPANY,
		"account_shapes": {
			"without_tafsili": 0,
			"single_mandatory": 1,
			"single_optional": 1,
			"multiple_mandatory": 3,
			"multiple_mixed": ["mandatory", "optional", "mandatory"],
			"alternative_groups_same_layer": 2,
		},
		"specific_leaf_restriction_enforced": restricted_leaf_rejected,
		"duplicate_local_leaf_codes": {"1010": leaves["person_a"], "2010": leaves["contract_a"]},
		"disabled_records_rejected": disabled_leaf_rejected,
		"journal_entry_submitted": True,
		"gl_entry_propagation": True,
		"tafsili_report_verified": True,
		"cancellation_verified": True,
	}


def verify_ordinary_manual_entry_types():
	"""Verify Tafsili propagation for every ordinary manual Journal Entry type."""
	if not frappe.db.exists("Company", COMPANY):
		frappe.throw("Create the Tafsili sample dataset before running its verification.")

	frappe.db.savepoint("ordinary_manual_entry_types_verification")
	accounts = _account_case_names()
	leaves = _leaf_names()
	debit_allocation = get_or_create_allocation(
		COMPANY,
		accounts["multiple_mixed"],
		{"1": leaves["person_a"], "2": None, "3": leaves["branch_a"]},
	)["name"]
	credit_allocation = get_or_create_allocation(
		COMPANY,
		accounts["single_mandatory"],
		{"1": leaves["person_b"]},
	)["name"]

	results = {}
	try:
		for index, voucher_type in enumerate(ORDINARY_MANUAL_ENTRY_TYPES, 1):
			journal_entry = frappe.get_doc(
				{
					"doctype": "Journal Entry",
					"voucher_type": voucher_type,
					"company": COMPANY,
					"posting_date": nowdate(),
					"cheque_no": f"TAFSILI-{index:02d}" if voucher_type == "Bank Entry" else None,
					"cheque_date": nowdate() if voucher_type == "Bank Entry" else None,
					"accounts": [
						{
							"account": accounts["multiple_mixed"],
							"debit_in_account_currency": 1000 + index,
							**debit_allocation,
						},
						{
							"account": accounts["single_mandatory"],
							"credit_in_account_currency": 1000 + index,
							**credit_allocation,
						},
					],
				}
			).insert(ignore_permissions=True)
			journal_entry.submit()

			gl_rows = frappe.get_all(
				"GL Entry",
				filters={"voucher_type": "Journal Entry", "voucher_no": journal_entry.name},
				fields=["account", *TAFSILI_FIELDS, "is_cancelled"],
			)
			assert len(gl_rows) == 2
			assert any(
				row.account == accounts["multiple_mixed"]
				and _carried(row) == debit_allocation
				and not row.is_cancelled
				for row in gl_rows
			)
			assert any(
				row.account == accounts["single_mandatory"]
				and _carried(row) == credit_allocation
				and not row.is_cancelled
				for row in gl_rows
			)

			journal_entry.cancel()
			cancelled_rows = frappe.get_all(
				"GL Entry",
				filters={"voucher_type": "Journal Entry", "voucher_no": journal_entry.name},
				fields=[*TAFSILI_FIELDS, "is_cancelled"],
			)
			assert cancelled_rows
			assert all(row.is_cancelled for row in cancelled_rows)
			assert {_carried(row) for row in cancelled_rows} == {
				debit_allocation,
				credit_allocation,
			}

			results[voucher_type] = {
				"submitted": True,
				"debit_tafsili_propagated": True,
				"credit_tafsili_propagated": True,
				"cancellation_preserved": True,
			}

		return results
	finally:
		frappe.db.rollback(save_point="ordinary_manual_entry_types_verification")


def verify_party_references_and_advances():
	"""Verify that Party and reference fields never replace row-level Tafsili."""
	if not frappe.db.exists("Company", COMPANY):
		frappe.throw("Create the Tafsili sample dataset before running its verification.")

	frappe.db.savepoint("party_references_and_advances_verification")
	try:
		accounts = {
			"cash": _account_by_number("110202"),
			"receivable": _account_by_number("110203"),
			"payable": _account_by_number("210101"),
			"income": _account_by_number("410101"),
			"expense": _account_by_number("510101"),
		}
		leaves = _leaf_names()
		allocations = {
			"receivable_a": get_or_create_allocation(
				COMPANY, accounts["receivable"], {"1": leaves["person_a"]}
			)["name"],
			"receivable_b": get_or_create_allocation(
				COMPANY, accounts["receivable"], {"1": leaves["person_b"]}
			)["name"],
			"payable_a": get_or_create_allocation(COMPANY, accounts["payable"], {"1": leaves["person_a"]})[
				"name"
			],
			"payable_b": get_or_create_allocation(COMPANY, accounts["payable"], {"1": leaves["person_b"]})[
				"name"
			],
		}
		masters = _transaction_master_names()

		party_change = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": nowdate(),
				"accounts": [
					{
						"account": accounts["receivable"],
						"party_type": "Customer",
						"party": masters["customer"],
						"debit_in_account_currency": 1,
						**allocations["receivable_a"],
					},
					{"account": accounts["cash"], "credit_in_account_currency": 1},
				],
			}
		)
		validate_journal_entry(party_change)
		party_change.accounts[0].party = masters["customer_b"]
		validate_journal_entry(party_change)
		assert _carried(party_change.accounts[0]) == allocations["receivable_a"]

		sales_invoices = [
			_create_sample_sales_invoice(masters["customer"], accounts, masters, rate=1000),
			_create_sample_sales_invoice(masters["customer_b"], accounts, masters, rate=1200),
		]
		purchase_invoice = _create_sample_purchase_invoice(masters["supplier"], accounts, masters)

		sales_payment = _submit_reference_journal_entry(
			[
				{
					"account": accounts["cash"],
					"debit_in_account_currency": 200,
				},
				{
					"account": accounts["receivable"],
					"party_type": "Customer",
					"party": masters["customer"],
					"credit_in_account_currency": 100,
					"reference_type": "Sales Invoice",
					"reference_name": sales_invoices[0].name,
					**allocations["receivable_a"],
				},
				{
					"account": accounts["receivable"],
					"party_type": "Customer",
					"party": masters["customer_b"],
					"credit_in_account_currency": 100,
					"reference_type": "Sales Invoice",
					"reference_name": sales_invoices[1].name,
					**allocations["receivable_b"],
				},
			]
		)
		_assert_gl_allocations(
			sales_payment.name,
			{allocations["receivable_a"], allocations["receivable_b"]},
		)

		purchase_payment = _submit_reference_journal_entry(
			[
				{
					"account": accounts["payable"],
					"party_type": "Supplier",
					"party": masters["supplier"],
					"debit_in_account_currency": 100,
					"reference_type": "Purchase Invoice",
					"reference_name": purchase_invoice.name,
					**allocations["payable_a"],
				},
				{"account": accounts["cash"], "credit_in_account_currency": 100},
			]
		)
		_assert_gl_allocations(purchase_payment.name, {allocations["payable_a"]})

		sales_order = _create_sample_sales_order(masters["customer"], masters)
		purchase_order = _create_sample_purchase_order(masters["supplier"], masters)
		sales_advance = _submit_reference_journal_entry(
			[
				{"account": accounts["cash"], "debit_in_account_currency": 100},
				{
					"account": accounts["receivable"],
					"party_type": "Customer",
					"party": masters["customer"],
					"credit_in_account_currency": 100,
					"reference_type": "Sales Order",
					"reference_name": sales_order.name,
					"is_advance": "Yes",
					**allocations["receivable_a"],
				},
			]
		)
		purchase_advance = _submit_reference_journal_entry(
			[
				{
					"account": accounts["payable"],
					"party_type": "Supplier",
					"party": masters["supplier"],
					"debit_in_account_currency": 100,
					"reference_type": "Purchase Order",
					"reference_name": purchase_order.name,
					"is_advance": "Yes",
					**allocations["payable_b"],
				},
				{"account": accounts["cash"], "credit_in_account_currency": 100},
			]
		)
		_assert_gl_allocations(sales_advance.name, {allocations["receivable_a"]})
		_assert_gl_allocations(purchase_advance.name, {allocations["payable_b"]})

		source_journal = _submit_reference_journal_entry(
			[
				{
					"account": accounts["receivable"],
					"party_type": "Customer",
					"party": masters["customer"],
					"debit_in_account_currency": 300,
					**allocations["receivable_a"],
				},
				{"account": accounts["income"], "credit_in_account_currency": 300},
			]
		)
		journal_reference = _submit_reference_journal_entry(
			[
				{"account": accounts["cash"], "debit_in_account_currency": 100},
				{
					"account": accounts["receivable"],
					"party_type": "Customer",
					"party": masters["customer"],
					"credit_in_account_currency": 100,
					"reference_type": "Journal Entry",
					"reference_name": source_journal.name,
					**allocations["receivable_b"],
				},
			]
		)
		_assert_gl_allocations(journal_reference.name, {allocations["receivable_b"]})

		return {
			"party_change_preserved_tafsili": True,
			"sales_invoice_reference": True,
			"purchase_invoice_reference": True,
			"sales_order_advance": True,
			"purchase_order_advance": True,
			"journal_entry_reference": True,
			"same_account_different_references_and_tafsili": True,
		}
	finally:
		frappe.db.rollback(save_point="party_references_and_advances_verification")


def verify_multi_currency_journal_entries():
	"""Verify that currency conversion never changes or drops row-level Tafsili."""
	if not frappe.db.exists("Company", COMPANY):
		frappe.throw("Create the Tafsili sample dataset before running its verification.")

	frappe.db.savepoint("multi_currency_journal_entry_verification")
	try:
		accounts = {
			"local": _account_by_number("110102"),
			"usd": _account_by_number("110204"),
			"eur": _account_by_number("110205"),
		}
		leaves = _leaf_names()
		allocations = {
			"local_b": get_or_create_allocation(COMPANY, accounts["local"], {"1": leaves["person_b"]})[
				"name"
			],
			"usd_a": get_or_create_allocation(COMPANY, accounts["usd"], {"1": leaves["person_a"]})["name"],
			"usd_b": get_or_create_allocation(COMPANY, accounts["usd"], {"1": leaves["person_b"]})["name"],
			"eur_b": get_or_create_allocation(COMPANY, accounts["eur"], {"1": leaves["person_b"]})["name"],
		}

		not_enabled = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"posting_date": nowdate(),
				"accounts": [
					{
						"account": accounts["usd"],
						"debit_in_account_currency": 2,
						"exchange_rate": 50_000,
						**allocations["usd_a"],
					},
					{
						"account": accounts["local"],
						"credit_in_account_currency": 100_000,
						**allocations["local_b"],
					},
				],
			}
		)
		multi_currency_required = False
		try:
			not_enabled.insert(
				ignore_permissions=True,
				set_name=f"TAFSILI-TEST-MC-OFF-{frappe.generate_hash(length=10)}",
			)
		except frappe.ValidationError as error:
			multi_currency_required = "Multi Currency" in str(error)
		assert multi_currency_required

		foreign_to_base = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"voucher_type": "Journal Entry",
				"company": COMPANY,
				"posting_date": nowdate(),
				"multi_currency": 1,
				"accounts": [
					{
						"account": accounts["usd"],
						"debit_in_account_currency": 2,
						"exchange_rate": 50_000,
						**allocations["usd_a"],
					},
					{
						"account": accounts["local"],
						"credit_in_account_currency": 100_000,
						**allocations["local_b"],
					},
				],
			}
		)
		foreign_to_base.accounts[0].exchange_rate = 60_000
		foreign_to_base.accounts[1].credit_in_account_currency = 120_000
		validate_journal_entry(foreign_to_base)
		assert _carried(foreign_to_base.accounts[0]) == allocations["usd_a"]
		assert _carried(foreign_to_base.accounts[1]) == allocations["local_b"]
		foreign_to_base.insert(
			ignore_permissions=True,
			set_name=f"TAFSILI-TEST-MC-BASE-{frappe.generate_hash(length=10)}",
		)
		foreign_to_base.submit()

		foreign_to_base_gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": foreign_to_base.name},
			fields=[
				"account",
				"account_currency",
				"debit",
				"credit",
				"debit_in_account_currency",
				"credit_in_account_currency",
				*TAFSILI_FIELDS,
				"is_cancelled",
			],
		)
		usd_gl = next(row for row in foreign_to_base_gl if row.account == accounts["usd"])
		local_gl = next(row for row in foreign_to_base_gl if row.account == accounts["local"])
		assert usd_gl.account_currency == "USD"
		assert usd_gl.debit_in_account_currency == 2
		assert usd_gl.debit == 120_000
		assert _carried(usd_gl) == allocations["usd_a"]
		assert local_gl.account_currency == "IRR"
		assert local_gl.credit_in_account_currency == 120_000
		assert local_gl.credit == 120_000
		assert _carried(local_gl) == allocations["local_b"]

		foreign_to_foreign = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"voucher_type": "Journal Entry",
				"company": COMPANY,
				"posting_date": nowdate(),
				"multi_currency": 1,
				"accounts": [
					{
						"account": accounts["usd"],
						"debit_in_account_currency": 2,
						"exchange_rate": 50_000,
						**allocations["usd_b"],
					},
					{
						"account": accounts["eur"],
						"credit_in_account_currency": 1,
						"exchange_rate": 100_000,
						**allocations["eur_b"],
					},
				],
			}
		).insert(
			ignore_permissions=True,
			set_name=f"TAFSILI-TEST-MC-CROSS-{frappe.generate_hash(length=10)}",
		)
		foreign_to_foreign.submit()

		cross_gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": foreign_to_foreign.name},
			fields=[
				"account",
				"account_currency",
				"debit",
				"credit",
				"debit_in_account_currency",
				"credit_in_account_currency",
				*TAFSILI_FIELDS,
				"is_cancelled",
			],
		)
		usd_cross_gl = next(row for row in cross_gl if row.account == accounts["usd"])
		eur_cross_gl = next(row for row in cross_gl if row.account == accounts["eur"])
		assert usd_cross_gl.account_currency == "USD"
		assert usd_cross_gl.debit_in_account_currency == 2
		assert usd_cross_gl.debit == 100_000
		assert _carried(usd_cross_gl) == allocations["usd_b"]
		assert eur_cross_gl.account_currency == "EUR"
		assert eur_cross_gl.credit_in_account_currency == 1
		assert eur_cross_gl.credit == 100_000
		assert _carried(eur_cross_gl) == allocations["eur_b"]

		foreign_to_foreign.cancel()
		cancelled_cross_gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": foreign_to_foreign.name},
			fields=[*TAFSILI_FIELDS, "is_cancelled"],
		)
		assert cancelled_cross_gl
		assert all(row.is_cancelled for row in cancelled_cross_gl)
		assert {_carried(row) for row in cancelled_cross_gl} == {
			allocations["usd_b"],
			allocations["eur_b"],
		}

		return {
			"multi_currency_required_for_foreign_accounts": True,
			"exchange_rate_change_preserved_tafsili": True,
			"foreign_to_base_gl_verified": True,
			"foreign_to_foreign_gl_verified": True,
			"account_currency_amounts_verified": True,
			"cancellation_preserved_tafsili": True,
		}
	finally:
		frappe.db.rollback(save_point="multi_currency_journal_entry_verification")


def verify_inter_company_journal_entries():
	"""Verify strict company ownership for linked inter-company Journal Entries."""
	if not frappe.db.exists("Company", COMPANY) or not frappe.db.exists("Company", INTER_COMPANY):
		frappe.throw("Create the Tafsili sample dataset before running its verification.")

	from erpnext.accounts.doctype.journal_entry.journal_entry import (
		make_inter_company_journal_entry,
	)

	frappe.db.savepoint("inter_company_journal_entry_verification")
	try:
		source_accounts = _account_case_names()
		source_leaves = _leaf_names()
		source_allocations = {
			"debit": get_or_create_allocation(
				COMPANY,
				source_accounts["multiple_mandatory"],
				{
					"1": source_leaves["person_a"],
					"2": source_leaves["contract_a"],
					"3": source_leaves["branch_a"],
				},
			)["name"],
			"credit": get_or_create_allocation(
				COMPANY,
				source_accounts["single_mandatory"],
				{"1": source_leaves["person_b"]},
			)["name"],
		}
		target = _inter_company_sample_names()

		source = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"voucher_type": "Inter Company Journal Entry",
				"company": COMPANY,
				"posting_date": nowdate(),
				"accounts": [
					{
						"account": source_accounts["multiple_mandatory"],
						"debit_in_account_currency": 1_000,
						**source_allocations["debit"],
					},
					{
						"account": source_accounts["single_mandatory"],
						"credit_in_account_currency": 1_000,
						**source_allocations["credit"],
					},
				],
			}
		).insert(
			ignore_permissions=True,
			set_name=f"TAFSILI-TEST-IC-SOURCE-{frappe.generate_hash(length=10)}",
		)
		source.submit()

		counterpart = frappe.get_doc(
			make_inter_company_journal_entry(
				source.name,
				"Inter Company Journal Entry",
				INTER_COMPANY,
			)
		)
		assert counterpart.company == INTER_COMPANY
		assert counterpart.inter_company_journal_entry_reference == source.name
		assert not counterpart.accounts

		counterpart.append(
			"accounts",
			{
				"account": target["debit_account"],
				"debit_in_account_currency": 1_000,
				**source_allocations["debit"],
			},
		)
		counterpart.append(
			"accounts",
			{
				"account": target["credit_account"],
				"credit_in_account_currency": 1_000,
				**target["credit_allocation"],
			},
		)
		cross_company_allocation_rejected = False
		message = "no error"
		try:
			validate_journal_entry(counterpart)
		except frappe.ValidationError as error:
			message = str(error)
			# The source account has more layers than the target, and the leaves belong to the
			# other company: either is enough to refuse the selection.
			cross_company_allocation_rejected = (
				"another company" in message or "has no Tafsili layer" in message
			)
		assert cross_company_allocation_rejected, message

		counterpart.accounts[0].update({field: None for field in TAFSILI_FIELDS})
		counterpart.accounts[0].update(target["debit_allocation"])
		validate_journal_entry(counterpart)
		counterpart.insert(
			ignore_permissions=True,
			set_name=f"TAFSILI-TEST-IC-TARGET-{frappe.generate_hash(length=10)}",
		)
		counterpart.submit()
		source.reload()
		counterpart.reload()
		assert source.inter_company_journal_entry_reference == counterpart.name
		assert counterpart.inter_company_journal_entry_reference == source.name

		source_gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": source.name, "is_cancelled": 0},
			fields=["company", *TAFSILI_FIELDS],
		)
		counterpart_gl = frappe.get_all(
			"GL Entry",
			filters={
				"voucher_type": "Journal Entry",
				"voucher_no": counterpart.name,
				"is_cancelled": 0,
			},
			fields=["company", *TAFSILI_FIELDS],
		)
		assert source_gl and all(row.company == COMPANY for row in source_gl)
		assert {_carried(row) for row in source_gl} == set(source_allocations.values())
		assert counterpart_gl and all(row.company == INTER_COMPANY for row in counterpart_gl)
		assert {_carried(row) for row in counterpart_gl} == {
			target["debit_allocation"],
			target["credit_allocation"],
		}

		source.cancel()
		source.reload()
		counterpart.reload()
		assert not source.inter_company_journal_entry_reference
		assert not counterpart.inter_company_journal_entry_reference
		cancelled_source_gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": source.name},
			fields=[*TAFSILI_FIELDS, "is_cancelled"],
		)
		assert cancelled_source_gl
		assert all(row.is_cancelled for row in cancelled_source_gl)
		assert {_carried(row) for row in cancelled_source_gl} == set(source_allocations.values())
		counterpart.cancel()

		return {
			"generated_counterpart_started_without_source_rows": True,
			"cross_company_tafsili_rejected": True,
			"source_company_gl_isolated": True,
			"counterpart_company_gl_isolated": True,
			"linked_references_verified": True,
			"cancellation_unlinked_entries": True,
			"cancellation_preserved_tafsili": True,
		}
	finally:
		frappe.db.rollback(save_point="inter_company_journal_entry_verification")


def verify_journal_entry_lifecycle():
	"""Verify Tafsili through duplicate, reverse, cancel, and amend operations."""
	if not frappe.db.exists("Company", COMPANY):
		frappe.throw("Create the Tafsili sample dataset before running its verification.")

	from erpnext.accounts.doctype.journal_entry.journal_entry import make_reverse_journal_entry

	frappe.db.savepoint("journal_entry_lifecycle_verification")
	try:
		accounts = _account_case_names()
		leaves = _leaf_names()
		allocations = {
			"debit": get_or_create_allocation(
				COMPANY,
				accounts["multiple_mixed"],
				{"1": leaves["person_a"], "2": None, "3": leaves["branch_a"]},
			)["name"],
			"credit": get_or_create_allocation(
				COMPANY,
				accounts["single_mandatory"],
				{"1": leaves["person_b"]},
			)["name"],
		}

		source = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"voucher_type": "Journal Entry",
				"company": COMPANY,
				"posting_date": nowdate(),
				"accounts": [
					{
						"account": accounts["multiple_mixed"],
						"debit_in_account_currency": 1_000,
						**allocations["debit"],
					},
					{
						"account": accounts["single_mandatory"],
						"credit_in_account_currency": 1_000,
						**allocations["credit"],
					},
				],
			}
		).insert(
			ignore_permissions=True,
			set_name=f"TAFSILI-TEST-LIFE-SOURCE-{frappe.generate_hash(length=10)}",
		)
		source.submit()

		duplicate = frappe.copy_doc(source)
		assert _carried(duplicate.accounts[0]) == allocations["debit"]
		assert _carried(duplicate.accounts[1]) == allocations["credit"]
		duplicate.insert(
			ignore_permissions=True,
			set_name=f"TAFSILI-TEST-LIFE-COPY-{frappe.generate_hash(length=10)}",
		)
		duplicate.submit()
		_assert_gl_allocations(duplicate.name, set(allocations.values()))

		reverse = make_reverse_journal_entry(source.name)
		reverse.posting_date = nowdate()
		assert reverse.reversal_of == source.name
		assert _carried(reverse.accounts[0]) == allocations["debit"]
		assert reverse.accounts[0].credit_in_account_currency == 1_000
		assert not reverse.accounts[0].debit_in_account_currency
		assert _carried(reverse.accounts[1]) == allocations["credit"]
		assert reverse.accounts[1].debit_in_account_currency == 1_000
		assert not reverse.accounts[1].credit_in_account_currency
		reverse.insert(
			ignore_permissions=True,
			set_name=f"TAFSILI-TEST-LIFE-REVERSE-{frappe.generate_hash(length=10)}",
		)
		reverse.submit()

		reverse_gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": reverse.name, "is_cancelled": 0},
			fields=["account", "debit", "credit", *TAFSILI_FIELDS],
		)
		reversed_debit = next(row for row in reverse_gl if row.account == accounts["single_mandatory"])
		reversed_credit = next(row for row in reverse_gl if row.account == accounts["multiple_mixed"])
		assert reversed_debit.debit == 1_000 and not reversed_debit.credit
		assert _carried(reversed_debit) == allocations["credit"]
		assert reversed_credit.credit == 1_000 and not reversed_credit.debit
		assert _carried(reversed_credit) == allocations["debit"]

		second_reverse_rejected = False
		try:
			make_reverse_journal_entry(source.name)
		except frappe.ValidationError as error:
			second_reverse_rejected = "Reverse Journal Entry" in str(error)
		assert second_reverse_rejected

		reverse.cancel()
		cancelled_reverse_gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": reverse.name},
			fields=[*TAFSILI_FIELDS, "is_cancelled"],
		)
		assert cancelled_reverse_gl
		assert all(row.is_cancelled for row in cancelled_reverse_gl)
		assert {_carried(row) for row in cancelled_reverse_gl} == set(allocations.values())

		duplicate.cancel()
		source.cancel()
		source.reload()
		amended = frappe.copy_doc(source)
		amended.amended_from = source.name
		amended.posting_date = nowdate()
		amended.accounts[0].debit_in_account_currency = 1_250
		amended.accounts[1].credit_in_account_currency = 1_250
		assert _carried(amended.accounts[0]) == allocations["debit"]
		assert _carried(amended.accounts[1]) == allocations["credit"]
		amended.insert(ignore_permissions=True)
		amended.submit()
		assert amended.amended_from == source.name
		assert amended.name != source.name

		amended_gl = frappe.get_all(
			"GL Entry",
			filters={"voucher_type": "Journal Entry", "voucher_no": amended.name, "is_cancelled": 0},
			fields=["account", "debit", "credit", *TAFSILI_FIELDS],
		)
		amended_debit = next(row for row in amended_gl if row.account == accounts["multiple_mixed"])
		amended_credit = next(row for row in amended_gl if row.account == accounts["single_mandatory"])
		assert amended_debit.debit == 1_250
		assert _carried(amended_debit) == allocations["debit"]
		assert amended_credit.credit == 1_250
		assert _carried(amended_credit) == allocations["credit"]
		amended.cancel()

		return {
			"duplicate_preserved_tafsili": True,
			"reverse_swapped_amounts_and_preserved_tafsili": True,
			"second_submitted_reverse_rejected": True,
			"reverse_cancellation_preserved_tafsili": True,
			"amendment_preserved_tafsili": True,
			"amended_gl_verified": True,
		}
	finally:
		frappe.db.rollback(save_point="journal_entry_lifecycle_verification")


def _submit_reference_journal_entry(accounts):
	journal_entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"voucher_type": "Journal Entry",
			"company": COMPANY,
			"posting_date": nowdate(),
			"accounts": accounts,
		}
	).insert(ignore_permissions=True, set_name=f"TAFSILI-TEST-JE-{frappe.generate_hash(length=10)}")
	journal_entry.submit()
	return journal_entry


def _assert_gl_allocations(voucher_no, expected_allocations):
	rows = frappe.get_all(
		"GL Entry",
		filters={"voucher_type": "Journal Entry", "voucher_no": voucher_no, "is_cancelled": 0},
		fields=TAFSILI_FIELDS,
	)
	actual = {_carried(row) for row in rows}
	actual.discard(Selection())
	assert actual == expected_allocations


def _create_sample_sales_invoice(customer, accounts, masters, rate, receivable_allocation="auto"):
	if receivable_allocation == "auto":
		receivable_allocation = get_or_create_allocation(
			COMPANY,
			accounts["receivable"],
			{"1": _leaf_names()["person_a"]},
			voucher_doctype="Sales Invoice",
		)["name"]
	invoice = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": COMPANY,
			"customer": customer,
			"debit_to": accounts["receivable"],
			**{f"receivable_{field}": leaf for field, leaf in (receivable_allocation or {}).items()},
			"currency": "IRR",
			"conversion_rate": 1,
			"posting_date": nowdate(),
			"due_date": nowdate(),
			"items": [
				{
					"item_code": masters["service_item"],
					"qty": 1,
					"rate": rate,
					"warehouse": masters["warehouse"],
					"income_account": accounts["income"],
					"expense_account": accounts["expense"],
					"cost_center": masters["cost_center"],
				},
			],
		}
	)
	invoice.insert(
		ignore_permissions=True,
		set_name=f"TAFSILI-TEST-SINV-{frappe.generate_hash(length=10)}",
	)
	invoice.submit()
	return invoice


def _create_sample_purchase_invoice(supplier, accounts, masters):
	payable = get_or_create_allocation(COMPANY, accounts["payable"], {"1": _leaf_names()["person_a"]})["name"]
	invoice = frappe.get_doc(
		{
			"doctype": "Purchase Invoice",
			"company": COMPANY,
			"supplier": supplier,
			"credit_to": accounts["payable"],
			**{f"payable_{field}": leaf for field, leaf in payable.items()},
			"currency": "IRR",
			"conversion_rate": 1,
			"posting_date": nowdate(),
			"due_date": nowdate(),
			"items": [
				{
					"item_code": masters["service_item"],
					"qty": 1,
					"rate": 1000,
					"warehouse": masters["warehouse"],
					"expense_account": accounts["expense"],
					"cost_center": masters["cost_center"],
				},
			],
		}
	)
	invoice.insert(
		ignore_permissions=True,
		set_name=f"TAFSILI-TEST-PINV-{frappe.generate_hash(length=10)}",
	)
	invoice.submit()
	return invoice


def _create_sample_sales_order(customer, masters):
	order = frappe.get_doc(
		{
			"doctype": "Sales Order",
			"company": COMPANY,
			"customer": customer,
			"currency": "IRR",
			"transaction_date": nowdate(),
			"delivery_date": nowdate(),
			"items": [
				{
					"item_code": masters["service_item"],
					"qty": 1,
					"rate": 1000,
					"warehouse": masters["warehouse"],
					"delivery_date": nowdate(),
				},
			],
		}
	)
	order.insert(
		ignore_permissions=True,
		set_name=f"TAFSILI-TEST-SO-{frappe.generate_hash(length=10)}",
	)
	order.submit()
	return order


def _create_sample_purchase_order(supplier, masters):
	order = frappe.get_doc(
		{
			"doctype": "Purchase Order",
			"company": COMPANY,
			"supplier": supplier,
			"currency": "IRR",
			"transaction_date": nowdate(),
			"schedule_date": nowdate(),
			"items": [
				{
					"item_code": masters["service_item"],
					"qty": 1,
					"rate": 1000,
					"warehouse": masters["warehouse"],
					"schedule_date": nowdate(),
				},
			],
		}
	)
	order.insert(
		ignore_permissions=True,
		set_name=f"TAFSILI-TEST-PO-{frappe.generate_hash(length=10)}",
	)
	order.submit()
	return order


def _ensure_company():
	return _ensure_company_record(COMPANY, COMPANY_ABBR)


def _ensure_company_record(company_name, abbreviation):
	if frappe.db.exists("Company", company_name):
		return frappe.get_doc("Company", company_name)

	company = frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": company_name,
			"abbr": abbreviation,
			"country": "Iran",
			"default_currency": "IRR",
			"create_chart_of_accounts_based_on": "Standard Template",
			"chart_of_accounts": "Standard",
		}
	)

	# This development database contains dangling Mode of Payment and Department
	# links from previously removed companies. Build this isolated test company
	# without invoking those global setup records, then create its masters below.
	from erpnext.setup.doctype.company.company import Company

	previous_ignore_chart = getattr(frappe.flags, "ignore_chart_of_accounts", False)
	frappe.flags.ignore_chart_of_accounts = True
	try:
		with (
			patch.object(Company, "create_default_departments", return_value=None),
			patch.object(Company, "set_mode_of_payment_account", return_value=None),
		):
			company.insert(ignore_permissions=True)
	finally:
		frappe.flags.ignore_chart_of_accounts = previous_ignore_chart
	return company


def _ensure_root_accounts(company):
	root_titles = {
		"Asset": "دارایی‌ها",
		"Liability": "بدهی‌ها",
		"Equity": "حقوق مالکانه",
		"Income": "درآمدها",
		"Expense": "هزینه‌ها",
	}
	for root_type, title in root_titles.items():
		if frappe.db.exists(
			"Account", {"company": company, "root_type": root_type, "parent_account": ("is", "not set")}
		):
			continue
		root = frappe.get_doc(
			{
				"doctype": "Account",
				"company": company,
				"account_name": title,
				"is_group": 1,
				"root_type": root_type,
				"report_type": "Profit and Loss" if root_type in ("Income", "Expense") else "Balance Sheet",
				"account_currency": "IRR",
			}
		)
		root.flags.ignore_mandatory = True
		root.insert(ignore_permissions=True)


def _set_company_defaults(company, accounts):
	values = {
		"default_bank_account": accounts["bank"],
		"default_cash_account": accounts["cash"],
		"default_receivable_account": accounts["receivable"],
		"default_payable_account": accounts["payable"],
		"default_income_account": accounts["income"],
		"default_expense_account": accounts["expense"],
		"stock_received_but_not_billed": accounts["stock_received_not_billed"],
	}
	for fieldname, value in values.items():
		frappe.db.set_value("Company", company, fieldname, value, update_modified=False)


def _ensure_fiscal_year(company):
	today = getdate(nowdate())
	year_name = f"سال مالی آزمایشی {today.year}"
	if frappe.db.exists("Fiscal Year", year_name):
		fiscal_year = frappe.get_doc("Fiscal Year", year_name)
		if company not in [row.company for row in fiscal_year.companies]:
			fiscal_year.append("companies", {"company": company})
			fiscal_year.save(ignore_permissions=True)
		return year_name

	fiscal_year = frappe.get_doc(
		{
			"doctype": "Fiscal Year",
			"year": year_name,
			"year_start_date": f"{today.year}-01-01",
			"year_end_date": f"{today.year}-12-31",
			"companies": [{"company": company}],
		}
	)
	fiscal_year.insert(ignore_permissions=True)
	return fiscal_year.name


def _ensure_accounts(company):
	roots = {
		root_type: _root_account(company.name, root_type)
		for root_type in ("Asset", "Liability", "Income", "Expense")
	}

	asset_group = _ensure_account(company.name, "دارایی‌های آزمایشی", "110000", roots["Asset"], is_group=1)
	current_asset_group = _ensure_account(
		company.name, "دارایی‌های جاری آزمایشی", "110100", asset_group, is_group=1
	)

	accounts = {}
	for key, case in ACCOUNT_CASES.items():
		accounts[key] = _ensure_account(
			company.name,
			case["title"],
			case["number"],
			current_asset_group,
		)

	accounts["bank"] = _ensure_account(
		company.name, "بانک آزمایشی صندوق", "110201", current_asset_group, account_type="Bank"
	)
	accounts["cash"] = _ensure_account(
		company.name, "صندوق آزمایشی", "110202", current_asset_group, account_type="Cash"
	)
	accounts["foreign_bank_usd"] = _ensure_account(
		company.name,
		"بانک ارزی آزمایشی دلار",
		"110204",
		current_asset_group,
		account_type="Bank",
		account_currency="USD",
	)
	accounts["foreign_bank_eur"] = _ensure_account(
		company.name,
		"بانک ارزی آزمایشی یورو",
		"110205",
		current_asset_group,
		account_type="Bank",
		account_currency="EUR",
	)
	accounts["receivable"] = _ensure_account(
		company.name,
		"بدهکاران آزمایشی",
		"110203",
		current_asset_group,
		account_type="Receivable",
	)

	liability_group = _ensure_account(
		company.name, "بدهی‌های آزمایشی", "210000", roots["Liability"], is_group=1
	)
	current_liability_group = _ensure_account(
		company.name, "بدهی‌های جاری آزمایشی", "210100", liability_group, is_group=1
	)
	accounts["payable"] = _ensure_account(
		company.name,
		"بستانکاران آزمایشی",
		"210101",
		current_liability_group,
		account_type="Payable",
	)
	accounts["stock_received_not_billed"] = _ensure_account(
		company.name,
		"کالای دریافت‌شده صورتحساب‌نشده آزمایشی",
		"210102",
		current_liability_group,
	)

	income_group = _ensure_account(company.name, "درآمدهای آزمایشی", "410000", roots["Income"], is_group=1)
	accounts["income"] = _ensure_account(company.name, "درآمد خدمات آزمایشی", "410101", income_group)

	expense_group = _ensure_account(company.name, "هزینه‌های آزمایشی", "510000", roots["Expense"], is_group=1)
	accounts["expense"] = _ensure_account(company.name, "هزینه خرید خدمات آزمایشی", "510101", expense_group)

	return accounts


def _ensure_inter_company_sample_data():
	company = _ensure_company_record(INTER_COMPANY, INTER_COMPANY_ABBR)
	_ensure_root_accounts(company.name)
	_ensure_fiscal_year(company.name)

	asset_root = _root_account(company.name, "Asset")
	asset_group = _ensure_account(
		company.name,
		"دارایی‌های آزمایشی بین‌شرکتی",
		"120000",
		asset_root,
		is_group=1,
	)
	current_asset_group = _ensure_account(
		company.name,
		"دارایی‌های جاری آزمایشی بین‌شرکتی",
		"120100",
		asset_group,
		is_group=1,
	)
	debit_account = _ensure_account(
		company.name,
		"معین بدهکار آزمایشی بین‌شرکتی",
		"120101",
		current_asset_group,
	)
	credit_account = _ensure_account(
		company.name,
		"معین بستانکار آزمایشی بین‌شرکتی",
		"120102",
		current_asset_group,
	)

	group = frappe.db.get_value("Tafsili Group", {"company": company.name, "group_code": "10"}, "name")
	if not group:
		group = (
			frappe.get_doc(
				{
					"doctype": "Tafsili Group",
					"company": company.name,
					"group_code": "10",
					"group_title": "اشخاص آزمایشی بین‌شرکتی",
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	elif frappe.db.get_value("Tafsili Group", group, "disabled"):
		frappe.db.set_value("Tafsili Group", group, "disabled", 0)

	leaves = {}
	for key, code, title in (
		("person_a", "10", "شخص آزمایشی بین‌شرکتی الف"),
		("person_b", "11", "شخص آزمایشی بین‌شرکتی ب"),
	):
		leaf = frappe.db.get_value(
			"Tafsili Leaf",
			{
				"company": company.name,
				"tafsili_group": group,
				"leaf_code": code,
			},
			"name",
		)
		if not leaf:
			leaf = (
				frappe.get_doc(
					{
						"doctype": "Tafsili Leaf",
						"company": company.name,
						"tafsili_group": group,
						"leaf_code": code,
						"leaf_title": title,
					}
				)
				.insert(ignore_permissions=True)
				.name
			)
		elif frappe.db.get_value("Tafsili Leaf", leaf, "disabled"):
			frappe.db.set_value("Tafsili Leaf", leaf, "disabled", 0)
		leaves[key] = leaf

	for account_name in (debit_account, credit_account):
		account = frappe.get_doc("Account", account_name)
		set_account_layers(account, [{"layer_number": 1, "tafsili_group": group, "mandatory": 1}])
		account.save(ignore_permissions=True)

	debit_allocation = get_or_create_allocation(company.name, debit_account, {"1": leaves["person_a"]})[
		"name"
	]
	credit_allocation = get_or_create_allocation(company.name, credit_account, {"1": leaves["person_b"]})[
		"name"
	]
	return {
		"company": company.name,
		"accounts": {"debit": debit_account, "credit": credit_account},
		"tafsili_group": group,
		"tafsili_leaves": leaves,
		"allocations": {"debit": debit_allocation, "credit": credit_allocation},
	}


def _inter_company_sample_names():
	debit_account = frappe.db.get_value(
		"Account", {"company": INTER_COMPANY, "account_number": "120101"}, "name"
	)
	credit_account = frappe.db.get_value(
		"Account", {"company": INTER_COMPANY, "account_number": "120102"}, "name"
	)
	group = frappe.db.get_value("Tafsili Group", {"company": INTER_COMPANY, "group_code": "10"}, "name")
	person_a = frappe.db.get_value(
		"Tafsili Leaf",
		{
			"company": INTER_COMPANY,
			"tafsili_group": group,
			"leaf_code": "10",
		},
		"name",
	)
	person_b = frappe.db.get_value(
		"Tafsili Leaf",
		{
			"company": INTER_COMPANY,
			"tafsili_group": group,
			"leaf_code": "11",
		},
		"name",
	)
	if not all((debit_account, credit_account, group, person_a, person_b)):
		frappe.throw("Create the inter-company Tafsili sample dataset before verification.")
	return {
		"debit_account": debit_account,
		"credit_account": credit_account,
		"debit_allocation": get_or_create_allocation(INTER_COMPANY, debit_account, {"1": person_a})["name"],
		"credit_allocation": get_or_create_allocation(INTER_COMPANY, credit_account, {"1": person_b})["name"],
	}


def _root_account(company, root_type):
	for row in frappe.get_all(
		"Account",
		filters={"company": company, "root_type": root_type, "is_group": 1},
		fields=["name", "parent_account", "lft"],
		order_by="lft asc",
	):
		if not row.parent_account:
			return row.name
	frappe.throw(f"No {root_type} root account exists for {company}.")


def _ensure_account(company, title, number, parent, is_group=0, account_type=None, account_currency=None):
	existing = frappe.db.get_value("Account", {"company": company, "account_number": number}, "name")
	if existing:
		return existing

	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": company,
				"account_name": title,
				"account_number": number,
				"parent_account": parent,
				"is_group": is_group,
				"account_type": account_type,
				"account_currency": account_currency,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _ensure_tafsili_groups():
	names = {}
	for key, values in GROUPS.items():
		name = frappe.db.get_value(
			"Tafsili Group", {"company": COMPANY, "group_code": values["code"]}, "name"
		)
		if not name:
			name = (
				frappe.get_doc(
					{
						"doctype": "Tafsili Group",
						"company": COMPANY,
						"group_code": values["code"],
						"group_title": values["title"],
						"disabled": 0,
					}
				)
				.insert(ignore_permissions=True)
				.name
			)
		elif frappe.db.get_value("Tafsili Group", name, "disabled"):
			frappe.db.set_value("Tafsili Group", name, "disabled", 0)
		names[key] = name
	return names


def _ensure_tafsili_leaves(groups):
	names = {}
	for key, values in LEAVES.items():
		group = groups[values["group"]]
		name = frappe.db.get_value(
			"Tafsili Leaf",
			{"company": COMPANY, "tafsili_group": group, "leaf_code": values["code"]},
			"name",
		)
		if not name:
			name = (
				frappe.get_doc(
					{
						"doctype": "Tafsili Leaf",
						"company": COMPANY,
						"tafsili_group": group,
						"leaf_code": values["code"],
						"leaf_title": values["title"],
						"disabled": values.get("disabled", 0),
					}
				)
				.insert(ignore_permissions=True)
				.name
			)
		elif frappe.db.get_value("Tafsili Leaf", name, "disabled") != values.get("disabled", 0):
			frappe.db.set_value("Tafsili Leaf", name, "disabled", values.get("disabled", 0))
		names[key] = name

	frappe.db.set_value("Tafsili Group", groups["disabled"], "disabled", 1)
	return names


def _configure_account_cases(accounts, groups, leaves):
	for key, case in ACCOUNT_CASES.items():
		account = frappe.get_doc("Account", accounts[key])
		if key == "alternative_restricted":
			set_account_layers(
				account,
				[
					{
						"layer_number": 1,
						"mandatory": 1,
						"restriction_type": "Entire Group",
						"tafsili_group": groups["people"],
					},
					{
						"layer_number": 1,
						"mandatory": 1,
						"restriction_type": "Specific Leaf",
						"tafsili_group": groups["contracts"],
						"tafsili_leaf": leaves["contract_a"],
					},
				],
			)
		else:
			set_account_layers(
				account,
				[
					{"layer_number": number, "tafsili_group": groups[group_key], "mandatory": mandatory}
					for number, (group_key, mandatory) in enumerate(case["rules"], 1)
				],
			)
		account.save(ignore_permissions=True)


def _configure_transaction_account_rules(accounts, groups):
	for account_key, account_rules in TRANSACTION_ACCOUNT_RULES.items():
		account = frappe.get_doc("Account", accounts[account_key])
		set_account_layers(
			account,
			[
				{"layer_number": number, "tafsili_group": groups[group_key], "mandatory": mandatory}
				for number, (group_key, mandatory) in enumerate(account_rules, 1)
			],
		)
		account.save(ignore_permissions=True)


def _ensure_allocations(accounts, leaves):
	selections = {
		"single_mandatory": {"1": leaves["person_a"]},
		"single_optional_selected": {"1": leaves["contract_a"]},
		"multiple_mandatory": {
			"1": leaves["person_a"],
			"2": leaves["contract_a"],
			"3": leaves["branch_a"],
		},
		"multiple_mixed_required_only": {"1": leaves["person_b"], "3": leaves["branch_b"]},
		"multiple_mixed_all": {
			"1": leaves["person_b"],
			"2": leaves["contract_b"],
			"3": leaves["branch_b"],
		},
		"receivable_person_a": {"1": leaves["person_a"]},
		"receivable_person_b": {"1": leaves["person_b"]},
		"payable_person_a": {"1": leaves["person_a"]},
		"payable_person_b": {"1": leaves["person_b"]},
		"foreign_bank_usd_person_a": {"1": leaves["person_a"]},
		"foreign_bank_usd_person_b": {"1": leaves["person_b"]},
		"foreign_bank_eur_person_a": {"1": leaves["person_a"]},
		"foreign_bank_eur_person_b": {"1": leaves["person_b"]},
	}
	account_keys = {
		"single_mandatory": "single_mandatory",
		"single_optional_selected": "single_optional",
		"multiple_mandatory": "multiple_mandatory",
		"multiple_mixed_required_only": "multiple_mixed",
		"multiple_mixed_all": "multiple_mixed",
		"receivable_person_a": "receivable",
		"receivable_person_b": "receivable",
		"payable_person_a": "payable",
		"payable_person_b": "payable",
		"foreign_bank_usd_person_a": "foreign_bank_usd",
		"foreign_bank_usd_person_b": "foreign_bank_usd",
		"foreign_bank_eur_person_a": "foreign_bank_eur",
		"foreign_bank_eur_person_b": "foreign_bank_eur",
	}
	return {
		key: get_or_create_allocation(COMPANY, accounts[account_keys[key]], selection)["name"]
		for key, selection in selections.items()
	}


def _ensure_transaction_masters(company, accounts):
	customer_group = _first_leaf("Customer Group")
	territory = _first_leaf("Territory")
	supplier_group = _first_leaf("Supplier Group")
	item_group = _first_leaf("Item Group")

	customer = _ensure_party(
		"Customer",
		"مشتری آزمایشی صندوق",
		{
			"customer_name": "مشتری آزمایشی صندوق",
			"customer_type": "Company",
			"customer_group": customer_group,
			"territory": territory,
		},
	)
	customer_b = _ensure_party(
		"Customer",
		"مشتری آزمایشی دوم صندوق",
		{
			"customer_name": "مشتری آزمایشی دوم صندوق",
			"customer_type": "Company",
			"customer_group": customer_group,
			"territory": territory,
		},
	)
	supplier = _ensure_party(
		"Supplier",
		"تأمین‌کننده آزمایشی صندوق",
		{
			"supplier_name": "تأمین‌کننده آزمایشی صندوق",
			"supplier_type": "Company",
			"supplier_group": supplier_group,
		},
	)
	supplier_b = _ensure_party(
		"Supplier",
		"تأمین‌کننده آزمایشی دوم صندوق",
		{
			"supplier_name": "تأمین‌کننده آزمایشی دوم صندوق",
			"supplier_type": "Company",
			"supplier_group": supplier_group,
		},
	)

	stock_item = _ensure_item(
		"TEST-STOCK-ITEM",
		"کالای انباری آزمایشی",
		item_group,
		is_stock_item=1,
	)
	service_item = _ensure_item(
		"TEST-SERVICE-ITEM",
		"خدمت آزمایشی",
		item_group,
		is_stock_item=0,
	)

	project = frappe.db.get_value(
		"Project", {"project_name": "پروژه آزمایشی صندوق", "company": company.name}, "name"
	)
	if not project:
		project = (
			frappe.get_doc(
				{
					"doctype": "Project",
					"project_name": "پروژه آزمایشی صندوق",
					"company": company.name,
					"status": "Open",
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	bank = frappe.db.get_value("Bank", {"bank_name": "بانک آزمایشی صندوق"}, "name")
	if not bank:
		bank = (
			frappe.get_doc({"doctype": "Bank", "bank_name": "بانک آزمایشی صندوق"})
			.insert(ignore_permissions=True)
			.name
		)
	bank_account = frappe.db.get_value(
		"Bank Account", {"company": company.name, "account": accounts["bank"]}, "name"
	)
	if not bank_account:
		bank_account = (
			frappe.get_doc(
				{
					"doctype": "Bank Account",
					"account_name": "حساب بانکی آزمایشی صندوق",
					"bank": bank,
					"is_company_account": 1,
					"company": company.name,
					"account": accounts["bank"],
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	warehouses = frappe.get_all(
		"Warehouse", filters={"company": company.name, "is_group": 0, "disabled": 0}, pluck="name"
	)
	return {
		"customer": customer,
		"customer_b": customer_b,
		"supplier": supplier,
		"supplier_b": supplier_b,
		"stock_item": stock_item,
		"service_item": service_item,
		"project": project,
		"bank": bank,
		"bank_account": bank_account,
		"cost_center": company.cost_center,
		"warehouses": warehouses,
	}


def _first_leaf(doctype):
	name = frappe.db.get_value(doctype, {"is_group": 0}, "name")
	if not name:
		frappe.throw(f"No selectable {doctype} exists for the test dataset.")
	return name


def _ensure_party(doctype, name, values):
	name_field = "customer_name" if doctype == "Customer" else "supplier_name"
	existing = frappe.db.get_value(doctype, {name_field: name}, "name")
	if existing:
		return existing
	return frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True).name


def _ensure_item(item_code, item_name, item_group, is_stock_item):
	if frappe.db.exists("Item", item_code):
		return item_code
	return (
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_name": item_name,
				"item_group": item_group,
				"stock_uom": "Nos",
				"is_stock_item": is_stock_item,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _account_case_names():
	return {
		key: frappe.db.get_value("Account", {"company": COMPANY, "account_number": values["number"]}, "name")
		for key, values in ACCOUNT_CASES.items()
	}


def _account_by_number(account_number):
	account = frappe.db.get_value("Account", {"company": COMPANY, "account_number": account_number}, "name")
	if not account:
		frappe.throw(f"Sample account {account_number} does not exist for {COMPANY}.")
	return account


def _transaction_master_names():
	company = frappe.get_doc("Company", COMPANY)
	warehouse = frappe.db.get_value("Warehouse", {"company": COMPANY, "is_group": 0, "disabled": 0}, "name")
	return {
		"customer": frappe.db.get_value("Customer", {"customer_name": "مشتری آزمایشی صندوق"}, "name"),
		"customer_b": frappe.db.get_value("Customer", {"customer_name": "مشتری آزمایشی دوم صندوق"}, "name"),
		"supplier": frappe.db.get_value("Supplier", {"supplier_name": "تأمین‌کننده آزمایشی صندوق"}, "name"),
		"supplier_b": frappe.db.get_value(
			"Supplier", {"supplier_name": "تأمین‌کننده آزمایشی دوم صندوق"}, "name"
		),
		"service_item": "TEST-SERVICE-ITEM",
		"cost_center": company.cost_center,
		"warehouse": warehouse,
	}


def _group_names():
	return {
		key: frappe.db.get_value("Tafsili Group", {"company": COMPANY, "group_code": values["code"]}, "name")
		for key, values in GROUPS.items()
	}


def _leaf_names():
	groups = _group_names()
	return {
		key: frappe.db.get_value(
			"Tafsili Leaf",
			{
				"company": COMPANY,
				"tafsili_group": groups[values["group"]],
				"leaf_code": values["code"],
			},
			"name",
		)
		for key, values in LEAVES.items()
	}
