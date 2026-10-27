"""Checks for the account tools (slice B6): copy a layer setup, apply it below a group account, inherit on create (opt-in).

Run with ``bench --site <site> execute rahparvaz.tafsili.test_account_tools.run_all``. Every check runs in a savepoint in the
test company.
"""

import frappe

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili import account_tools
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY, _account_by_number
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers

OTHER = "شرکت آزمایشی بین‌شرکتی صندوق"


def run_all():
	return {check.__name__: check() for check in (run_copy_check, run_apply_below_check, run_inherit_check)}


def _world():
	people = _group(COMPANY, "9641", "tools persons")
	costs = _group(COMPANY, "9642", "tools costs")
	special = _leaf(COMPANY, people.name, "1", "special")
	source = _plain_account(COMPANY, "Zz Tools Source")
	doc = _set_layers(
		source,
		{
			1: (1, [(people.name, rules.ONLY, [special.name])]),
			2: (0, [(costs.name, rules.ALL, [])]),
		},
	)
	doc.tafsili_layers[0].default_leaf = special.name
	doc.tafsili_layers[0].if_master_has_no_leaf = rules.USE_DEFAULT
	doc.save(ignore_permissions=True)
	return people, costs, special, source


@_isolated
def run_copy_check():
	people, costs, special, source = _world()
	one, two = _plain_account(COMPANY, "Zz Tools One"), _plain_account(COMPANY, "Zz Tools Two")
	assert not rules.get_layers(one)
	result = account_tools.copy_layers(source, [one, two, source, one])
	assert result["copied"] == [one, two] and not result["failed"], result
	assert (
		account_tools.signature(one) == account_tools.signature(two) == account_tools.signature(source) != ()
	)
	copied = rules.get_layers(one)
	assert (
		copied[1].mandatory
		and copied[1].default_leaf == special.name
		and copied[1].if_no_leaf == rules.USE_DEFAULT
	)
	assert copied[1].targets[people.name].scope == rules.ONLY and copied[1].targets[people.name].leaves == {
		special.name
	}
	assert not copied[2].mandatory and costs.name in copied[2].targets

	# One failing target does not stop the others: a group account, another company's account, an account whose layer is in use.
	group_account = frappe.db.get_value("Account", one, "parent_account")
	foreign = frappe.db.get_value("Account", {"company": OTHER, "is_group": 0}, "name")
	used = _plain_account(COMPANY, "Zz Tools Used")
	other_layers = _group(COMPANY, "9643", "tools other")
	_set_layers(used, {3: (0, [(other_layers.name, rules.ALL, [])])})
	leaf = _leaf(COMPANY, other_layers.name, "1", "in use")
	from rahparvaz.tafsili.test_stages import _gl

	entry = _gl(used, tafsili_3=leaf.name)
	entry.flags.skip_tafsili_validation = True
	entry.insert(ignore_permissions=True)
	fresh = _plain_account(COMPANY, "Zz Tools Fresh")
	result = account_tools.copy_layers(source, [group_account, foreign, used, fresh])
	failed = dict(result["failed"])
	assert result["copied"] == [fresh], result
	assert "group" in failed[group_account] and "another company" in failed[foreign]
	assert "cannot be removed" in failed[used] or "used by postings" in failed[used], failed[used]
	assert account_tools.signature(used) != account_tools.signature(source), (
		"a refused target is left as it was"
	)
	_expect_error(
		lambda: account_tools.copy_layers(_plain_account(COMPANY, "Zz Tools Empty"), [one]),
		"no Tafsili layers",
	)
	return "ok"


@_isolated
def run_apply_below_check():
	_people, costs, _special, source = _world()
	parent = _account_by_number("110203")
	parent_group = frappe.db.get_value("Account", parent, "parent_account")
	assert parent in [row["name"] for row in account_tools.accounts_below(parent_group)]
	holder = (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": "Zz Tools Folder",
				"parent_account": parent_group,
				"is_group": 1,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
	children = [
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": f"Zz Tools Child {i}",
				"parent_account": holder,
				"is_group": 0,
			}
		)
		.insert(ignore_permissions=True)
		.name
		for i in range(3)
	]
	preset = _set_layers(children[0], {1: (0, [(costs.name, rules.ALL, [])])})
	listing = {row["name"]: row["has_layers"] for row in account_tools.accounts_below(holder)}
	assert listing == {children[0]: 1, children[1]: 0, children[2]: 0}, listing
	result = account_tools.apply_below(source, holder)  # only the accounts without layers
	assert sorted(result["copied"]) == sorted(children[1:]) and not result["failed"], result
	assert account_tools.signature(children[0]) != account_tools.signature(source), (
		"an account that has its own layers is kept"
	)
	assert account_tools.signature(children[1]) == account_tools.signature(source)
	result = account_tools.apply_below(source, holder, only_empty=False)
	assert sorted(result["copied"]) == sorted(children), result
	assert account_tools.signature(children[0]) == account_tools.signature(source)
	assert preset
	return "ok"


@_isolated
def run_inherit_check():
	_people, costs, _special, source = _world()
	parent_group = (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": "Zz Tools Inherit Folder",
				"parent_account": frappe.db.get_value(
					"Account", _account_by_number("110203"), "parent_account"
				),
				"is_group": 1,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)

	def new_child(name):
		return (
			frappe.get_doc(
				{
					"doctype": "Account",
					"company": COMPANY,
					"account_name": name,
					"parent_account": parent_group,
					"is_group": 0,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	# Off by default: the company decides each account.
	first = new_child("Zz Tools Inherit 1")
	assert not rules.get_layers(first)
	account_tools.copy_layers(source, [first])
	frappe.db.set_value("Tafsili Settings", None, "inherit_layers_on_create", 1)
	try:
		second = new_child("Zz Tools Inherit 2")
		assert account_tools.signature(second) == account_tools.signature(source), (
			"siblings all share one setup: inherited"
		)
		# Siblings that differ: nothing to inherit.
		_set_layers(second, {1: (0, [(costs.name, rules.ALL, [])])})
		third = new_child("Zz Tools Inherit 3")
		assert not rules.get_layers(third), "no common setup"
		# A new account under a folder with no layered account, and a group account, inherit nothing.
		empty_folder = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"company": COMPANY,
					"account_name": "Zz Tools Empty Folder",
					"parent_account": frappe.db.get_value(
						"Account", _account_by_number("110203"), "parent_account"
					),
					"is_group": 1,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		child = frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": "Zz Tools Lone",
				"parent_account": empty_folder,
				"is_group": 0,
			}
		).insert(ignore_permissions=True)
		assert not rules.get_layers(child.name)
	finally:
		frappe.db.set_value("Tafsili Settings", None, "inherit_layers_on_create", 0)
	return "ok"
