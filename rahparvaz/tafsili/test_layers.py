"""Checks for the layered Tafsili model: schema, layer rules, account validation.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_layers.run_all``. Every check
runs inside a savepoint that is rolled back.
"""

import frappe

from rahparvaz.memorandum.test_memorandum import _account, _company, _expect_error, _isolated, _root_group
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili import settings


def run_all():
	results = {}
	for check in (
		run_schema_check,
		run_rule_check,
		run_search_check,
		run_account_validation_check,
		run_usage_check,
		run_merge_check,
		run_posting_check,
		run_master_check,
	):
		check()
		results[check.__name__] = "ok"
	return results


# --- Fixtures -------------------------------------------------------------------------------


def _group(company, code, title, **extra):
	return frappe.get_doc(
		{"doctype": "Tafsili Group", "company": company, "group_code": code, "group_title": title, **extra}
	).insert(ignore_permissions=True)


def _leaf(company, group, code, title):
	return frappe.get_doc(
		{
			"doctype": "Tafsili Leaf",
			"company": company,
			"tafsili_group": group,
			"leaf_code": code,
			"leaf_title": title,
		}
	).insert(ignore_permissions=True)


def _world(company):
	"""Groups x, y, z with leaves n, m (x), q (y), p, p2 (z): the model's own example."""
	x, y, z = (
		_group(company, code, title).name for code, title in (("9101", "x"), ("9102", "y"), ("9103", "z"))
	)
	leaves = {
		"n": _leaf(company, x, "1", "n").name,
		"m": _leaf(company, x, "2", "m").name,
		"q": _leaf(company, y, "1", "q").name,
		"p": _leaf(company, z, "1", "p").name,
		"p2": _leaf(company, z, "2", "p2").name,
	}
	return {"x": x, "y": y, "z": z}, leaves


def _set_layers(account, layers):
	"""layers: {number: (mandatory, [(group, scope, [leaves])])}."""
	doc = frappe.get_doc("Account", account)
	for table in ("tafsili_layers", "tafsili_targets", "tafsili_leaves"):
		doc.set(table, [])
	for number, (mandatory, targets) in layers.items():
		doc.append("tafsili_layers", {"layer_number": number, "mandatory": mandatory})
		for group, scope, listed in targets:
			doc.append(
				"tafsili_targets", {"layer_number": number, "tafsili_group": group, "leaf_scope": scope}
			)
			for leaf in listed:
				doc.append(
					"tafsili_leaves", {"layer_number": number, "tafsili_group": group, "tafsili_leaf": leaf}
				)
	doc.save(ignore_permissions=True)
	return doc


def _plain_account(company, name):
	return _account(company, _root_group(company), name).name


def link_validates(account, layer, leaf):
	"""What the Link control's validation (frappe.client.validate_link_and_fetch) concludes."""
	from frappe.desk.search import search_widget

	result = frappe.call(
		search_widget,
		doctype="Tafsili Leaf",
		query="rahparvaz.tafsili.api.search_allowed_leaves",
		filters={"account": account, "layer": layer},
		as_dict=False,
		page_length=10,
		txt=leaf,
		for_link_validation=True,
	)
	return any(row[0] == leaf for row in result or [])


# --- Checks ---------------------------------------------------------------------------------


def run_schema_check():
	for doctype in (
		"Account Tafsili Layer",
		"Account Tafsili Target",
		"Account Tafsili Leaf",
		"Tafsili Leaf Reference",
	):
		assert frappe.get_meta(doctype).istable, doctype
	assert frappe.get_meta("Tafsili Settings").issingle
	for fieldname in ("tafsili_layers", "tafsili_targets", "tafsili_leaves"):
		assert frappe.get_meta("Account").has_field(fieldname), fieldname
	assert settings.max_layers() == 4
	for doctype in (
		"GL Entry",
		"Journal Entry Account",
		"Journal Entry Memorandum Account",
		"Memorandum Ledger Entry",
	):
		meta = frappe.get_meta(doctype)
		for fieldname in settings.layer_fieldnames():
			field = meta.get_field(fieldname)
			assert field and field.options == "Tafsili Leaf", (doctype, fieldname)
		assert frappe.db.has_column(doctype, "tafsili_4"), doctype
	assert frappe.get_meta("Tafsili Group").has_field("masters")
	assert not frappe.get_meta("Tafsili Group").has_field("master_doctype")
	assert frappe.get_meta("Tafsili Leaf").has_field("references")
	assert not frappe.get_meta("Tafsili Leaf").has_field("full_code")


@_isolated
def run_rule_check():
	company = _company()
	groups, leaves = _world(company)
	x, y, z = groups["x"], groups["y"], groups["z"]
	n, m, q, p, p2 = (leaves[key] for key in ("n", "m", "q", "p", "p2"))
	a = _plain_account(company, "Zz Tafsili A")
	b = _plain_account(company, "Zz Tafsili B")
	c = _plain_account(company, "Zz Tafsili C")
	none = _plain_account(company, "Zz Tafsili None")
	_set_layers(a, {1: (1, [(x, rules.ALL, [])])})
	_set_layers(b, {1: (0, [(x, rules.ONLY, [n]), (y, rules.ALL, [])]), 2: (1, [(z, rules.EXCEPT, [p])])})
	_set_layers(c, {1: (0, [(x, rules.EXCEPT, [m])])})

	def check(account, **values):
		return rules.check_values(company, account, {int(key[1:]): value for key, value in values.items()})

	# A: layer 1 is mandatory and takes any leaf of x.
	assert check(a, L1=n) is None and check(a, L1=m) is None
	assert "mandatory" in check(a)
	assert "not allowed" in check(a, L1=q)
	assert "no Tafsili layer 2" in check(a, L1=n, L2=p)
	# B: layer 1 is optional, "n of x or anything of y"; layer 2 is mandatory, z except p.
	assert check(b, L2=p2) is None and check(b, L1=n, L2=p2) is None and check(b, L1=q, L2=p2) is None
	assert "not allowed" in check(b, L1=m, L2=p2), "m of x is not selected"
	assert "not allowed" in check(b, L2=p), "p is excluded"
	assert "mandatory" in check(b, L1=n)
	# C: x except m.
	assert check(c, L1=n) is None and check(c) is None and "not allowed" in check(c, L1=m)
	# An account without layers accepts no value.
	assert check(none) is None and "no Tafsili layer" in check(none, L1=n)
	# Company and state.
	other = frappe.get_all("Company", filters={"name": ["!=", company]}, pluck="name", limit=1)
	if other:
		assert "another company" in rules.check_values(other[0], a, {1: n})
	frappe.db.set_value("Tafsili Leaf", n, "disabled", 1)
	rules.clear_cache()
	assert "disabled" in check(a, L1=n)
	frappe.db.set_value("Tafsili Leaf", n, "disabled", 0)
	rules.clear_cache()
	assert "does not exist" in check(a, L1="no such leaf")

	# The pure rule.
	layer = rules.get_layers(b)[1]
	assert layer.allows(x, n) and not layer.allows(x, m) and layer.allows(y, q) and not layer.allows(z, p)


@_isolated
def run_search_check():
	company = _company()
	groups, leaves = _world(company)
	x, y, z = groups["x"], groups["y"], groups["z"]
	b = _plain_account(company, "Zz Tafsili Search")
	_set_layers(
		b,
		{
			1: (0, [(x, rules.ONLY, [leaves["n"]]), (y, rules.ALL, [])]),
			2: (1, [(z, rules.EXCEPT, [leaves["p"]])]),
		},
	)

	found = rules.search_leaves(b, 1)
	assert {row[0] for row in found} == {leaves["n"], leaves["q"]}, found
	assert {row[1] for row in found} == {"9101/1 - n", "9102/1 - q"}
	assert {row[0] for row in rules.search_leaves(b, 2)} == {leaves["p2"]}
	assert [row[0] for row in rules.search_leaves(b, 1, "9102/1")] == [leaves["q"]]
	assert [row[0] for row in rules.search_leaves(b, 1, "q")] == [leaves["q"]]
	assert rules.search_leaves(b, 3) == []

	# Frappe validates a chosen link by running the custom query with the document name as the
	# text and looking for that name in the first column. A pick that fails this is erased.
	assert link_validates(b, 1, leaves["n"]) and link_validates(b, 1, leaves["q"])
	assert not link_validates(b, 1, leaves["m"]), "m of x is not selected for the layer"
	assert not link_validates(b, 1, leaves["p2"]), "z belongs to layer 2"
	assert link_validates(b, 2, leaves["p2"]) and not link_validates(b, 2, leaves["p"])

	# What a person types in the cell stands for an account: the code (also in Persian digits,
	# also with the title), the name, or a text that matches exactly one accepted account.
	assert rules.resolve_leaf(b, 1, "9101/1") == leaves["n"]
	assert rules.resolve_leaf(b, 1, "۹۱۰۱/۱") == leaves["n"], "Persian digits"
	assert rules.resolve_leaf(b, 1, "9102/1 - q") == leaves["q"]
	assert rules.resolve_leaf(b, 1, leaves["q"]) == leaves["q"]
	assert rules.resolve_leaf(b, 1, "q") == leaves["q"], "one match"
	assert rules.resolve_leaf(b, 1, "9101/2") is None, "m is not selected"
	assert rules.resolve_leaf(b, 1, "91") is None, "ambiguous"
	assert rules.resolve_leaf(b, 2, "9103/2") == leaves["p2"] and rules.resolve_leaf(b, 2, "9103/1") is None

	description = rules.describe(b)
	by_layer = {row["layer"]: row for row in description["layers"]}
	assert by_layer[2]["mandatory"] == 1 and by_layer[2]["single_leaf"] == leaves["p2"], (
		"one allowed leaf fills itself"
	)
	assert by_layer[1]["single_leaf"] is None and {t["group"] for t in by_layer[1]["targets"]} == {x, y}


@_isolated
def run_account_validation_check():
	company = _company()
	groups, leaves = _world(company)
	x, y = groups["x"], groups["y"]
	account = _plain_account(company, "Zz Tafsili Valid")

	def rejected(layers, fragment):
		_expect_error(lambda: _set_layers(account, layers), fragment)

	rejected({1: (0, [(x, rules.ALL, []), (x, rules.ONLY, [leaves["n"]])])}, "only once per account")
	rejected({1: (0, [(x, rules.ALL, [])]), 2: (0, [(x, rules.ALL, [])])}, "only once per account")
	rejected({1: (0, [(x, rules.ONLY, [])])}, "at least one Tafsili account")
	rejected({1: (0, [(x, rules.ALL, [leaves["n"]])])}, "lists none")
	rejected({1: (0, [(x, rules.EXCEPT, [leaves["q"]])])}, "not a leaf of")
	rejected({5: (0, [(x, rules.ALL, [])])}, "numbered 1 to")
	rejected({1: (0, [])}, "needs at least one Tafsili group")
	frappe.db.set_value("Tafsili Group", y, "disabled", 1)
	rejected({1: (0, [(y, rules.ALL, [])])}, "disabled")
	frappe.db.set_value("Tafsili Group", y, "disabled", 0)
	other = frappe.get_all("Company", filters={"name": ["!=", company]}, pluck="name", limit=1)
	if other:
		foreign = _group(other[0], "9199", "foreign").name
		rejected({1: (0, [(foreign, rules.ALL, [])])}, "account's company")

	# Layers in any order and with gaps are fine; they are stored as numbered.
	saved = _set_layers(account, {3: (1, [(x, rules.ALL, [])]), 1: (0, [(y, rules.ONLY, [leaves["q"]])])})
	assert sorted(row.layer_number for row in saved.tafsili_layers) == [1, 3]
	assert set(rules.get_layers(account)) == {1, 3}

	# Not on a group account.
	group_account = _account(company, _root_group(company), "Zz Tafsili Group Account", is_group=1)
	group_account.append("tafsili_layers", {"layer_number": 1})
	_expect_error(lambda: group_account.save(), "ledger accounts")

	# The limit of the settings.
	_expect_error(
		lambda: frappe.get_doc("Tafsili Settings").update({"max_layers": 99}).save(), "between 1 and"
	)


@_isolated
def run_usage_check():
	"""A layer or group that postings use cannot be taken away; unused ones can."""
	company = _company()
	groups, leaves = _world(company)
	x, y = groups["x"], groups["y"]
	account = _plain_account(company, "Zz Tafsili Usage")
	_set_layers(account, {1: (0, [(x, rules.ALL, [])]), 2: (0, [(y, rules.ALL, [])])})

	# Simulate a posted GL row that carries layer 1 (x) of this account.
	frappe.db.sql(
		"""insert into `tabGL Entry` (name, creation, modified, owner, modified_by, docstatus, company, account,
		debit, credit, posting_date, voucher_type, voucher_no, is_cancelled, tafsili_1)
		values ('ZZ-TAF-USE', now(), now(), 'Administrator', 'Administrator', 1, %s, %s, 1, 0, curdate(),
		'Journal Entry', 'ZZ-NONE', 0, %s)""",
		(company, account, leaves["n"]),
	)
	rules.clear_cache()
	assert rules.layer_in_use(account, 1) and rules.layer_in_use(account, 1, x)
	assert not rules.layer_in_use(account, 2) and not rules.layer_in_use(account, 1, y)

	_expect_error(lambda: _set_layers(account, {2: (0, [(y, rules.ALL, [])])}), "cannot be removed")
	_expect_error(
		lambda: _set_layers(account, {1: (0, [(y, rules.ALL, [])]), 2: (0, [(groups["z"], rules.ALL, [])])}),
		"cannot be removed",
	)
	# Layer 2 is unused: it may go, and layer 1 may be tightened.
	_set_layers(account, {1: (1, [(x, rules.ONLY, [leaves["m"]])])})
	assert set(rules.get_layers(account)) == {1}


@_isolated
def run_merge_check():
	"""Merging accounts: a Tafsili account the old account's postings carry must be accepted by the survivor."""
	from erpnext.accounts.doctype.account.account import merge_account

	company = _company()
	groups, leaves = _world(company)
	x, y = groups["x"], groups["y"]
	old = _plain_account(company, "Zz Merge Old")
	same = _plain_account(company, "Zz Merge Same")
	other = _plain_account(company, "Zz Merge Other")
	bare = _plain_account(company, "Zz Merge Bare")
	_set_layers(old, {1: (0, [(x, rules.ALL, [])])})
	_set_layers(same, {1: (0, [(x, rules.ONLY, [leaves["n"]])])})
	_set_layers(other, {1: (0, [(y, rules.ALL, [])])})
	frappe.db.sql(
		"""insert into `tabGL Entry` (name, creation, modified, owner, modified_by, docstatus, company, account,
		debit, credit, posting_date, voucher_type, voucher_no, is_cancelled, tafsili_1)
		values ('ZZ-TAF-MERGE', now(), now(), 'Administrator', 'Administrator', 1, %s, %s, 1, 0, curdate(),
		'Journal Entry', 'ZZ-NONE', 0, %s)""",
		(company, old, leaves["n"]),
	)
	rules.clear_cache()
	assert rules.used_leaves(old) == {1: {leaves["n"]}}
	in_test = frappe.in_test
	frappe.in_test = True  # ERPNext's "the system is in use" guard is skipped in tests
	try:
		# No layer at all, or a layer of other groups: refused, naming the layer; nothing moved.
		_expect_error(lambda: merge_account(old, bare), "does not accept")
		_expect_error(lambda: merge_account(old, other), "does not accept")
		assert frappe.db.get_value("GL Entry", "ZZ-TAF-MERGE", "account") == old
		# A survivor that accepts the leaf (here by listing it): the merge goes through.
		merge_account(old, same)
	finally:
		frappe.in_test = in_test
	assert frappe.db.get_value("GL Entry", "ZZ-TAF-MERGE", "account") == same


@_isolated
def run_posting_check():
	"""A row's Tafsili reaches its GL row (and its reversal); the GL-level rule is authoritative."""
	from frappe.utils import nowdate

	from rahparvaz.memorandum.test_posting import _financial_accounts, _journal

	company = _company()
	groups, leaves = _world(company)
	layered = _plain_account(company, "Zz Tafsili Posting")
	_set_layers(layered, {1: (1, [(groups["x"], rules.ALL, [])])})
	plain = _financial_accounts(company, 1)[0]

	def journal(**row):
		doc = _journal(company, financial=[(layered, 10, 0), (plain, 0, 10)])
		doc.accounts[0].update(row)
		return doc

	# The friendly row-level message comes first.
	_expect_error(lambda: journal().run_method("validate"), "mandatory")
	_expect_error(lambda: journal(tafsili_1=leaves["q"]).run_method("validate"), "not allowed")

	doc = journal(tafsili_1=leaves["n"])
	doc.insert(ignore_permissions=True)
	doc.submit()
	rows = frappe.get_all(
		"GL Entry",
		filters={"voucher_no": doc.name, "is_cancelled": 0},
		fields=["account", "tafsili_1", "tafsili_2"],
	)
	by_account = {row.account: row for row in rows}
	assert by_account[layered].tafsili_1 == leaves["n"] and not by_account[plain].tafsili_1
	doc.cancel()
	reversed_rows = frappe.get_all(
		"GL Entry",
		filters={"voucher_no": doc.name, "account": layered},
		fields=["tafsili_1", "is_cancelled"],
	)
	assert reversed_rows and all(
		row.tafsili_1 == leaves["n"] and row.is_cancelled for row in reversed_rows
	), "history keeps its Tafsili"

	# GL level: any voucher type. A posting without the mandatory layer is refused ...
	def gl_entry(**extra):
		return frappe.get_doc(
			{
				"doctype": "GL Entry",
				"company": company,
				"account": layered,
				"debit": 1,
				"credit": 0,
				"posting_date": nowdate(),
				"voucher_type": "Journal Entry",
				"voucher_no": doc.name,
				**extra,
			}
		)

	_expect_error(lambda: gl_entry().insert(ignore_permissions=True), "mandatory")
	# ... a reversal and a repost are not re-checked (tightening a rule never invalidates history) ...
	gl_entry(is_cancelled=1).insert(ignore_permissions=True)
	reposted = gl_entry()
	reposted.flags.from_repost = True
	reposted.insert(ignore_permissions=True)
	# ... but ERPNext's request-wide repost flag, which it never clears, does not silence a voucher no repost is on.
	frappe.flags.through_repost_accounting_ledger = True
	try:
		_expect_error(lambda: gl_entry().insert(ignore_permissions=True), "mandatory")
	finally:
		frappe.flags.through_repost_accounting_ledger = False
	# ... and a valid one goes in.
	gl_entry(tafsili_1=leaves["m"]).insert(ignore_permissions=True)

	# A row that carries a layer is never merged with others by ERPNext.
	source = _journal(company, financial=[(layered, 1, 0), (plain, 0, 1)])
	source.accounts[0].tafsili_1 = leaves["n"]
	carried = source.get_gl_dict({"account": layered, "debit": 1}, item=source.accounts[0])
	assert carried.tafsili_1 == leaves["n"] and carried.get("_skip_merge")
	uncarried = source.get_gl_dict({"account": plain, "credit": 1}, item=source.accounts[1])
	assert not uncarried.tafsili_1 and not uncarried.get("_skip_merge")
	# A row's layers go only to the GL row that posts to one of the row's own accounts: ERPNext builds
	# inventory and cost-of-sales rows from an invoice item too, and those must not inherit its Tafsili.
	foreign = source.get_gl_dict({"account": plain, "debit": 1}, item=source.accounts[0])
	assert not foreign.tafsili_1 and not foreign.get("_skip_merge")


@_isolated
def run_master_check():
	company = _company()
	assert frappe.db.get_value("Tafsili Group", _group(company, "9201", "g").name, "name").startswith("TFG-")
	typed = _group(company, "9202", "customers", masters=[{"master_doctype": "Customer"}])
	plain = _group(company, "9203", "plain")
	leaf = _leaf(company, typed.name, "1", "one")
	assert not leaf.name.startswith("TFL-"), "new leaves are named at random"
	_expect_error(lambda: _group(company, "9201", "dup"), "unique")
	_expect_error(lambda: _group(company, "12a", "letters"), "digits")
	_expect_error(lambda: _leaf(company, typed.name, "1", "dup"), "unique within its Tafsili Group")
	assert _leaf(company, plain.name, "1", "same code in another group")

	# A group never changes company: its leaves, and the account layers that list it, belong to one company.
	other_company = frappe.db.get_value("Company", {"name": ["!=", company]}, "name")
	if other_company:
		plain.reload()
		plain.company = other_company
		plain.group_code = "9988"
		_expect_error(lambda: plain.save(ignore_permissions=True), "cannot change")
		plain.reload()

	# A Tafsili account that an account setup (or a posting) uses cannot move to another group; an unused one can.
	moving = _leaf(company, plain.name, "5", "moves")
	free = _leaf(company, typed.name, "7", "stays")
	assert not rules.leaf_in_use(moving.name)
	moving.tafsili_group = typed.name
	moving.leaf_code = "6"
	moving.save(ignore_permissions=True)
	account = _plain_account(company, "Zz Tafsili Move")
	_set_layers(account, {1: (0, [(typed.name, rules.ONLY, [moving.name])])})
	assert rules.leaf_in_use(moving.name) and not rules.leaf_in_use(free.name)
	moving.reload()
	moving.tafsili_group = plain.name
	moving.leaf_code = "6"
	_expect_error(lambda: moving.save(ignore_permissions=True), "cannot move")
	moving.reload()
	moving.leaf_title = "renamed"  # a title or code change is fine: reports read them live
	moving.save(ignore_permissions=True)

	customers = frappe.get_all("Customer", pluck="name", limit=2)
	suppliers = frappe.get_all("Supplier", pluck="name", limit=1)
	if len(customers) == 2 and suppliers:
		leaf = frappe.get_doc("Tafsili Leaf", leaf.name)
		leaf.append("references", {"reference_doctype": "Customer", "reference_name": customers[0]})
		leaf.save(ignore_permissions=True)
		# One entity can be several masters, but only masters the group is set up for.
		leaf.append("references", {"reference_doctype": "Supplier", "reference_name": suppliers[0]})
		_expect_error(leaf.save, "not set up for Supplier")
		leaf.reload()
		typed.reload()
		typed.set("masters", [])
		_expect_error(typed.save, "cannot be taken out")
		other = _leaf(company, typed.name, "2", "two")
		other.append("references", {"reference_doctype": "Customer", "reference_name": customers[0]})
		_expect_error(lambda: other.save(ignore_permissions=True), "already belongs")
		other = frappe.get_doc("Tafsili Leaf", other.name)
		other.append("references", {"reference_doctype": "Customer", "reference_name": customers[1]})
		other.save(ignore_permissions=True)
