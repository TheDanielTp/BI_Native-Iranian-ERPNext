"""Tripwires for what the Tafsili code relies on in ERPNext and Frappe (design 9, "Upgrade safety"), and the guards.

One check per internal we depend on: after an ERPNext or Frappe upgrade the failing check names what moved. They read
source text and signatures (the behaviour is covered by the other suites) so a rename or a changed order is caught even
where no scenario happens to run it.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_contract.run_all``.
"""

import inspect

import frappe

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili import preflight, safety
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers


def run_all():
	results = {}
	for check in (
		run_gl_dict_contract,
		run_ledger_pipeline_contract,
		run_repost_contract,
		run_voucher_contract,
		run_frappe_contract,
		run_constraint_contract,
		run_savepoint_hygiene_check,
		run_preflight_check,
	):
		results[check.__name__] = check()
	return results


def _source(function):
	return inspect.getsource(function)


def _params(function):
	return list(inspect.signature(function).parameters)


def run_gl_dict_contract():
	from erpnext.accounts import general_ledger
	from erpnext.controllers import accounts_controller

	# Stage B wraps get_gl_dict: the signature and the way it is called are what the extension assumes.
	assert _params(accounts_controller.AccountsController.get_gl_dict) == [
		"self",
		"args",
		"account_currency",
		"item",
	]
	assert _params(accounts_controller.update_gl_dict_with_app_based_fields) == ["doc", "gl_dict"], (
		"the app hook sees the document and the dict only, never the account (why stage B is an extension)"
	)
	# The merge key does not contain Tafsili: a row that carries a layer must be kept apart with _skip_merge.
	merge_properties = general_ledger.get_merge_properties([])
	assert not any("tafsili" in str(item) for item in merge_properties), merge_properties
	assert "_skip_merge" in _source(general_ledger.merge_similar_entries)
	# Every posting doctype that carries Tafsili is extended by our mixin.
	hooks = frappe.get_hooks("extend_doctype_class") or {}
	for doctype in ("Journal Entry", "Sales Invoice", "Purchase Invoice"):
		assert doctype in hooks, f"{doctype} is no longer extended"
		assert any("Tafsili" in cls.__name__ for cls in type(frappe.new_doc(doctype)).__mro__), (
			f"{doctype} does not run our get_gl_dict"
		)
	return "ok"


def run_ledger_pipeline_contract():
	from erpnext.accounts import general_ledger

	# make_entry submits the GL Entry, so before_validate runs on every insert.
	assert "gle.submit()" in _source(general_ledger.make_entry)
	assert "gle.flags.from_repost" in _source(general_ledger.make_entry)
	# Cost-center allocation comes before the merge and works on deep copies; the round-off row takes the first part.
	process = _source(general_ledger.process_gl_map)
	assert process.index("distribute_gl_based_on_cost_center_allocation") < process.index(
		"merge_similar_entries"
	)
	distribute = _source(general_ledger.distribute_gl_based_on_cost_center_allocation)
	# ERPNext 16.55 moved the split into its own function (with cumulative rounding).
	split = _source(general_ledger.split_gl_entry_by_cost_center_allocation)
	assert "round_off_account" in distribute and "copy.deepcopy" in split
	# An accounting-dimension offsetting row is a copy of the original with the account swapped.
	assert ".copy()" in _source(general_ledger.make_acc_dimensions_offsetting_entry)
	# Cancellation: the mirror rows, the exact remark the immutable-ledger mode relies on, and where they come from.
	reverse = _source(general_ledger.make_reverse_gl_entries)
	assert '"On cancellation of " + new_gle["voucher_no"]' in reverse
	assert "immutable_ledger_enabled" in reverse and '"is_cancelled"] = 0' in reverse
	assert "copy.deepcopy(entry)" in reverse, (
		"mirror rows are copies of the rows they mirror (stored values included)"
	)
	return "ok"


def run_repost_contract():
	from erpnext.accounts.doctype.repost_accounting_ledger import repost_accounting_ledger as repost
	from erpnext.stock.doctype.repost_item_valuation import repost_item_valuation

	assert "through_repost_accounting_ledger" in _source(repost)
	assert "through_repost_item_valuation" in _source(repost_item_valuation)
	# A voucher that fails to repost is recorded as Failed (not aborting the rest): the reason a repost must not refuse.
	assert '"Failed"' in _source(repost.repost)
	assert "_repost_pe_je" in _source(repost._repost_vouchers)
	return "ok"


def run_voucher_contract():
	from erpnext.accounts.doctype.journal_entry import journal_entry
	from erpnext.accounts.doctype.payment_entry import payment_entry

	# A journal entry of more than 100 rows is submitted in a background job (a refusal found only at the GL would
	# then be a failed job): stage A therefore completes at validate time.
	assert "len(self.accounts) > 100" in _source(journal_entry), "the background-submit threshold moved"
	# Cost center and project stay editable after submit (the post-submit recompute relies on it) and trigger a repost.
	meta = frappe.get_meta("Journal Entry Account")
	assert meta.get_field("cost_center").allow_on_submit and meta.get_field("project").allow_on_submit
	assert "check_if_fields_updated" in _source(journal_entry.JournalEntry.on_update_after_submit)
	# A Payment Entry rebuilds its ledger from the document when it is cancelled: the mirror rows have no stored Tafsili.
	assert "build_gl_map" in _source(payment_entry.PaymentEntry.make_gl_entries)
	# A party row's party and the posting's cost center are on the GL row (stage C derives from them).
	for field in ("party_type", "party", "cost_center", "project"):
		assert frappe.get_meta("GL Entry").has_field(field), field
	return "ok"


def run_frappe_contract():
	from frappe.model import rename_doc
	from frappe.model.document import Document

	# The refusal can carry a button; rollbacks run callbacks; a saved document remembers how it was.
	assert "primary_action" in _params(frappe.throw)
	assert (
		hasattr(frappe.db, "after_rollback")
		and hasattr(frappe.db, "add_unique")
		and hasattr(frappe.db, "add_index")
	)
	assert hasattr(Document, "get_doc_before_save")
	# before_update_after_submit exists and update-after-submit compares with the database (the post-submit design).
	assert "before_update_after_submit" in _source(Document.run_before_save_methods)
	assert "_validate_update_after_submit" in _source(Document.validate_update_after_submit)
	# Account merge is rename_doc with merge, and renaming updates dynamic links (references) by SQL.
	from erpnext.accounts.doctype.account import account

	assert "rename_doc" in _source(account.merge_account) and "merge" in _source(account.merge_account)
	assert hasattr(rename_doc, "rename_dynamic_links")
	# ERPNext lets one GL account belong to one Bank Account only (a Moein with several banks is told apart by Tafsili).
	from erpnext.accounts.doctype.bank_account import bank_account

	assert "is already used by" in _source(bank_account.BankAccount.validate_account)
	# A job's identity, for the refusal log.
	from frappe.utils import background_jobs

	assert "frappe.local.job" in _source(background_jobs.execute_job)
	return "ok"


def run_constraint_contract():
	"""Composite keys survive a migrate: they are created in on_doctype_update."""
	wanted = {
		"Tafsili Group": {"unique_tafsili_group_code"},
		"Tafsili Leaf": {"unique_tafsili_leaf_code"},
		"Tafsili Leaf Reference": {"unique_tafsili_reference", "tafsili_reference_master_index"},
		"Tafsili Group Master": {"unique_tafsili_default_group"},
	}
	for doctype, names in wanted.items():
		have = {row[2] for row in frappe.db.sql(f"show index from `tab{doctype}`")}
		assert names <= have, (doctype, names - have)
	return "ok"


@_isolated
def run_savepoint_hygiene_check():
	group = _group(COMPANY, "9701", "hygiene")
	made, error = safety.run_in_savepoint("ok", lambda: _leaf(COMPANY, group.name, "1", "kept").name)
	assert made and error is None and frappe.db.exists("Tafsili Leaf", made)

	def refused():
		_leaf(COMPANY, group.name, "2", "undone")
		frappe.throw("refused after writing")

	before = len(frappe.local.message_log)
	result, error = safety.run_in_savepoint("refused", refused)
	assert result is None and isinstance(error, frappe.ValidationError)
	assert not frappe.db.exists("Tafsili Leaf", {"tafsili_group": group.name, "leaf_title": "undone"}), (
		"writes undone"
	)
	assert len(frappe.local.message_log) == before, "no red dialog follows"
	assert frappe.db.exists("Tafsili Leaf", made), "the work before the savepoint stays"

	# A duplicate code is a validation error too.
	result, error = safety.run_in_savepoint("duplicate", lambda: _leaf(COMPANY, group.name, "1", "again"))
	assert result is None and error is not None

	# Anything else (a deadlock, a programming error) propagates: the savepoint may be gone.
	def broken():
		raise RuntimeError("not a validation error")

	_expect_error(lambda: safety.run_in_savepoint("broken", broken), "not a validation error")
	return "ok"


@_isolated
def run_preflight_check():
	# The test company names no system accounts: make one, inside the savepoint.
	system = _plain_account(COMPANY, "Zz Preflight Round Off")
	frappe.db.set_value("Company", COMPANY, "round_off_account", system)
	group = _group(COMPANY, "9702", "preflight")
	default = _leaf(COMPANY, group.name, "1", "default")
	assert preflight.system_account_labels(system), "the round-off account is recognised as a system account"
	plain = _plain_account(COMPANY, "Zz Preflight Plain")
	assert preflight.system_account_labels(plain) == []

	frappe.local.message_log.clear()
	_set_layers(system, {1: (1, [(group.name, rules.ALL, [])])})
	risks = preflight.layer_risks(system)
	assert risks and "round" in risks[0].lower(), risks
	assert any("system account" in str(m).lower() for m in frappe.local.message_log), "the save said so"
	assert system in [account for account, _message in preflight.system_account_risks(COMPANY)]
	# A default leaf with the setting to use it, or an optional layer, removes the risk.
	doc = frappe.get_doc("Account", system)
	doc.tafsili_layers[0].default_leaf = default.name
	doc.tafsili_layers[0].if_master_has_no_leaf = rules.USE_DEFAULT
	doc.save(ignore_permissions=True)
	assert preflight.layer_risks(system) == []
	rules.clear_cache(system)
	_set_layers(system, {1: (0, [(group.name, rules.ALL, [])])})
	assert preflight.layer_risks(system) == []
	return "ok"
