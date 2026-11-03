"""V-B1 / V-B2: the Account layer editor's server rules, one refusal at a time, and the per-layer settings.

Each mutation starts from a valid one-layer setup of a fresh ledger account and must be refused with the message the design names;
the valid setups (every scope, two layers, a default leaf) must save.
"""

import frappe

from rahparvaz.memorandum.test_memorandum import _isolated
from rahparvaz.tafsili import layers as rules
from rahparvaz.tafsili.sample_data import COMPANY
from rahparvaz.tafsili.test_layers import _group, _leaf, _plain_account

OTHER_COMPANY = "شرکت آزمایشی بین‌شرکتی صندوق"


def run_all():
	return {"run_editor_matrix_check": run_editor_matrix_check(), "run_layer_settings_check": run_layer_settings_check()}


class Setup:
	"""A ledger account and groups to build layer tables for; ``save`` writes raw child rows so invalid input can be tried."""

	def __init__(self):
		self.account = _plain_account(COMPANY, "Zz Cfg Account")
		self.g1 = _group(COMPANY, "9831", "cfg one")
		self.g2 = _group(COMPANY, "9832", "cfg two")
		self.a1, self.a2, self.a3 = (_leaf(COMPANY, self.g1.name, str(n), f"cfg leaf {n}").name for n in (1, 2, 3))
		self.b1 = _leaf(COMPANY, self.g2.name, "1", "cfg b1").name
		self.other_group = None
		if frappe.db.exists("Company", OTHER_COMPANY):
			self.other_group = _group(OTHER_COMPANY, "9833", "cfg foreign").name
			self.other_leaf = _leaf(OTHER_COMPANY, self.other_group, "1", "cfg foreign leaf").name

	def save(self, layers=None, targets=None, leaves=None, account=None):
		doc = frappe.get_doc("Account", account or self.account)
		for table in ("tafsili_layers", "tafsili_targets", "tafsili_leaves"):
			doc.set(table, [])
		for row in layers if layers is not None else [{"layer_number": 1, "mandatory": 1}]:
			doc.append("tafsili_layers", row)
		for row in targets if targets is not None else [{"layer_number": 1, "tafsili_group": self.g1.name, "leaf_scope": rules.ALL}]:
			doc.append("tafsili_targets", row)
		for row in leaves or []:
			doc.append("tafsili_leaves", row)
		doc.save(ignore_permissions=True)
		return doc


def refused(call, fragment):
	frappe.db.savepoint("cfg_refused")
	try:
		call()
	except frappe.ValidationError as error:
		assert fragment in str(error), f"expected '{fragment}' in: {str(error)[:200]}"
		return
	finally:
		frappe.db.rollback(save_point="cfg_refused")
	raise AssertionError(f"accepted, expected a refusal containing '{fragment}'")


@_isolated
def run_editor_matrix_check():
	s = Setup()
	g1, g2 = s.g1.name, s.g2.name
	one = {"layer_number": 1, "tafsili_group": g1, "leaf_scope": rules.ALL}

	# Valid setups save: every scope, two layers.
	s.save()
	s.save(targets=[{**one, "leaf_scope": rules.ONLY}], leaves=[{"layer_number": 1, "tafsili_group": g1, "tafsili_leaf": s.a1}])
	s.save(targets=[{**one, "leaf_scope": rules.EXCEPT}], leaves=[{"layer_number": 1, "tafsili_group": g1, "tafsili_leaf": s.a2}])
	s.save(
		layers=[{"layer_number": 1, "mandatory": 1}, {"layer_number": 2, "mandatory": 0}],
		targets=[one, {"layer_number": 2, "tafsili_group": g2, "leaf_scope": rules.ALL}],
	)
	assert set(rules.get_layers(s.account)) == {1, 2}, "the saved account exposes its two layers to the engine"

	# Refusals.
	refused(lambda: s.save(layers=[{"layer_number": 0}]), "numbered 1 to")
	refused(lambda: s.save(layers=[{"layer_number": 9}]), "numbered 1 to")
	refused(lambda: s.save(layers=[{"layer_number": 1}, {"layer_number": 1}]), "only once")
	refused(lambda: s.save(targets=[{**one, "layer_number": 2}]), "is not defined")
	refused(lambda: s.save(targets=[{**one, "leaf_scope": "Nonsense"}]), "unknown scope")
	refused(lambda: s.save(targets=[one, one]), "only once per account")
	refused(lambda: s.save(targets=[]), "needs at least one Tafsili group")
	refused(lambda: s.save(targets=[one], leaves=[{"layer_number": 1, "tafsili_group": g1, "tafsili_leaf": s.a1}]), "lists none")
	refused(lambda: s.save(targets=[{**one, "leaf_scope": rules.ONLY}]), "Select at least one")
	refused(
		lambda: s.save(targets=[{**one, "leaf_scope": rules.ONLY}], leaves=[{"layer_number": 1, "tafsili_group": g1, "tafsili_leaf": s.b1}]),
		"is not a leaf of",
	)
	refused(
		lambda: s.save(targets=[{**one, "leaf_scope": rules.ONLY}], leaves=[{"layer_number": 1, "tafsili_group": g1, "tafsili_leaf": s.a1}] * 2),
		"only once per layer",
	)
	refused(
		lambda: s.save(targets=[{**one, "leaf_scope": rules.ONLY}], leaves=[{"layer_number": 1, "tafsili_group": g2, "tafsili_leaf": s.b1}]),
		"is not a group of layer",
	)
	if s.other_group:
		refused(lambda: s.save(targets=[{**one, "tafsili_group": s.other_group}]), "must belong to the account's company")
	frappe.db.set_value("Tafsili Group", g2, "disabled", 1)
	refused(lambda: s.save(targets=[{"layer_number": 1, "tafsili_group": g2, "leaf_scope": rules.ALL}]), "disabled Tafsili group")
	frappe.db.set_value("Tafsili Group", g2, "disabled", 0)
	frappe.db.set_value("Tafsili Leaf", s.a3, "disabled", 1)
	refused(
		lambda: s.save(targets=[{**one, "leaf_scope": rules.ONLY}], leaves=[{"layer_number": 1, "tafsili_group": g1, "tafsili_leaf": s.a3}]),
		"disabled Tafsili account",
	)
	frappe.db.set_value("Tafsili Leaf", s.a3, "disabled", 0)

	# A group account takes no layers.
	root = frappe.db.get_value("Account", s.account, "parent_account")
	group = frappe.get_doc({"doctype": "Account", "company": COMPANY, "account_name": "Zz Cfg Group", "parent_account": root, "is_group": 1}).insert(ignore_permissions=True)
	refused(lambda: s.save(account=group.name), "ledger accounts")
	return "ok"


@_isolated
def run_layer_settings_check():
	s = Setup()
	g1 = s.g1.name
	one = {"layer_number": 1, "tafsili_group": g1, "leaf_scope": rules.ALL}

	def layer(**extra):
		return [{"layer_number": 1, "mandatory": 1, **extra}]

	# A default leaf of the account's company and layer saves; the policy 'Use the default leaf' needs one.
	doc = s.save(layers=layer(default_leaf=s.a1, if_master_has_no_leaf="Use the default leaf"))
	assert rules.get_layers(doc.name)[1].default_leaf == s.a1 and rules.get_layers(doc.name)[1].policy() == rules.USE_DEFAULT
	refused(lambda: s.save(layers=layer(if_master_has_no_leaf="Use the default leaf")), "choose a default leaf")
	refused(lambda: s.save(layers=layer(if_master_has_no_leaf="Whatever")), "unknown setting")
	if s.other_group:
		refused(lambda: s.save(layers=layer(default_leaf=s.other_leaf)), "default leaf must be a Tafsili account of the account's company")
	frappe.db.set_value("Tafsili Leaf", s.a3, "disabled", 1)
	refused(lambda: s.save(layers=layer(default_leaf=s.a3)), "default leaf is disabled")
	frappe.db.set_value("Tafsili Leaf", s.a3, "disabled", 0)
	# A default leaf the layer does not allow (an Only-selected list without it) is refused.
	refused(
		lambda: s.save(
			layers=layer(default_leaf=s.a2), targets=[{**one, "leaf_scope": rules.ONLY}],
			leaves=[{"layer_number": 1, "tafsili_group": g1, "tafsili_leaf": s.a1}],
		),
		"",
	)
	return "ok"
