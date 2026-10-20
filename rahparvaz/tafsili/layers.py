"""Which Tafsili accounts a ledger account accepts, and the one function that decides.

An account has up to ``max_layers`` layers. A layer is mandatory or optional and has one
or more targets; each target is a Tafsili group with a scope:

* ``All Leaves``: every leaf of the group;
* ``Only Selected``: just the leaves listed for that layer and group;
* ``All Except Selected``: every leaf of the group but the ones listed.

A value of the layer comes from exactly one of its targets. A group appears at most once per
account, so a leaf in a posting is never ambiguous.

``leaf_allowed`` is the single rule. Validation, the link search and the editor all use it,
so they cannot disagree.
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili import settings

ALL = "All Leaves"
ONLY = "Only Selected"
EXCEPT = "All Except Selected"
SCOPES = (ALL, ONLY, EXCEPT)


class Target:
	__slots__ = ("group", "scope", "leaves")

	def __init__(self, group, scope, leaves):
		self.group, self.scope, self.leaves = group, scope, frozenset(leaves)


REFUSE = "Refuse"
USE_DEFAULT = "Use the default leaf"
LEAVE_EMPTY = "Leave empty"


class Layer:
	"""One layer of an account: its targets in the account's order, and what completion does for it.

	``default_leaf``, ``if_no_leaf`` (what to do when the row's master has no Tafsili account) and
	``auto_single`` (fill the only possible leaf of a layer whose groups are all manual) are the
	settings of design 2.2; ``policy`` resolves the blank ``if_no_leaf``.
	"""

	__slots__ = ("number", "mandatory", "targets", "default_leaf", "if_no_leaf", "auto_single")

	def __init__(self, number, mandatory, targets, default_leaf=None, if_no_leaf=None, auto_single=True):
		self.number, self.mandatory, self.targets = number, bool(mandatory), targets
		self.default_leaf, self.if_no_leaf = default_leaf or None, if_no_leaf or None
		self.auto_single = True if auto_single is None else bool(cint(auto_single))

	def policy(self):
		return self.if_no_leaf or (REFUSE if self.mandatory else LEAVE_EMPTY)

	def allows(self, group, leaf):
		return leaf_allowed(self, group, leaf)


def leaf_allowed(layer, group, leaf):
	"""Whether ``leaf`` (of ``group``) is an accepted value of ``layer``."""
	target = layer.targets.get(group)
	if not target:
		return False
	if target.scope == ALL:
		return True
	if target.scope == ONLY:
		return leaf in target.leaves
	return leaf not in target.leaves


# --- Loading --------------------------------------------------------------------------------

def _cache():
	if not hasattr(frappe.local, "tafsili_layer_cache"):
		frappe.local.tafsili_layer_cache = {"layers": {}, "leaves": {}}
	return frappe.local.tafsili_layer_cache


def clear_cache(account=None):
	cache = _cache()
	if account:
		cache["layers"].pop(account, None)
	else:
		cache["layers"].clear()
	cache["leaves"].clear()
	cache.pop("directory", None)


def get_layers(account):
	"""{layer number: Layer} of an account, from the three layer tables (cached per request)."""
	cache = _cache()["layers"]
	if account not in cache:
		cache[account] = load_layers("Account", account)
	return cache[account]


def load_layers(parenttype, parent):
	filters = {"parenttype": parenttype, "parent": parent}
	layers = frappe.get_all(
		"Account Tafsili Layer", filters={**filters, "parentfield": "tafsili_layers"},
		fields=["layer_number", "mandatory", "default_leaf", "if_master_has_no_leaf", "auto_fill_single"],
		order_by="layer_number", limit_page_length=0,
	)
	if not layers:
		return {}
	targets = frappe.get_all(
		"Account Tafsili Target", filters={**filters, "parentfield": "tafsili_targets"},
		fields=["layer_number", "tafsili_group", "leaf_scope"], order_by="idx", limit_page_length=0,
	)
	listed = defaultdict(set)
	for row in frappe.get_all(
		"Account Tafsili Leaf", filters={**filters, "parentfield": "tafsili_leaves"},
		fields=["layer_number", "tafsili_group", "tafsili_leaf"], limit_page_length=0,
	):
		listed[(cint(row.layer_number), row.tafsili_group)].add(row.tafsili_leaf)
	result = {}
	for layer in layers:
		number = cint(layer.layer_number)
		result[number] = Layer(number, layer.mandatory, {
			target.tafsili_group: Target(
				target.tafsili_group, target.leaf_scope or ALL, listed.get((number, target.tafsili_group), ())
			)
			for target in targets if cint(target.layer_number) == number
		}, layer.default_leaf, layer.if_master_has_no_leaf, layer.auto_fill_single)
	return result


def layers_from_document(doc):
	"""The same structure from the (possibly unsaved) child tables of an Account document."""
	listed = defaultdict(set)
	for row in doc.get("tafsili_leaves") or []:
		listed[(cint(row.layer_number), row.tafsili_group)].add(row.tafsili_leaf)
	result = {}
	for layer in doc.get("tafsili_layers") or []:
		number = cint(layer.layer_number)
		result[number] = Layer(number, layer.mandatory, {
			target.tafsili_group: Target(
				target.tafsili_group, target.leaf_scope or ALL, listed.get((number, target.tafsili_group), ())
			)
			for target in doc.get("tafsili_targets") or [] if cint(target.layer_number) == number
		}, layer.get("default_leaf"), layer.get("if_master_has_no_leaf"), layer.get("auto_fill_single", 1))
	return result


def leaf_identity(leaf):
	"""(company, group, disabled) of a leaf, cached per request.

	``disabled`` is true when the leaf or its group is switched off: neither takes new postings.
	"""
	cache = _cache()["leaves"]
	if leaf not in cache:
		row = frappe.db.sql(
			"""select leaf.company, leaf.tafsili_group, (leaf.disabled or coalesce(grp.disabled, 0)) as disabled,
				grp.disabled as group_disabled
			from `tabTafsili Leaf` leaf left join `tabTafsili Group` grp on grp.name = leaf.tafsili_group
			where leaf.name = %s""",
			leaf, as_dict=True,
		)
		cache[leaf] = row[0] if row else None
	return cache[leaf]


# --- Checking a posting row ---------------------------------------------------------------

def row_values(row, count=None):
	"""{layer: leaf} of a row-like object for the layers that hold a value."""
	values = {}
	for layer in range(1, (count or settings.max_layers()) + 1):
		leaf = row.get(f"tafsili_{layer}")
		if leaf:
			values[layer] = leaf
	return values


def check_values(company, account, values, layers=None):
	"""The first problem with the Tafsili values of a posting row on ``account``, or None."""
	layers = get_layers(account) if layers is None else layers
	for number in sorted(values):
		if number not in layers:
			return _("Account {0} has no Tafsili layer {1}.").format(account, number)
	for number, layer in sorted(layers.items()):
		leaf = values.get(number)
		if not leaf:
			if layer.mandatory:
				return _("Tafsili layer {0} is mandatory for account {1}.").format(number, account)
			continue
		identity = leaf_identity(leaf)
		if not identity:
			return _("Tafsili account {0} does not exist.").format(leaf)
		if identity.company != company:
			return _("Tafsili account {0} belongs to another company.").format(leaf)
		if identity.group_disabled:
			return _("The Tafsili group of Tafsili account {0} is disabled.").format(leaf)
		if identity.disabled:
			return _("Tafsili account {0} is disabled.").format(leaf)
		if not layer.allows(identity.tafsili_group, leaf):
			return _("Tafsili account {0} is not allowed in layer {1} of account {2}.").format(leaf, number, account)
	return None


def validate_row(company, account, row, *, label=None):
	"""Throw with a row-level message when the row's Tafsili values break the account's rules."""
	problem = check_values(company, account, row_values(row))
	if problem:
		frappe.throw(f"{label}: {problem}" if label else problem)


# --- The link search and the client description -------------------------------------------

_DIGITS = {ord(persian): str(index) for index, persian in enumerate("۰۱۲۳۴۵۶۷۸۹")}
_DIGITS.update({ord(arabic): str(index) for index, arabic in enumerate("٠١٢٣٤٥٦٧٨٩")})


def normalize_digits(text):
	"""Persian and Arabic-Indic digits as ASCII, so a code typed on a Persian keyboard still matches."""
	return (text or "").translate(_DIGITS)


def search_leaves(account, layer_number, txt="", start=0, page_len=20):
	"""[(leaf, "group/leaf - title")] a layer accepts, best matches first.

	Tafsili Leaf shows its title in links, and the link control takes the second column as the
	label it displays, so that column carries both the code and the title.
	"""
	layer = get_layers(account).get(cint(layer_number))
	if not layer:
		return []
	company = frappe.db.get_value("Account", account, "company")
	clauses, values = [], {"company": company}
	for index, target in enumerate(layer.targets.values()):
		clause = f"leaf.tafsili_group = %(group_{index})s"
		values[f"group_{index}"] = target.group
		if target.scope in (ONLY, EXCEPT):
			if not target.leaves:
				if target.scope == ONLY:
					continue
			else:
				values[f"listed_{index}"] = tuple(target.leaves)
				clause += f" and leaf.name {'in' if target.scope == ONLY else 'not in'} %(listed_{index})s"
		clauses.append(f"({clause})")
	if not clauses:
		return []
	text = normalize_digits(txt).strip()
	conditions = ""
	if text:
		values["like"] = f"%{text}%"
		values["code_like"] = f"{text.replace('/', '%')}%"
		# The exact name matters: after a pick, Frappe validates the link by running this same
		# search with the document name as the text and expects that row back. Without it the
		# chosen Tafsili account was refused and the cell emptied as soon as it lost focus.
		values["exact"] = text
		conditions = """ and (leaf.name = %(exact)s or leaf.leaf_code like %(like)s or leaf.leaf_title like %(like)s
			or grp.group_code like %(like)s or concat(grp.group_code, '/', leaf.leaf_code) like %(code_like)s)"""
	values.update(start=cint(start), page_len=cint(page_len) or 20)
	return frappe.db.sql(
		f"""select leaf.name, concat(grp.group_code, '/', leaf.leaf_code, ' - ', leaf.leaf_title)
		from `tabTafsili Leaf` leaf
		inner join `tabTafsili Group` grp on grp.name = leaf.tafsili_group
		where leaf.company = %(company)s and leaf.disabled = 0 and grp.disabled = 0 and ({' or '.join(clauses)}) {conditions}
		order by grp.group_code, cast(leaf.leaf_code as unsigned), leaf.leaf_code
		limit %(start)s, %(page_len)s""",  # nosec B608 - fixed text, values bound
		values,
	)


def resolve_leaf(account, layer_number, text):
	"""The leaf name a typed text stands for in a layer, or None.

	The cell accepts what a person types: the document name, the code ("10/10", also in Persian
	digits, with or without " - title"), or a text that matches exactly one accepted account.
	"""
	text = normalize_digits(text).strip()
	if not text:
		return None
	# A label read back from the list ("10/10 - title") is searched by its code.
	code = text.split(" - ", 1)[0].strip() if " - " in text and "::" not in text else text
	found = search_leaves(account, layer_number, code, 0, 8)
	for name, label in found:
		if name == text or label == text or label.split(" - ", 1)[0] == code:
			return name
	return found[0][0] if len(found) == 1 else None


def describe(account):
	"""What the entry screens need to know about an account's layers, in one call."""
	from rahparvaz.tafsili import completion

	company = frappe.db.get_value("Account", account, "company")
	directory = completion.DbDirectory()
	layers = []
	for number, layer in sorted(get_layers(account).items()):
		groups = {
			row.name: row for row in frappe.get_all(
				"Tafsili Group", filters={"name": ["in", list(layer.targets)]},
				fields=["name", "group_code", "group_title"], limit_page_length=0,
			)
		}
		# The screens fill the same cells the server does (design 4.2 step 5): the only possible leaf of a
		# mandatory layer whose groups are all manual, unless the layer switches that off.
		single = None
		if layer.mandatory and layer.auto_single and completion._all_manual(directory, layer):
			single = single_leaf(company, layer)
		layers.append({
			"layer": number,
			"mandatory": int(layer.mandatory),
			"targets": [
				{"group": group, "group_code": groups[group].group_code if group in groups else "",
					"group_title": groups[group].group_title if group in groups else "", "scope": target.scope}
				for group, target in layer.targets.items()
			],
			"single_leaf": single,
			"default_leaf": layer.default_leaf,
		})
	return {"account": account, "company": company, "layers": layers}


def single_leaf(company, layer):
	"""The leaf a layer would take if it can take exactly one."""
	count = 0
	found = None
	for target in layer.targets.values():
		if frappe.db.get_value("Tafsili Group", target.group, "disabled"):
			continue
		if target.scope == ONLY:
			candidates = list(target.leaves)
			rows = frappe.get_all(
				"Tafsili Leaf", filters={"name": ["in", candidates or [""]], "company": company, "disabled": 0},
				pluck="name", limit_page_length=3,
			)
		else:
			filters = {"tafsili_group": target.group, "company": company, "disabled": 0}
			if target.scope == EXCEPT and target.leaves:
				filters["name"] = ["not in", list(target.leaves)]
			rows = frappe.get_all("Tafsili Leaf", filters=filters, pluck="name", limit_page_length=3)
		count += len(rows)
		found = rows[0] if rows else found
		if count > 1:
			return None
	return found if count == 1 else None


# --- Is a layer or a target in use? --------------------------------------------------------

def layer_in_use(account, layer, group=None):
	"""Whether a live posting of the account carries a value in this layer (and group).

	Financial accounts post to the GL, memorandum accounts to their own ledger.
	"""
	column = f"tafsili_{cint(layer)}"
	table = "Memorandum Ledger Entry" if frappe.db.get_value("Account", account, "is_memorandum") else "GL Entry"
	if not frappe.db.has_column(table, column):
		return False
	conditions = f"account = %s and is_cancelled = 0 and `{column}` is not null and `{column}` != ''"
	values = [account]
	if group:
		conditions += f" and `{column}` in (select name from `tabTafsili Leaf` where tafsili_group = %s)"
		values.append(group)
	return bool(frappe.db.sql(f"select 1 from `tab{table}` where {conditions} limit 1", values))  # nosec B608


def leaf_in_use(leaf):
	"""Whether a Tafsili account is carried by any posting row, voucher row or account setup.

	It decides whether the account may move to another group or company: a posting's meaning (which
	group it is counted in, which layer rule accepted it) would change with it.
	"""
	count = settings.max_layers()
	places = [(doctype, [f"tafsili_{n}" for n in range(1, count + 1)]) for doctype in
		(*settings.CUSTOM_COLUMN_DOCTYPES, *settings.OWN_COLUMN_DOCTYPES)]
	places += [
		(doctype, [f"{prefix}tafsili_{n}" for n in range(1, count + 1)])
		for doctype, (prefix, _after, _caption) in settings.HEADER_COLUMN_DOCTYPES.items()
	]
	places.append(("Account Tafsili Leaf", ["tafsili_leaf"]))
	places.append(("Account Tafsili Layer", ["default_leaf"]))
	for doctype, columns in places:
		for column in columns:
			if frappe.db.has_column(doctype, column) and frappe.db.exists(doctype, {column: leaf}):
				return True
	return False


def used_leaves(account, limit=5000):
	"""{layer number: {leaf}} carried by the live postings of an account.

	Financial accounts post to the GL, memorandum accounts to their own ledger.
	"""
	table = "Memorandum Ledger Entry" if frappe.db.get_value("Account", account, "is_memorandum") else "GL Entry"
	used = {}
	for layer in range(1, settings.max_layers() + 1):
		column = f"tafsili_{layer}"
		if not frappe.db.has_column(table, column):
			continue
		rows = frappe.db.sql(
			f"""select distinct `{column}` from `tab{table}`
			where account = %s and is_cancelled = 0 and `{column}` is not null and `{column}` != '' limit {int(limit)}""",  # nosec B608
			account,
		)
		if rows:
			used[layer] = {row[0] for row in rows}
	return used
