"""Completion: which Tafsili account a posting row gets when the person did not type one (design 4.2).

``complete`` is pure: it reads the world only through a ``Directory`` (groups, leaves, connections), so the
same code runs against the database (``DbDirectory``) and against the small in-memory world of the
executable model (``docs/tafsili_completion_model.py``), whose 68 cases are the unit tests
(``test_completion.run_model_cases``).

A cell is *typed* (entered by a person or a program) or *automatic* (filled by an earlier completion: its
bit in ``tafsili_auto``). Per layer, in order:

0. an automatic value is recomputed, never compared;
1. candidates: for each target group in the account's order and each master doctype the group connects
   (behaviour not Off), the doctype's resolver reads the row's context; a strong source is a field of the row,
   a weak one is looked up from the account (its single company Bank Account);
2. a typed value is kept unless it contradicts a strong candidate of a "Fill and check" group;
3. otherwise the first candidate with a leaf the layer allows fills the cell;
4. otherwise, when a master resolved but has no usable leaf, the layer's setting decides (refuse, the default
   leaf, leave empty);
5. otherwise (no master resolved): the default leaf, else the only possible leaf of a layer whose groups are all
   manual, else a mandatory layer is refused and an optional one stays empty.

The company decides all of it: nothing here depends on the type of an account.
"""

from dataclasses import dataclass, field

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili import layers as rules

CHECK, FILL, OFF = "Fill and check", "Fill only", "Off"
STRONG, WEAK = "strong", "weak"
STAGE_A, STAGE_C = "A", "C"
PARTY_DOCTYPES = ("Customer", "Supplier", "Employee", "Shareholder")

# Problem codes (tests and the refusal log read these, never the text).
NO_LAYER = "no_layer"
UNKNOWN_LEAF = "unknown_leaf"
OTHER_COMPANY = "other_company"
DISABLED = "disabled"
GROUP_DISABLED = "group_disabled"
NOT_ALLOWED = "not_allowed"
CONTRADICTION_A = "contradiction_a"
CONTRADICTION_B = "contradiction_b"
NO_USABLE_LEAF = "no_usable_leaf"
MANDATORY = "mandatory_no_source"


@dataclass
class Problem:
	code: str
	message: str
	layer: int | None = None
	detail: dict = field(default_factory=dict)


@dataclass
class Result:
	values: dict
	problem: Problem | None = None
	deferred: list = field(default_factory=list)
	filled: list = field(default_factory=list)


@dataclass
class LeafInfo:
	name: str
	company: str
	group: str
	disabled: bool = False
	group_disabled: bool = False


class Directory:
	"""What completion needs to know about groups and leaves. Subclasses answer from the database or from a model."""

	def masters(self, group):
		"""{master doctype: behaviour} of a group (Off included)."""
		raise NotImplementedError

	def leaf(self, name):
		"""LeafInfo, or None when the leaf does not exist."""
		raise NotImplementedError

	def references(self, leaf):
		"""{(doctype, master)} a leaf is connected to."""
		raise NotImplementedError

	def leaf_of(self, group, doctype, master):
		"""The leaf of ``group`` connected to the master, or None (at most one: a unique key)."""
		raise NotImplementedError

	def single_possible_leaf(self, layer, company):
		"""The only leaf the layer could take (enabled, of the company, in an enabled group), or None."""
		raise NotImplementedError

	def bank_account_of(self, account):
		"""The single company Bank Account of a ledger account (weak source), or None."""
		raise NotImplementedError

	def label(self, name):
		return name


class DbDirectory(Directory):
	"""Answers from the database, caching per request (the cache is cleared with the layer cache)."""

	def _cache(self):
		return rules._cache().setdefault("directory", {})

	def masters(self, group):
		cache = self._cache()
		key = ("masters", group)
		if key not in cache:
			cache[key] = {
				row.master_doctype: row.voucher_behavior or CHECK
				for row in frappe.get_all(
					"Tafsili Group Master",
					filters={"parent": group, "parenttype": "Tafsili Group"},
					fields=["master_doctype", "voucher_behavior"],
					order_by="idx",
					limit_page_length=0,
				)
			}
		return cache[key]

	def leaf(self, name):
		identity = rules.leaf_identity(name)
		if not identity:
			return None
		return LeafInfo(
			name,
			identity.company,
			identity.tafsili_group,
			disabled=bool(cint(identity.disabled)),
			group_disabled=bool(cint(identity.group_disabled)),
		)

	def references(self, leaf):
		cache = self._cache()
		key = ("refs", leaf)
		if key not in cache:
			cache[key] = {
				(row.reference_doctype, row.reference_name)
				for row in frappe.get_all(
					"Tafsili Leaf Reference",
					filters={"parent": leaf, "parenttype": "Tafsili Leaf"},
					fields=["reference_doctype", "reference_name"],
					limit_page_length=0,
				)
			}
		return cache[key]

	def leaf_of(self, group, doctype, master):
		cache = self._cache()
		key = ("leaf_of", group, doctype, master)
		if key not in cache:
			cache[key] = frappe.db.get_value(
				"Tafsili Leaf Reference",
				{
					"tafsili_group": group,
					"reference_doctype": doctype,
					"reference_name": master,
					"parenttype": "Tafsili Leaf",
				},
				"parent",
			)
		return cache[key]

	def single_possible_leaf(self, layer, company):
		return rules.single_leaf(company, layer)

	def bank_account_of(self, account):
		cache = self._cache()
		key = ("bank", account)
		if key not in cache:
			cache[key] = frappe.db.get_value(
				"Bank Account", {"account": account, "is_company_account": 1}, "name"
			)
		return cache[key]

	def label(self, name):
		from rahparvaz.tafsili.leaves import leaf_labels

		return leaf_labels([name]).get(name, frappe._dict(code=name)).code


# --- Resolvers: what a row's context says about a master ------------------------------------------


def resolve(doctype, context, account, directory):
	"""(master, strength) the row's context names for a master doctype, or None.

	Only the doctypes with a resolver can be derived; any other doctype is connectable but never derived.
	"""
	if doctype in PARTY_DOCTYPES:
		party = context.get("party")
		return (party, STRONG) if party and context.get("party_type") == doctype else None
	if doctype == "Cost Center":
		return (context["cost_center"], STRONG) if context.get("cost_center") else None
	if doctype == "Project":
		return (context["project"], STRONG) if context.get("project") else None
	if doctype == "Cheque":
		return (context["cheque"], STRONG) if context.get("cheque") else None
	if doctype == "Bank Account":
		if context.get("bank_account"):
			return context["bank_account"], STRONG
		found = directory.bank_account_of(account)
		return (found, WEAK) if found else None
	return None


# --- One layer -------------------------------------------------------------------------------------


def complete_layer(directory, company, account, layer, explicit, context, stage, auto=False):
	"""(value or None, Problem or None, deferred, filled by completion)."""
	if auto:
		explicit = None  # an automatic value is recomputed, never compared
	candidates = []
	deferred = False
	for group in layer.targets:
		for doctype, behaviour in directory.masters(group).items():
			if behaviour == OFF:
				continue
			resolved = resolve(doctype, context, account, directory)
			if resolved is None:
				continue
			master, strength = resolved
			if stage == STAGE_A and doctype == "Cost Center" and context.get("will_split"):
				deferred = True  # the allocation splits the row later; stage C derives each part
				continue
			candidates.append(
				(group, doctype, master, strength, directory.leaf_of(group, doctype, master), behaviour)
			)

	number = layer.number
	if explicit:
		typed = directory.leaf(explicit)
		if typed is None:
			return (
				None,
				Problem(UNKNOWN_LEAF, _("Tafsili account {0} does not exist.").format(explicit), number),
				False,
				False,
			)
		for group, doctype, master, strength, leaf, behaviour in candidates:
			if behaviour != CHECK or strength != STRONG:
				continue
			same_doctype = {name for (kind, name) in directory.references(explicit) if kind == doctype}
			if same_doctype and master not in same_doctype:
				return (
					None,
					Problem(
						CONTRADICTION_A,
						_("Tafsili account {0} belongs to {1} {2}, but the row is for {1} {3}.").format(
							directory.label(explicit), _(doctype), ", ".join(sorted(same_doctype)), master
						),
						number,
						{"leaf": explicit, "doctype": doctype, "master": master},
					),
					False,
					False,
				)
			if typed.group == group and leaf and leaf != explicit:
				return (
					None,
					Problem(
						CONTRADICTION_B,
						_("{0} {1} has the Tafsili account {2} in this group, not {3}.").format(
							_(doctype), master, directory.label(leaf), directory.label(explicit)
						),
						number,
						{"leaf": explicit, "expected": leaf, "doctype": doctype, "master": master},
					),
					False,
					False,
				)
		value = explicit
	else:
		value = None
		for _group, _doctype, _master, _strength, leaf, behaviour in candidates:
			if leaf and behaviour in (CHECK, FILL) and _layer_allows(directory, layer, leaf):
				value = leaf
				break
		if value is None:
			resolved = [
				c for c in candidates if c[3] == STRONG or c[4]
			]  # a weak source without a leaf is no source
			if resolved:
				policy = layer.policy()
				if policy == rules.USE_DEFAULT and layer.default_leaf:
					value = layer.default_leaf
				elif policy == rules.LEAVE_EMPTY and not layer.mandatory:
					return None, None, deferred, False
				else:
					names = ", ".join(f"{_(c[1])} {c[2]}" for c in resolved)
					return (
						None,
						Problem(
							NO_USABLE_LEAF,
							_(
								"{0} has no usable Tafsili account for layer {1} of account {2}: create or connect one."
							).format(names, number, account),
							number,
							{"masters": [(c[1], c[2]) for c in resolved]},
						),
						deferred,
						False,
					)
			elif deferred:
				return None, None, True, False
			else:
				if layer.default_leaf:
					value = layer.default_leaf
				elif layer.mandatory and layer.auto_single and _all_manual(directory, layer):
					value = directory.single_possible_leaf(layer, company)
				if value is None:
					if layer.mandatory:
						return (
							None,
							Problem(
								MANDATORY,
								_(
									"Tafsili layer {0} is mandatory for account {1} and nothing can fill it."
								).format(number, account),
								number,
							),
							False,
							False,
						)
					return None, None, False, False

	filled = not explicit
	leaf = directory.leaf(value)
	if leaf is None:
		return (
			None,
			Problem(UNKNOWN_LEAF, _("Tafsili account {0} does not exist.").format(value), number),
			False,
			False,
		)
	label = directory.label(value)
	if leaf.company != company:
		return (
			None,
			Problem(
				OTHER_COMPANY, _("Tafsili account {0} belongs to another company.").format(label), number
			),
			False,
			False,
		)
	if leaf.group_disabled:
		return (
			None,
			Problem(
				GROUP_DISABLED,
				_("The Tafsili group of Tafsili account {0} is disabled.").format(label),
				number,
			),
			False,
			False,
		)
	if leaf.disabled:
		return (
			None,
			Problem(DISABLED, _("Tafsili account {0} is disabled.").format(label), number),
			False,
			False,
		)
	if not _layer_allows(directory, layer, value):
		return (
			None,
			Problem(
				NOT_ALLOWED,
				_("Tafsili account {0} is not allowed in layer {1} of account {2}.").format(
					label, number, account
				),
				number,
			),
			False,
			False,
		)
	return value, None, False, filled


def _layer_allows(directory, layer, leaf):
	info = directory.leaf(leaf)
	return bool(info) and layer.allows(info.group, leaf)


def _all_manual(directory, layer):
	"""Every group of the layer is manual: no master rows, or all of them Off."""
	return all(all(b == OFF for b in directory.masters(group).values()) for group in layer.targets)


# --- A row ------------------------------------------------------------------------------------------


def complete(
	directory, company, account, layers, explicit, context, stage=STAGE_C, auto=frozenset(), keys_changed=True
):
	"""Complete every layer of an account's row.

	``layers`` is {number: Layer}; ``explicit`` is {number: leaf}; ``auto`` is the set of layer numbers whose
	explicit value was filled by an earlier completion; at stage C ``keys_changed`` False keeps those values
	(a repost reproduces them; the master may have been relinked since).
	"""
	values, deferred_layers, filled_layers = {}, [], []
	explicit = {number: leaf for number, leaf in explicit.items() if leaf}
	for number in list(explicit):
		if number not in layers:
			if stage == STAGE_A:
				return Result(
					{},
					Problem(
						NO_LAYER, _("Account {0} has no Tafsili layer {1}.").format(account, number), number
					),
				)
			explicit.pop(
				number
			)  # stage C: a copy made by ERPNext (offsetting, split) whose account does not take it
	for number, layer in sorted(layers.items()):
		is_auto = number in auto
		keep = stage == STAGE_C and not keys_changed and is_auto and bool(explicit.get(number))
		value, problem, deferred, filled = complete_layer(
			directory,
			company,
			account,
			layer,
			explicit.get(number),
			context,
			stage,
			auto=is_auto and not keep,
		)
		if keep and not problem:
			filled = True  # a stored automatic value kept as it is
		if problem:
			return Result(values, problem, deferred_layers, filled_layers)
		if deferred:
			deferred_layers.append(number)
		if value:
			values[number] = value
			if filled:
				filled_layers.append(number)
	return Result(values, None, deferred_layers, filled_layers)


def carry(directory, company, layers, stored):
	"""Stage B: a stored value goes to a GL row only where that row's account has the layer and accepts the leaf."""
	out = {}
	for number, leaf in stored.items():
		layer = layers.get(number)
		info = directory.leaf(leaf) if layer else None
		if info and info.company == company and layer.allows(info.group, leaf):
			out[number] = leaf
	return out


def verbatim(directory, company, stored):
	"""A year-end row keeps every stored value, whatever the account's layers allow today; only the company is checked."""
	for leaf in stored.values():
		info = directory.leaf(leaf)
		if not info or info.company != company:
			frappe.throw(_("{0} is not a Tafsili account of {1}.").format(leaf, company))
	return dict(stored)


# --- The automatic marker ---------------------------------------------------------------------------


def auto_layers(bits):
	"""The layer numbers whose bit is set in a ``tafsili_auto`` value."""
	bits = cint(bits)
	return frozenset(number for number in range(1, 9) if bits & (1 << (number - 1)))


def auto_bits(numbers):
	return sum(1 << (cint(number) - 1) for number in numbers)


# --- Context ----------------------------------------------------------------------------------------


def has_active_allocation(company, posting_date, cost_center):
	"""Whether ERPNext will split a posting to this cost center (a Cost Center Allocation applies)."""
	if not cost_center or "erpnext" not in frappe.get_installed_apps():
		return False
	from erpnext.accounts.general_ledger import get_cost_center_allocation_data

	return bool(get_cost_center_allocation_data(company, posting_date, cost_center))


def complete_row(company, account, explicit, context, stage=STAGE_C, auto=0, keys_changed=True):
	"""``complete`` against the database, with the account's layers."""
	return complete(
		DbDirectory(),
		company,
		account,
		rules.get_layers(account),
		explicit,
		context,
		stage,
		auto if isinstance(auto, (set, frozenset)) else auto_layers(auto),
		keys_changed,
	)
