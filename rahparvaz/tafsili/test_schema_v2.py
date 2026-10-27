"""Checks for the Tafsili v2 schema (slice A1): types, groups, leaf codes, constraints, migration.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_schema_v2.run_all``. Every check runs
inside a savepoint that is rolled back.
"""

import frappe

from rahparvaz.memorandum.test_memorandum import _company, _expect_error, _isolated
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili import numbering, settings
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers
from rahparvaz.tafsili.type_templates import SHIPPED, ensure_shipped_types, general_type


def run_all():
	results = {}
	for check in (
		run_type_check,
		run_group_check,
		run_leaf_code_check,
		run_constraint_check,
		run_reference_check,
		run_layer_setting_check,
		run_migration_check,
	):
		check()
		results[check.__name__] = "ok"
	return results


def _type(key):
	return frappe.db.get_value("Tafsili Type", {"type_key": key}, "name")


def _clear_defaults(company):
	"""The test company keeps persistent sample groups (sample_v2) that already hold default boxes: start from
	none (the savepoint of the check rolls this back)."""
	frappe.db.sql(
		"""update `tabTafsili Group Master` master join `tabTafsili Group` grp on grp.name = master.parent
		set master.default_for_company = 0, master.default_key = null where grp.company = %s""",
		company,
	)


def _db_rejects(sql, values=()):
	"""Run a statement that the database itself must refuse (a constraint), without losing the transaction."""
	frappe.db.savepoint("db_rejects")
	try:
		frappe.db.sql(sql, values)
	except Exception as error:  # noqa: BLE001
		frappe.db.rollback(save_point="db_rejects")
		return str(error)
	frappe.db.rollback(save_point="db_rejects")
	raise AssertionError("The database accepted a statement that a constraint must refuse.")


@_isolated
def run_type_check():
	keys = {row[0] for row in SHIPPED}
	assert keys <= set(frappe.get_all("Tafsili Type", pluck="type_key")), "every shipped type exists"
	assert ensure_shipped_types() == [], "creating the shipped types again changes nothing"
	person = frappe.get_doc("Tafsili Type", _type("person"))
	assert {row.master_doctype for row in person.masters} == {
		"Customer",
		"Supplier",
		"Employee",
		"Shareholder",
	}
	assert not frappe.get_doc("Tafsili Type", general_type()).masters
	assert person.is_system
	_expect_error(person.delete, "cannot be deleted")
	person.type_key = "other"
	_expect_error(person.save, "cannot change")
	person.reload()
	person.append("masters", {"master_doctype": "Customer"})
	_expect_error(person.save, "listed twice")
	# A company makes its own type and nothing forces it onto an account.
	mine = frappe.get_doc(
		{
			"doctype": "Tafsili Type",
			"type_name": "Zz custom type",
			"masters": [{"master_doctype": "Customer"}],
		}
	)
	mine.insert(ignore_permissions=True)
	assert not mine.is_system
	mine.delete()


@_isolated
def run_group_check():
	company = _company()
	_clear_defaults(company)
	# A group made from a type copies the type's masters; the type stays a label and a template.
	first = _group(company, "9301", "persons", tafsili_type=_type("person"))
	assert {row.master_doctype for row in first.masters} == {
		"Customer",
		"Supplier",
		"Employee",
		"Shareholder",
	}
	assert all(row.default_for_company for row in first.masters), (
		"the first group is the default for each master"
	)
	assert all(row.default_key for row in first.masters)
	# A second group of the same type is not a default (the box is not ticked) and has no key.
	second = _group(company, "9302", "persons 2", tafsili_type=_type("person"))
	assert not any(row.default_for_company for row in second.masters)
	assert (
		frappe.db.sql(
			"select count(*) from `tabTafsili Group Master` where parent = %s and default_key is null",
			second.name,
		)[0][0]
		== 4
	), "an unset key is stored as NULL, not as an empty string"
	second.masters[0].default_for_company = 1
	_expect_error(second.save, "already the default group")
	second.reload()
	# Editing the type afterwards changes no group.
	person = frappe.get_doc("Tafsili Type", _type("person"))
	person.append("masters", {"master_doctype": "Project"})
	person.save(ignore_permissions=True)
	first.reload()
	assert "Project" not in {row.master_doctype for row in first.masters}
	# A group made without a type is General and has no master.
	plain = _group(company, "9303", "plain")
	assert plain.tafsili_type == general_type() and not plain.masters
	assert plain.code_mode == "Auto number" and plain.code_start == 1 and plain.code_width == 0
	# Disabling the default clears its boxes and takes the leaves out of new postings.
	first.disabled = 1
	first.save(ignore_permissions=True)
	assert not any(row.default_for_company for row in first.masters)
	second.reload()
	second.masters[0].default_for_company = 1
	second.save(ignore_permissions=True)  # now free
	# A master row cannot be listed twice; the company cannot change.
	second.append("masters", {"master_doctype": "Customer"})
	_expect_error(second.save, "listed twice")
	_expect_error(lambda: _group(company, "9303", "dup"), "unique")
	_expect_error(lambda: _group(company, "9304", "bad", code_width=16), "between 0 and 15")
	_expect_error(lambda: _group(company, "9305", "bad", code_start=-3), "1 or more")


@_isolated
def run_leaf_code_check():
	company = _company()
	auto = _group(company, "9311", "auto", code_start=1001, code_width=0)
	one = frappe.get_doc(
		{"doctype": "Tafsili Leaf", "company": company, "tafsili_group": auto.name, "leaf_title": "a"}
	)
	one.insert(ignore_permissions=True)
	assert one.leaf_code == "1001" and one.code_number == 1001, (
		"auto number starts at the group's first number"
	)
	two = frappe.get_doc(
		{"doctype": "Tafsili Leaf", "company": company, "tafsili_group": auto.name, "leaf_title": "b"}
	)
	two.insert(ignore_permissions=True)
	assert two.leaf_code == "1002"
	assert not two.name.startswith("TFL-") and len(two.name) >= 8, "new leaves are named at random"
	# A typed code is kept, and numbering continues after the highest.
	typed = _leaf(company, auto.name, "5000", "typed")
	assert typed.leaf_code == "5000"
	three = frappe.get_doc(
		{"doctype": "Tafsili Leaf", "company": company, "tafsili_group": auto.name, "leaf_title": "c"}
	)
	three.insert(ignore_permissions=True)
	assert three.leaf_code == "5001", "numbering continues from the group's highest"
	# Leading zeros are real; "01" and "1" are the same number.
	zero = _group(company, "9312", "zeros", code_width=4)
	padded = frappe.get_doc(
		{"doctype": "Tafsili Leaf", "company": company, "tafsili_group": zero.name, "leaf_title": "z"}
	)
	padded.insert(ignore_permissions=True)
	assert padded.leaf_code == "0001" and padded.code_number == 1
	_expect_error(lambda: _leaf(company, zero.name, "1", "same number"), "unique within its Tafsili Group")
	_expect_error(lambda: _leaf(company, zero.name, "01", "same number"), "unique within its Tafsili Group")
	kept = _leaf(company, zero.name, "007", "bond")
	assert kept.leaf_code == "007" and kept.code_number == 7, "a typed code keeps its leading zeros"
	# A manual group requires the code; the 15-digit limit holds; a code is digits only.
	manual = _group(company, "9313", "manual", code_mode="Manual")
	_expect_error(
		lambda: frappe.get_doc(
			{"doctype": "Tafsili Leaf", "company": company, "tafsili_group": manual.name, "leaf_title": "m"}
		).insert(),
		"does not number",
	)
	_expect_error(lambda: _leaf(company, manual.name, "1" * 16, "long"), "at most 15 digits")
	_expect_error(lambda: _leaf(company, manual.name, "12a", "letters"), "digits only")
	assert _leaf(company, manual.name, "9" * 15, "widest").code_number == 10**15 - 1
	# Two writers took the same next number: the second one takes the following one, no error shown.
	original = numbering.next_number
	frappe.clear_messages()
	try:
		numbering.next_number = lambda group, start=1, floor=None: 1001
		again = frappe.get_doc(
			{"doctype": "Tafsili Leaf", "company": company, "tafsili_group": auto.name, "leaf_title": "late"}
		)
		again.insert(ignore_permissions=True)
	finally:
		numbering.next_number = original
	assert again.leaf_code == "1003", again.leaf_code
	assert not frappe.local.message_log, "the retry leaves no message behind"
	# A leaf cannot lose its code afterwards.
	again.leaf_code = ""
	_expect_error(again.save, "Leaf Code is required")


@_isolated
def run_constraint_check():
	company = _company()
	_clear_defaults(company)
	group = _group(company, "9321", "constraints", tafsili_type=_type("person"))
	leaf = _leaf(company, group.name, "1", "one")
	assert "unique_tafsili_group_code" in _db_rejects(
		"""insert into `tabTafsili Group` (name, company, group_code, group_title) values ('ZZ-DUP', %s, '9321', 'dup')""",
		company,
	)
	assert "unique_tafsili_leaf_code" in _db_rejects(
		"""insert into `tabTafsili Leaf` (name, company, tafsili_group, leaf_code, code_number, leaf_title)
		values ('ZZ-DUP', %s, %s, '01', 1, 'dup')""",
		(company, group.name),
	)
	customers = frappe.get_all("Customer", pluck="name", limit=1)
	if customers:
		leaf.append("references", {"reference_doctype": "Customer", "reference_name": customers[0]})
		leaf.save(ignore_permissions=True)
		other = _leaf(company, group.name, "2", "two")
		assert "unique_tafsili_reference" in _db_rejects(
			"""insert into `tabTafsili Leaf Reference` (name, parent, parenttype, parentfield, tafsili_group, reference_doctype,
			reference_name) values ('ZZ-REF', %s, 'Tafsili Leaf', 'references', %s, 'Customer', %s)""",
			(other.name, group.name, customers[0]),
		)
	row = group.masters[0]
	assert "unique_tafsili_default_group" in _db_rejects(
		"""insert into `tabTafsili Group Master` (name, parent, parenttype, parentfield, master_doctype, default_for_company,
		default_key) values ('ZZ-GM', %s, 'Tafsili Group', 'masters', %s, 1, %s)""",
		(group.name, row.master_doctype, row.default_key),
	)
	indexes = {row[2] for row in frappe.db.sql("show index from `tabTafsili Leaf Reference`")}
	assert "tafsili_reference_master_index" in indexes


@_isolated
def run_reference_check():
	company = _company()
	group = _group(company, "9331", "refs", masters=[{"master_doctype": "Customer"}])
	leaf = _leaf(company, group.name, "1", "one")
	customers = frappe.get_all("Customer", pluck="name", limit=1)
	if not customers:
		return
	leaf.append("references", {"reference_doctype": "Customer", "reference_name": customers[0]})
	leaf.save(ignore_permissions=True)
	assert leaf.references[0].tafsili_group == group.name, "the reference carries its group"
	# A doctype the group is not set up for is refused with a way forward.
	leaf.append(
		"references",
		{
			"reference_doctype": "Supplier",
			"reference_name": frappe.get_all("Supplier", pluck="name", limit=1)[0],
		},
	)
	assert "Add Supplier to the group" in _expect_error(leaf.save)
	leaf.reload()
	# A cost center that is a group cannot be connected; a ledger one can.
	costs = _group(company, "9332", "costs", masters=[{"master_doctype": "Cost Center"}])
	cost_leaf = _leaf(company, costs.name, "1", "cc")
	parents = frappe.get_all(
		"Cost Center", filters={"company": company, "is_group": 1}, pluck="name", limit=1
	)
	if parents:
		cost_leaf.append("references", {"reference_doctype": "Cost Center", "reference_name": parents[0]})
		_expect_error(cost_leaf.save, "cannot be connected")
		cost_leaf.reload()
	children = frappe.get_all(
		"Cost Center", filters={"company": company, "is_group": 0}, pluck="name", limit=1
	)
	if children:
		cost_leaf.append("references", {"reference_doctype": "Cost Center", "reference_name": children[0]})
		cost_leaf.save(ignore_permissions=True)
	# A per-company master of another company is refused.
	other_company = frappe.db.get_value("Company", {"name": ["!=", company]}, "name")
	if other_company:
		foreign = frappe.get_all(
			"Cost Center", filters={"company": other_company, "is_group": 0}, pluck="name", limit=1
		)
		if foreign:
			cost_leaf.reload()
			cost_leaf.set("references", [])
			cost_leaf.append("references", {"reference_doctype": "Cost Center", "reference_name": foreign[0]})
			_expect_error(cost_leaf.save, "belongs to company")


@_isolated
def run_layer_setting_check():
	company = _company()
	group = _group(company, "9341", "settings")
	good, other, off = (
		_leaf(company, group.name, code, title)
		for code, title in (("1", "good"), ("2", "other"), ("3", "off"))
	)
	off.disabled = 1
	off.save(ignore_permissions=True)
	account = _plain_account(company, "Zz Tafsili Default")

	def with_default(leaf, scope=rules.ALL, listed=(), choice=None):
		doc = _set_layers(account, {1: (0, [(group.name, scope, list(listed))])})
		doc.tafsili_layers[0].default_leaf = leaf
		doc.tafsili_layers[0].if_master_has_no_leaf = choice
		doc.save(ignore_permissions=True)
		return doc

	with_default(good.name, choice="Use the default leaf")
	assert rules.leaf_in_use(good.name), "a default leaf counts as used"
	_expect_error(lambda: with_default(off.name), "default leaf is disabled")
	_expect_error(lambda: with_default(good.name, rules.ONLY, [other.name]), "not one the layer accepts")
	_expect_error(lambda: with_default(None, choice="Use the default leaf"), "choose a default leaf")
	_expect_error(lambda: with_default(good.name, choice="Surprise me"), "unknown setting")
	with_default(good.name)
	good.reload()
	good.disabled = 1
	_expect_error(lambda: good.save(ignore_permissions=True), "default leaf of a layer")
	good.reload()
	# A leaf of another company is refused.
	other_company = frappe.db.get_value("Company", {"name": ["!=", company]}, "name")
	if other_company:
		foreign_group = _group(other_company, "9342", "foreign")
		foreign = _leaf(other_company, foreign_group.name, "1", "foreign")
		_expect_error(lambda: with_default(foreign.name), "account's company")
	# A disabled group makes its leaves unusable for new postings and drops them from the search.
	with_default(None)
	_set_layers(account, {1: (0, [(group.name, rules.ALL, [])])})
	assert rules.check_values(company, account, {1: other.name}) is None
	assert any(row[0] == other.name for row in rules.search_leaves(account, 1, ""))
	group.reload()
	group.disabled = 1
	group.save(ignore_permissions=True)
	rules.clear_cache()
	assert "group" in rules.check_values(company, account, {1: other.name})
	assert not any(row[0] == other.name for row in rules.search_leaves(account, 1, ""))


@_isolated
def run_migration_check():
	assert not frappe.db.sql("select 1 from `tabTafsili Leaf` where code_number is null limit 1"), (
		"every leaf has its number"
	)
	assert not frappe.db.sql(
		"select 1 from `tabTafsili Leaf` where code_number != cast(leaf_code as unsigned) limit 1"
	), "the number is the code"
	assert not frappe.db.sql(
		"select 1 from `tabTafsili Group` where tafsili_type is null or tafsili_type = '' limit 1"
	)
	for doctype, column in (
		("Tafsili Leaf", "full_code"),
		("Tafsili Leaf", "group_code"),
		("Tafsili Group", "master_doctype"),
	):
		assert not frappe.db.has_column(doctype, column), (doctype, column)
	for doctype in ("Journal Entry Account", "Sales Invoice Item", "Sales Taxes and Charges"):
		field = frappe.get_meta(doctype).get_field("tafsili_auto")
		assert field and field.hidden and not field.no_copy, doctype
	assert not frappe.get_meta("GL Entry").has_field("tafsili_auto"), "GL Entry carries no marker column"
	assert frappe.get_meta("Sales Invoice").get_field("receivable_tafsili_auto").no_copy
	assert frappe.get_meta("Purchase Invoice").get_field("payable_tafsili_auto").no_copy
	assert frappe.get_meta("Journal Entry Memorandum Account").has_field("tafsili_auto")
	# The patch can run again without changing anything.
	from rahparvaz.patches.v1_0.check_tafsili_codes import find_problems
	from rahparvaz.patches.v1_0.upgrade_tafsili_schema import execute

	assert find_problems() == []
	before = frappe.db.sql(
		"select count(*), sum(code_number), count(distinct tafsili_type) from `tabTafsili Leaf` leaf join `tabTafsili Group` grp on grp.name = leaf.tafsili_group"
	)
	execute()
	execute()
	assert (
		frappe.db.sql(
			"select count(*), sum(code_number), count(distinct tafsili_type) from `tabTafsili Leaf` leaf join `tabTafsili Group` grp on grp.name = leaf.tafsili_group"
		)
		== before
	)
	assert settings.max_layers() >= 4
