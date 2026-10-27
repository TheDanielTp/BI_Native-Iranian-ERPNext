"""Checks for the completion engine (slice A2).

``run_model_cases`` runs the 68 cases of ``docs/tafsili_completion_model.py`` (the executable specification of
design 4.2) through the real engine, using the model's in-memory world; ``run_database_cases`` runs the same
questions against real groups, leaves and connections of the test company, rolled back afterwards.

Run with ``bench --site <site> execute rahparvaz.tafsili.test_completion.run_all``.
"""

import importlib.util
import os

import frappe

from rahparvaz.memorandum.test_memorandum import _company, _expect_error, _isolated
from rahparvaz.tafsili import completion as engine
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account, _set_layers

MODEL_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "tafsili_completion_model.py")
BEHAVIOUR = {"check": engine.CHECK, "fill": engine.FILL, "off": engine.OFF}
SCOPE = {"all": rules.ALL, "only": rules.ONLY, "except": rules.EXCEPT}
POLICY = {None: None, "refuse": rules.REFUSE, "default": rules.USE_DEFAULT, "empty": rules.LEAVE_EMPTY}
# The model's wording of an expected refusal -> the engine's code.
EXPECTED = {
	"no usable Tafsili account": [engine.NO_USABLE_LEAF],
	"contradiction (a)": [engine.CONTRADICTION_A],
	"contradiction (b)": [engine.CONTRADICTION_B],
	"contradiction": [engine.CONTRADICTION_A, engine.CONTRADICTION_B],
	"mandatory and no source": [engine.MANDATORY],
	"no layer": [engine.NO_LAYER],
	"leaf disabled": [engine.DISABLED],
	"group disabled": [engine.GROUP_DISABLED],
	"another company": [engine.OTHER_COMPANY],
	"not allowed": [engine.NOT_ALLOWED],
}


def _expected(wording):
	for fragment, codes in EXPECTED.items():
		if wording.startswith(fragment):
			return codes
	raise KeyError(wording)


def run_all():
	results = {}
	for check in (run_model_cases, run_database_cases, run_bank_and_allocation_cases, run_editor_cases):
		results[check.__name__] = check()
	return results


# --- The model's world as a Directory ---------------------------------------------------------------


class ModelDirectory(engine.Directory):
	def __init__(self, world):
		self.world = world

	def masters(self, group):
		return {doctype: BEHAVIOUR[b] for doctype, b in self.world.groups[group].masters.items()}

	def leaf(self, name):
		leaf = self.world.leaves.get(name)
		if leaf is None:
			return None
		return engine.LeafInfo(
			name, leaf.company, leaf.group, leaf.disabled, self.world.groups[leaf.group].disabled
		)

	def references(self, leaf):
		return self.world.leaves[leaf].refs

	def leaf_of(self, group, doctype, master):
		return self.world.leaf_of(group, doctype, master)

	def single_possible_leaf(self, layer, company):
		found = [
			name
			for name, leaf in self.world.leaves.items()
			if leaf.company == company
			and not leaf.disabled
			and not self.world.groups[leaf.group].disabled
			and layer.allows(leaf.group, name)
		]
		return found[0] if len(found) == 1 else None

	def bank_account_of(self, account):
		return self.world.bank_by_account.get(account)


def _engine_layers(model_layers):
	return {
		layer.number: rules.Layer(
			layer.number,
			layer.mandatory,
			{group: rules.Target(group, SCOPE[scope], listed) for group, scope, listed in layer.targets},
			layer.default_leaf,
			POLICY[layer.if_no_leaf],
			layer.auto_single,
		)
		for layer in model_layers
	}


def _load_model():
	spec = importlib.util.spec_from_file_location("tafsili_completion_model", MODEL_PATH)
	model = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(model)
	return model


@_isolated
def run_model_cases():
	model = _load_model()
	world = model.build()
	directory = ModelDirectory(world)
	failures = []
	for (
		name,
		layers,
		explicit,
		context,
		values,
		problem,
		account,
		company,
		stage,
		deferred,
		auto,
		filled,
		keys_changed,
	) in model.CASES:
		result = engine.complete(
			directory, company, account, _engine_layers(layers), explicit, context, stage, auto, keys_changed
		)
		if problem is None:
			ok = result.problem is None and result.values == (values or {})
		else:
			ok = result.problem is not None and result.problem.code in _expected(problem)
		if deferred is not None and result.deferred != deferred:
			ok = False
		if ok and problem is None and filled is not None and sorted(result.filled) != sorted(filled):
			ok = False
		if not ok:
			failures.append(
				(name, result.values, result.problem and result.problem.code, result.deferred, result.filled)
			)
	for name, layers, stored, expected in model.CARRY_CASES:
		got = engine.carry(directory, "C1", _engine_layers(layers), stored)
		if got != expected:
			failures.append((name, got))
	assert not failures, failures
	return f"{len(model.CASES) + len(model.CARRY_CASES)} cases"


# --- The database -----------------------------------------------------------------------------------


def _parties():
	customers = frappe.get_all("Customer", pluck="name", limit=3)
	suppliers = frappe.get_all("Supplier", pluck="name", limit=2)
	assert len(customers) == 3 and len(suppliers) == 2, "the test site needs customers and suppliers"
	return customers, suppliers


def _connect(leaf, doctype, master):
	leaf.reload()
	leaf.append("references", {"reference_doctype": doctype, "reference_name": master})
	leaf.save(ignore_permissions=True)
	return leaf


@_isolated
def run_database_cases():
	company = _company()
	customers, suppliers = _parties()
	ali, sepehr, nobody = customers
	moh = suppliers[0]
	persons = _group(
		company,
		"9401",
		"persons",
		masters=[
			{"master_doctype": "Customer"},
			{"master_doctype": "Supplier"},
			{"master_doctype": "Employee", "voucher_behavior": "Fill only"},
		],
	)
	persons2 = _group(company, "9402", "persons 2", masters=[{"master_doctype": "Customer"}])
	general = _group(company, "9403", "general")
	costs = _group(company, "9404", "costs", masters=[{"master_doctype": "Cost Center"}])
	l_ali = _connect(_leaf(company, persons.name, "1", "ali"), "Customer", ali)
	l_moh = _connect(_leaf(company, persons.name, "2", "moh"), "Supplier", moh)
	l_shared = _connect(_leaf(company, persons.name, "3", "shared"), "Customer", sepehr)
	_connect(l_shared, "Supplier", suppliers[1])
	l_loose = _leaf(company, persons.name, "4", "loose")
	l_ali2 = _connect(_leaf(company, persons2.name, "1", "ali 2"), "Customer", ali)
	l_gen = _leaf(company, general.name, "1", "gen")
	_leaf(company, general.name, "2", "gen2")
	cost_centers = frappe.get_all("Cost Center", filters={"company": company, "is_group": 0}, pluck="name")
	assert cost_centers, "the test company needs a cost center"
	l_cc = _connect(_leaf(company, costs.name, "1", "cc"), "Cost Center", cost_centers[0])

	def run(account, explicit=None, stage="C", auto=0, keys_changed=True, **context):
		return engine.complete_row(company, account, explicit or {}, context, stage, auto, keys_changed)

	def codes(result):
		return result.problem.code if result.problem else None

	a = _plain_account(company, "Zz Completion A")
	_set_layers(a, {1: (1, [(persons.name, rules.ALL, [])])})
	# 1 derive, 2 customer and supplier sides, 3 shared leaf, 4 master without a leaf, mandatory
	assert run(a, party_type="Customer", party=ali).values == {1: l_ali.name}
	assert run(a, party_type="Supplier", party=moh).values == {1: l_moh.name}
	assert run(a, party_type="Customer", party=sepehr).values == {1: l_shared.name}
	assert run(a, party_type="Supplier", party=suppliers[1]).values == {1: l_shared.name}
	assert codes(run(a, party_type="Customer", party=nobody)) == engine.NO_USABLE_LEAF
	# typed values: equal, contradicting (a) and (b), unlinked accepted when the master has no leaf
	assert run(a, {1: l_ali.name}, party_type="Customer", party=ali).values == {1: l_ali.name}
	assert codes(run(a, {1: l_shared.name}, party_type="Customer", party=ali)) == engine.CONTRADICTION_A
	assert codes(run(a, {1: l_loose.name}, party_type="Customer", party=ali)) == engine.CONTRADICTION_B
	assert run(a, {1: l_loose.name}, party_type="Customer", party=nobody).values == {1: l_loose.name}
	# Fill only: an Employee row derives nothing here (no employee leaf), a typed leaf is accepted
	assert run(a, {1: l_ali.name}, party_type="Employee", party="E1").values == {1: l_ali.name}
	# an automatic value is recomputed for the new party (a copied row) and bit handling
	copied = run(a, {1: l_ali.name}, auto=engine.auto_bits([1]), party_type="Supplier", party=moh)
	assert copied.values == {1: l_moh.name} and copied.filled == [1]
	assert engine.auto_layers(engine.auto_bits([1, 3])) == {1, 3}
	# a repost with unchanged keys keeps the stored automatic leaf although the group order would now pick another
	b = _plain_account(company, "Zz Completion B")
	_set_layers(b, {1: (1, [(persons2.name, rules.ALL, []), (persons.name, rules.ALL, [])])})
	assert run(b, party_type="Customer", party=ali).values == {1: l_ali2.name}, "first target wins"
	kept = run(
		b, {1: l_ali.name}, auto=engine.auto_bits([1]), keys_changed=False, party_type="Customer", party=ali
	)
	assert kept.values == {1: l_ali.name}
	assert run(
		b, {1: l_ali.name}, auto=engine.auto_bits([1]), keys_changed=True, party_type="Customer", party=ali
	).values == {1: l_ali2.name}
	# default leaf and the per-layer setting
	c = _plain_account(company, "Zz Completion C")
	doc = _set_layers(c, {1: (1, [(persons.name, rules.ALL, []), (general.name, rules.ALL, [])])})
	doc.tafsili_layers[0].default_leaf = l_gen.name
	doc.save(ignore_permissions=True)
	assert codes(run(c, party_type="Customer", party=nobody)) == engine.NO_USABLE_LEAF, (
		"refuse is the default for a mandatory layer"
	)
	assert run(c).values == {1: l_gen.name}, "no master applies: the default fills"
	doc.reload()
	doc.tafsili_layers[0].if_master_has_no_leaf = rules.USE_DEFAULT
	doc.save(ignore_permissions=True)
	assert run(c, party_type="Customer", party=nobody).values == {1: l_gen.name}
	# the only possible leaf of a manual layer is filled; the layer option turns it off
	only = _group(company, "9405", "only one")
	l_only = _leaf(company, only.name, "1", "only")
	d = _plain_account(company, "Zz Completion D")
	doc = _set_layers(d, {1: (1, [(only.name, rules.ALL, [])])})
	assert run(d).values == {1: l_only.name}
	doc.tafsili_layers[0].auto_fill_single = 0
	doc.save(ignore_permissions=True)
	assert codes(run(d)) == engine.MANDATORY
	assert run(d).problem.layer == 1
	# a connected group is never auto-filled, an optional layer stays empty
	e = _plain_account(company, "Zz Completion E")
	_set_layers(e, {1: (1, [(persons2.name, rules.ALL, [])])})
	assert codes(run(e, party_type="Supplier", party=moh)) == engine.MANDATORY
	f = _plain_account(company, "Zz Completion F")
	_set_layers(f, {1: (0, [(persons.name, rules.ALL, [])])})
	assert run(f).values == {} and run(f).problem is None
	assert run(f, party_type="Customer", party=nobody).values == {}, "optional layer: the empty setting"
	# cost center layer next to the person layer
	g = _plain_account(company, "Zz Completion G")
	_set_layers(g, {1: (1, [(persons.name, rules.ALL, [])]), 2: (1, [(costs.name, rules.ALL, [])])})
	both = run(g, party_type="Customer", party=ali, cost_center=cost_centers[0])
	assert both.values == {1: l_ali.name, 2: l_cc.name}
	assert codes(run(g, {2: l_cc.name}, party_type="Customer", party=ali, cost_center=cost_centers[-1])) in (
		None if len(cost_centers) == 1 else engine.CONTRADICTION_A,
	)
	# a layer the account lacks: refused at stage A, dropped at stage C
	assert codes(run(a, {2: l_cc.name}, stage="A", party_type="Customer", party=ali)) == engine.NO_LAYER
	assert run(a, {1: l_ali.name, 2: l_cc.name}, stage="C", party_type="Customer", party=ali).values == {
		1: l_ali.name
	}
	# validity: a disabled leaf, a disabled group, another company's leaf, one the layer does not allow
	l_ali.reload()
	l_ali.disabled = 1
	l_ali.save(ignore_permissions=True)
	assert codes(run(a, party_type="Customer", party=ali)) == engine.DISABLED
	l_ali.disabled = 0
	l_ali.save(ignore_permissions=True)
	assert run(a, party_type="Customer", party=ali).values == {1: l_ali.name}, (
		"enabling is seen at once (caches cleared)"
	)
	persons2.reload()
	persons2.disabled = 1
	persons2.save(ignore_permissions=True)
	assert codes(run(b, {1: l_ali2.name})) == engine.GROUP_DISABLED
	other_company = frappe.db.get_value("Company", {"name": ["!=", company]}, "name")
	if other_company:
		foreign_group = _group(other_company, "9406", "foreign")
		foreign = _leaf(other_company, foreign_group.name, "1", "foreign")
		assert codes(run(a, {1: foreign.name})) == engine.OTHER_COMPANY
	assert codes(run(a, {1: l_cc.name})) == engine.NOT_ALLOWED
	assert codes(run(a, {1: "no-such-leaf"})) == engine.UNKNOWN_LEAF
	# stage B: carry only where the row's account has the layer and accepts the leaf
	directory = engine.DbDirectory()
	assert engine.carry(directory, company, rules.get_layers(a), {1: l_ali.name}) == {1: l_ali.name}
	assert engine.carry(directory, company, rules.get_layers(g), {1: l_ali.name, 3: l_ali.name}) == {
		1: l_ali.name
	}
	assert engine.carry(directory, company, rules.get_layers(e), {1: l_ali.name}) == {}
	# the cache is dropped when connections change in the same request
	late = frappe.get_all("Customer", pluck="name", limit=1, order_by="creation desc")[0]
	before = run(a, party_type="Customer", party=late)
	if codes(before) == engine.NO_USABLE_LEAF:
		l_late = _connect(_leaf(company, persons.name, "9", "late"), "Customer", late)
		assert run(a, party_type="Customer", party=late).values == {1: l_late.name}
	# messages carry the codes of the leaves
	text = run(a, {1: l_shared.name}, party_type="Customer", party=ali).problem.message
	assert persons.group_code in text
	return "ok"


@_isolated
def run_bank_and_allocation_cases():
	"""The weak bank source (the account's single company Bank Account) and ERPNext's cost-center allocation."""
	company = _company()
	result = {}
	bank_account = frappe.db.get_value(
		"Bank Account",
		{"company": company, "is_company_account": 1, "account": ["is", "set"]},
		["name", "account"],
		as_dict=True,
	)
	banks = _group(company, "9411", "banks", masters=[{"master_doctype": "Bank Account"}])
	other = _leaf(company, banks.name, "2", "other bank")
	if bank_account:
		own = frappe.get_doc("Tafsili Leaf", _leaf(company, banks.name, "1", "own bank").name)
		own.append("references", {"reference_doctype": "Bank Account", "reference_name": bank_account.name})
		own.save(ignore_permissions=True)
		account = bank_account.account
		_set_layers(account, {1: (1, [(banks.name, rules.ALL, [])])})
		assert engine.complete_row(company, account, {}, {}).values == {1: own.name}, "weak source fills"
		assert engine.complete_row(company, account, {1: other.name}, {}).values == {1: other.name}, (
			"a weak source never contradicts"
		)
		assert (
			engine.complete_row(
				company, account, {1: other.name}, {"bank_account": bank_account.name}
			).problem.code
			== engine.CONTRADICTION_B
		)
		result["bank"] = "checked"
	else:
		result["bank"] = "skipped: the test company has no company Bank Account"
	cost_center = frappe.db.get_value("Cost Center", {"company": company, "is_group": 0}, "name")
	assert engine.has_active_allocation(company, "2026-01-01", cost_center) is False
	result["allocation"] = "no allocation: not split"
	return result


@_isolated
def run_editor_cases():
	"""What the screens are told: the same fill rule as the server, the default leaf, the editor's group list."""
	from rahparvaz.tafsili import api

	company = _company()
	customers, _suppliers = _parties()
	connected = _group(company, "9421", "connected", masters=[{"master_doctype": "Customer"}])
	manual = _group(company, "9422", "manual")
	off = _group(company, "9423", "off", masters=[{"master_doctype": "Customer", "voucher_behavior": "Off"}])
	only_connected = _connect(_leaf(company, connected.name, "1", "c"), "Customer", customers[0])
	only_manual = _leaf(company, manual.name, "1", "m")

	by_group = {row.name: row for row in api.get_editor_groups(company)}
	assert not by_group[connected.name].manual and by_group[manual.name].manual and by_group[off.name].manual
	assert by_group[connected.name].tafsili_type

	a = _plain_account(company, "Zz Editor A")
	doc = _set_layers(
		a,
		{
			1: (1, [(connected.name, rules.ALL, [])]),
			2: (1, [(manual.name, rules.ALL, [])]),
			3: (1, [(off.name, rules.ALL, [])]),
		},
	)
	doc.tafsili_layers[1].default_leaf = only_manual.name
	doc.save(ignore_permissions=True)
	layers = {row["layer"]: row for row in rules.describe(a)["layers"]}
	assert layers[1]["single_leaf"] is None, "a connected group is never auto-filled by the screen either"
	assert layers[2]["single_leaf"] == only_manual.name and layers[2]["default_leaf"] == only_manual.name
	assert layers[3]["single_leaf"] is None, "the off group has no leaf at all"
	doc.reload()
	doc.tafsili_layers[1].auto_fill_single = 0
	doc.save(ignore_permissions=True)
	assert {row["layer"]: row for row in rules.describe(a)["layers"]}[2]["single_leaf"] is None, (
		"the layer option switches it off"
	)
	labels = api.get_leaf_labels([only_manual.name, only_connected.name])
	assert labels[only_manual.name] == "9422/1 - m" and labels[only_connected.name] == "9421/1 - c", labels
	return "ok"
