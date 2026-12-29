"""Checks for the connection engine (slice B1): masters and Tafsili accounts, both directions, and their lifecycle.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_connection.run_all``. Every check runs in a savepoint
in the test company, with masters made for the purpose.
"""

import frappe

from rahparvaz.memorandum.test_memorandum import _expect_error, _isolated
from rahparvaz.tafsili import connection
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _group, _leaf

OTHER = "شرکت آزمایشی بین‌شرکتی صندوق"


def run_all():
	results = {}
	for check in (
		run_targets_check,
		run_apply_check,
		run_similar_check,
		run_leaf_side_check,
		run_title_check,
		run_merge_and_delete_check,
		run_permission_check,
	):
		results[check.__name__] = check()
	return results


def _customer(name, **extra):
	return frappe.get_doc(
		{"doctype": "Customer", "customer_name": name, "customer_type": "Company", **extra}
	).insert(ignore_permissions=True)


def _clear_defaults():
	frappe.db.sql(
		"""update `tabTafsili Group Master` master join `tabTafsili Group` grp on grp.name = master.parent
		set master.default_for_company = 0, master.default_key = null where grp.company in (%s, %s)""",
		(COMPANY, OTHER),
	)


def _persons(
	code="9701", title="conn persons", default=True, company=COMPANY, doctypes=("Customer", "Supplier")
):
	group = _group(company, code, title, masters=[{"master_doctype": doctype} for doctype in doctypes])
	if default:
		from rahparvaz.rah_parvaz.doctype.tafsili_group.tafsili_group import default_key

		frappe.db.set_value(
			"Tafsili Group Master",
			{"parent": group.name, "master_doctype": "Customer"},
			{
				"default_for_company": 1,
				"default_key": default_key(company, "Customer"),
			},
		)
	return group


def _block(doctype, name):
	"""The dialog's block for the test company; a customer is global, so other companies have theirs."""
	return next(block for block in connection.targets(doctype, name) if block["company"] == COMPANY)


@_isolated
def run_targets_check():
	_clear_defaults()
	persons = _persons()
	legal = _persons("9702", "conn legal", default=False)
	foreign = _persons("9703", "conn foreign", company=OTHER)
	disabled = _persons("9704", "conn disabled", default=False)
	disabled.reload()
	disabled.disabled = 1
	disabled.save(ignore_permissions=True)
	ali = _customer("Zz Conn Ali")

	blocks = {block["company"]: block for block in connection.targets("Customer", ali.name)}
	assert {COMPANY, OTHER} <= set(blocks), (
		"a customer is global: one block per company that has a group for it"
	)
	mine = blocks[COMPANY]
	listed = [group.name for group in mine["groups"]]
	assert listed[0] == persons.name and legal.name in listed, "the default first"
	assert disabled.name not in listed, "a disabled group is never offered"
	assert mine["default_group"] == persons.name and mine["groups"][0]["default"]
	assert blocks[OTHER]["default_group"] is None or blocks[OTHER]["groups"][0].name == foreign.name
	assert not mine["connected"] and not mine["skipped"] and mine["can_create"]
	# A per-company master is connectable only in its own company.
	costs = _group(COMPANY, "9705", "conn costs", masters=[{"master_doctype": "Cost Center"}])
	_group(OTHER, "9706", "conn costs other", masters=[{"master_doctype": "Cost Center"}])
	center = frappe.db.get_value("Cost Center", {"company": COMPANY, "is_group": 0}, "name")
	assert [block["company"] for block in connection.targets("Cost Center", center)] == [COMPANY]
	group_center = frappe.db.get_value("Cost Center", {"company": COMPANY, "is_group": 1}, "name")
	assert connection.targets("Cost Center", group_center) == [], "a group cost center cannot be posted to"
	assert costs
	return "ok"


@_isolated
def run_apply_check():
	_clear_defaults()
	persons = _persons()
	legal = _persons("9702", "conn legal", default=False)
	ali, sara, omid = _customer("Zz Conn Ali 2"), _customer("Zz Conn Sara"), _customer("Zz Conn Omid")

	# None: nothing created, the choice is recorded (so the master is not offered again).
	result = connection.apply_connection("Customer", ali.name, [{"company": COMPANY, "action": "none"}])
	assert result[COMPANY]["status"] == "none" and not connection.connections("Customer", ali.name)
	assert _block("Customer", ali.name)["skipped"]
	# New in the default group: the title comes from the master, the code from the group's numbering.
	made = connection.apply_connection(
		"Customer", sara.name, [{"company": COMPANY, "action": "new", "group": persons.name}]
	)
	leaf = frappe.get_doc("Tafsili Leaf", made[COMPANY]["leaf"])
	assert leaf.leaf_title == "Zz Conn Sara" and leaf.leaf_code and leaf.tafsili_group == persons.name
	assert [(row.reference_doctype, row.reference_name) for row in leaf.references] == [
		("Customer", sara.name)
	]
	assert _block("Customer", sara.name)["connected"][0]["leaf"] == leaf.name
	# The same master twice in one group is refused; in another group it is allowed (individuals and legal entities).
	_expect_error(
		lambda: connection.apply_connection(
			"Customer", sara.name, [{"company": COMPANY, "action": "new", "group": persons.name}]
		),
		"already connected",
	)
	both = connection.apply_connection(
		"Customer", sara.name, [{"company": COMPANY, "action": "new", "group": legal.name}]
	)
	assert both[COMPANY]["leaf"] != leaf.name and len(connection.connections("Customer", sara.name)) == 2
	# Existing: connect to a leaf; a leaf that is another customer's asks "the same person?" first.
	linked = connection.apply_connection(
		"Customer", omid.name, [{"company": COMPANY, "action": "existing", "leaf": leaf.name}]
	)
	assert linked[COMPANY]["status"] == "confirm" and "the same person" in linked[COMPANY]["message"]
	assert len(frappe.get_doc("Tafsili Leaf", leaf.name).references) == 1, (
		"nothing was changed before the confirmation"
	)
	linked = connection.apply_connection(
		"Customer", omid.name, [{"company": COMPANY, "action": "existing", "leaf": leaf.name, "confirmed": 1}]
	)
	assert (
		linked[COMPANY]["status"] == "linked"
		and len(frappe.get_doc("Tafsili Leaf", leaf.name).references) == 2
	)
	# A free leaf of the group links without a question.
	free = _leaf(COMPANY, legal.name, "50", "free")
	assert (
		connection.apply_connection(
			"Customer", ali.name, [{"company": COMPANY, "action": "existing", "leaf": free.name}]
		)[COMPANY]["status"]
		== "linked"
	)
	# Refusals: another company, a group that is not set up for the doctype, a disabled group.
	_expect_error(
		lambda: connection.apply_connection(
			"Customer", ali.name, [{"company": "no such company", "action": "none"}]
		),
		"cannot be connected",
	)
	manual = _group(COMPANY, "9707", "conn manual")
	_expect_error(
		lambda: connection.apply_connection(
			"Customer", omid.name, [{"company": COMPANY, "action": "new", "group": manual.name}]
		),
		"not set up",
	)
	legal.reload()
	legal.disabled = 1
	legal.save(ignore_permissions=True)
	_expect_error(
		lambda: connection.apply_connection(
			"Customer", omid.name, [{"company": COMPANY, "action": "new", "group": legal.name}]
		),
		"enabled Tafsili group",
	)
	# Disconnect removes the connection and leaves the leaf.
	assert connection.disconnect("Customer", ali.name, free.tafsili_group) == free.name
	assert frappe.db.exists("Tafsili Leaf", free.name) and not connection.connections("Customer", ali.name)
	return "ok"


@_isolated
def run_similar_check():
	_clear_defaults()
	persons = _persons()
	exact = _leaf(COMPANY, persons.name, "1", "علی رضایی")
	near = _leaf(COMPANY, persons.name, "2", "علی رضایی‌زاده")
	other = _leaf(COMPANY, persons.name, "3", "محمد کریمی")
	taken = _leaf(COMPANY, persons.name, "4", "علی رضائی")
	holder = frappe.get_doc("Tafsili Leaf", taken.name)
	holder.append(
		"references", {"reference_doctype": "Customer", "reference_name": _customer("Zz Conn Holder 2").name}
	)
	holder.save(ignore_permissions=True)
	ali = _customer("علي رضایی")  # Arabic yeh: the same name
	found = connection.similar_leaves(COMPANY, "Customer", ali.name)
	names = [row["leaf"] for row in found]
	identical = [row["leaf"] for row in found if row["score"] == 2.0]
	assert exact.name in identical and taken.name in identical, (
		"same name after normalisation (yeh, hamza-yeh) ranks first"
	)
	assert names.index(exact.name) < names.index(near.name) and other.name not in names
	connected = [row for row in found if row["leaf"] == taken.name]
	assert connected and connected[0]["connected_to"], "it says which master the leaf belongs to"
	# A leaf already connected to this very master is not offered again.
	holder_two = connection.apply_connection(
		"Customer", ali.name, [{"company": COMPANY, "action": "existing", "leaf": exact.name}]
	)
	assert holder_two[COMPANY]["status"] == "linked"
	assert exact.name not in [row["leaf"] for row in connection.similar_leaves(COMPANY, "Customer", ali.name)]
	return "ok"


@_isolated
def run_leaf_side_check():
	_clear_defaults()
	group = _group(
		COMPANY,
		"9708",
		"conn leaf side",
		masters=[
			{"master_doctype": "Customer"},
			{"master_doctype": "Supplier"},
			{"master_doctype": "Employee"},
			{"master_doctype": "Cost Center"},
			{"master_doctype": "Bank Account"},
			{"master_doctype": "Asset"},
			{"master_doctype": "Project", "voucher_behavior": "Off"},
		],
	)
	leaf = _leaf(COMPANY, group.name, "1", "Zz Conn Leaf Customer")
	assert connection.master_options(leaf.name) == [
		"Customer",
		"Supplier",
		"Employee",
		"Cost Center",
		"Bank Account",
		"Asset",
	], "an Off row is not offered"
	# A customer needs only a name and a type: created at once, connected, the title is the leaf's.
	made = connection.create_master(leaf.name, "Customer", customer_type="Individual")
	assert made["status"] == "created"
	customer = frappe.get_doc("Customer", made["name"])
	assert customer.customer_name == "Zz Conn Leaf Customer" and customer.customer_type == "Individual"
	assert connection.connections("Customer", customer.name)[0]["leaf"] == leaf.name
	supplier = connection.create_master(leaf.name, "Supplier")
	assert supplier["status"] == "created", supplier
	assert len(frappe.get_doc("Tafsili Leaf", leaf.name).references) == 2, "one leaf, two masters"
	# An employee needs more than a name: the form opens prefilled, nothing is created.
	before = frappe.db.count("Employee")
	form = connection.create_master(leaf.name, "Employee")
	assert form["status"] == "needs_form" and form["values"]["first_name"] == "Zz Conn Leaf Customer"
	assert form["missing"], form
	assert frappe.db.count("Employee") == before
	# A cost center goes under the company's root until somebody moves it.
	center = connection.create_master(leaf.name, "Cost Center")
	assert center["status"] == "created", center
	parent, is_group = frappe.db.get_value("Cost Center", center["name"], ["parent_cost_center", "is_group"])
	assert not is_group and not frappe.db.get_value("Cost Center", parent, "parent_cost_center")
	# A bank account builds its name on its bank: the form opens, as an account of the company.
	bank = connection.create_master(leaf.name, "Bank Account")
	assert bank["status"] == "needs_form" and bank["missing"] == ["bank"], bank
	assert bank["values"]["is_company_account"] == 1 and "TypeError" not in bank["message"], bank
	# An asset says in a sentence what is empty: the sentence is the reason, not a list of fields.
	asset = connection.create_master(leaf.name, "Asset")
	assert asset["status"] == "needs_form" and asset["message"].strip(": "), asset
	assert all(frappe.get_meta("Asset").has_field(field) for field in asset["missing"]), asset
	assert asset["missing"] or not asset["message"].endswith(":"), asset
	_expect_error(lambda: connection.create_master(leaf.name, "Warehouse"), "not set up")
	# Linking an existing master: refused when it is connected to another leaf of the group, idempotent for this one.
	other_leaf = _leaf(COMPANY, group.name, "2", "other")
	_expect_error(
		lambda: connection.link_master(other_leaf.name, "Customer", customer.name),
		"already connected to Tafsili account 9708/1 - Zz Conn Leaf Customer",
	)
	assert connection.link_master(leaf.name, "Customer", customer.name) is None
	extra = _customer("Zz Conn Extra")
	assert connection.link_master(other_leaf.name, "Customer", extra.name) is None
	assert connection.connections("Customer", extra.name)[0]["leaf"] == other_leaf.name
	return "ok"


@_isolated
def run_title_check():
	_clear_defaults()
	group = _persons()
	follows = _leaf(COMPANY, group.name, "1", "old title")
	alone = _customer("Zz Conn Alone")
	connection.apply_connection(
		"Customer", alone.name, [{"company": COMPANY, "action": "existing", "leaf": follows.name}]
	)
	alone.reload()
	alone.customer_name = "Zz Conn Alone Renamed"
	alone.save(ignore_permissions=True)
	assert frappe.db.get_value("Tafsili Leaf", follows.name, "leaf_title") == "Zz Conn Alone Renamed", (
		"the title follows"
	)
	assert frappe.db.get_value("Tafsili Leaf", follows.name, "title_key") == "zz conn alone renamed"
	# A leaf of two masters keeps its title: it is no longer one person's.
	shared = _leaf(COMPANY, group.name, "2", "shared title")
	first, second = _customer("Zz Conn First"), _customer("Zz Conn Second")
	for master in (first, second):
		connection.apply_connection(
			"Customer",
			master.name,
			[{"company": COMPANY, "action": "existing", "leaf": shared.name, "confirmed": 1}],
		)
	first.reload()
	first.customer_name = "Zz Conn First Renamed"
	first.save(ignore_permissions=True)
	assert frappe.db.get_value("Tafsili Leaf", shared.name, "leaf_title") == "shared title"
	# A group that turned "title follows" off keeps the leaf's own title.
	frappe.db.set_value(
		"Tafsili Group Master", {"parent": group.name, "master_doctype": "Customer"}, "title_follows", 0
	)
	alone.reload()
	alone.customer_name = "Zz Conn Alone Again"
	alone.save(ignore_permissions=True)
	assert frappe.db.get_value("Tafsili Leaf", follows.name, "leaf_title") == "Zz Conn Alone Renamed"
	# A master saved without a title change touches nothing; a refused retitle never stops the master's own save.
	alone.reload()
	alone.save(ignore_permissions=True)
	frappe.db.set_value(
		"Tafsili Group Master", {"parent": group.name, "master_doctype": "Customer"}, "title_follows", 1
	)
	frappe.db.set_value("Tafsili Leaf", follows.name, "disabled", 1)
	frappe.db.set_value("Tafsili Group", group.name, "disabled", 1)
	alone.reload()
	alone.customer_name = "Zz Conn Alone Last"
	alone.save(ignore_permissions=True)  # must not raise
	return "ok"


@_isolated
def run_merge_and_delete_check():
	_clear_defaults()
	group = _persons()
	other_group = _persons("9709", "conn second", default=False)
	a, b = _customer("Zz Conn Merge A"), _customer("Zz Conn Merge B")
	for master in (a, b):
		connection.apply_connection(
			"Customer", master.name, [{"company": COMPANY, "action": "new", "group": group.name}]
		)
	# Two masters with different leaves in one group cannot be merged.
	_expect_error(
		lambda: frappe.rename_doc("Customer", a.name, b.name, merge=True), "different Tafsili accounts"
	)
	assert frappe.db.exists("Customer", a.name)
	# Merge after both share the leaf: the duplicate connection is dropped and the merge goes through.
	leaf_b = connection.connections("Customer", b.name)[0]["leaf"]
	frappe.db.sql(
		"delete from `tabTafsili Leaf Reference` where reference_doctype = 'Customer' and reference_name = %s",
		a.name,
	)
	leaf_doc = frappe.get_doc("Tafsili Leaf", leaf_b)
	leaf_doc.append("references", {"reference_doctype": "Customer", "reference_name": a.name})
	leaf_doc.save(ignore_permissions=True)
	frappe.rename_doc("Customer", a.name, b.name, merge=True)
	assert not frappe.db.exists("Customer", a.name)
	assert [row["leaf"] for row in connection.connections("Customer", b.name)] == [leaf_b]
	assert len(frappe.get_doc("Tafsili Leaf", leaf_b).references) == 1
	# Only one of the two has a leaf (in another group): the connection moves to the survivor.
	c, d = _customer("Zz Conn Merge C"), _customer("Zz Conn Merge D")
	connection.apply_connection(
		"Customer", c.name, [{"company": COMPANY, "action": "new", "group": other_group.name}]
	)
	frappe.rename_doc("Customer", c.name, d.name, merge=True)
	assert [row["group"] for row in connection.connections("Customer", d.name)] == [other_group.name]
	# Deleting a master drops its connections and its recorded "None"; the leaf stays.
	e = _customer("Zz Conn Delete")
	made = connection.apply_connection(
		"Customer", e.name, [{"company": COMPANY, "action": "new", "group": group.name}]
	)
	connection.apply_connection("Customer", e.name, [{"company": COMPANY, "action": "none"}])
	frappe.delete_doc("Customer", e.name, ignore_permissions=True)
	assert not frappe.db.exists("Customer", e.name)
	assert frappe.db.exists("Tafsili Leaf", made[COMPANY]["leaf"]), "the leaf stays"
	assert not frappe.db.exists(
		"Tafsili Leaf Reference", {"reference_doctype": "Customer", "reference_name": e.name}
	)
	# Every doctype has the lifecycle hooks, and they act for every master of the registry.
	hooks = frappe.get_hooks("doc_events").get("*", {})
	for event, handler in (
		("on_update", "on_any_update"),
		("before_rename", "on_any_before_rename"),
		("after_rename", "on_any_after_rename"),
		("on_trash", "on_any_trash"),
	):
		assert f"rahparvaz.tafsili.connection.{handler}" in str(hooks.get(event)), event
	from rahparvaz.tafsili.registry import MASTERS

	assert set(MASTERS) <= set(connection.master_doctypes())
	return "ok"


@_isolated
def run_permission_check():
	_clear_defaults()
	group = _persons(doctypes=("Customer", "Supplier", "Employee"))
	leaf = _leaf(COMPANY, group.name, "1", "Zz Conn Perm Leaf")
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": "zz.conn.reader@example.com",
			"first_name": "Reader",
			"send_welcome_email": 0,
			"roles": [{"role": "Sales User"}],
		}
	).insert(ignore_permissions=True)
	ali = _customer("Zz Conn Perm")
	frappe.set_user(user.name)
	try:
		blocks = connection.targets("Customer", ali.name)
		assert all(not block["can_create"] for block in blocks), (
			"no right to create Tafsili accounts: the dialog offers None and Existing"
		)
		_expect_error(
			lambda: connection.apply_connection(
				"Customer", ali.name, [{"company": COMPANY, "action": "new", "group": group.name}]
			),
			"",
		)
		# A master this person may not create: refused with the reason, its own form would not open either.
		assert not frappe.has_permission("Employee", "create")
		_expect_error(
			lambda: connection.create_master(leaf.name, "Employee"), "permission to create Employee"
		)
	finally:
		frappe.set_user("Administrator")
	return "ok"
