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

import re
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili import settings
from rahparvaz.tafsili.leaves import leaf_text

ALL = "All Leaves"
ONLY = "Only Selected"
EXCEPT = "All Except Selected"
SCOPES = (ALL, ONLY, EXCEPT)


class Target:
	__slots__ = ("group", "leaves", "scope")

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

	__slots__ = ("auto_single", "default_leaf", "if_no_leaf", "mandatory", "number", "targets")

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
	cache.pop("large", None)
	cache.pop("large_groups", None)


def get_layers(account):
	"""{layer number: Layer} of an account, from the three layer tables (cached per request)."""
	cache = _cache()["layers"]
	if account not in cache:
		cache[account] = load_layers("Account", account)
	return cache[account]


def load_layers(parenttype, parent):
	filters = {"parenttype": parenttype, "parent": parent}
	layers = frappe.get_all(
		"Account Tafsili Layer",
		filters={**filters, "parentfield": "tafsili_layers"},
		fields=["layer_number", "mandatory", "default_leaf", "if_master_has_no_leaf", "auto_fill_single"],
		order_by="layer_number",
		limit_page_length=0,
	)
	if not layers:
		return {}
	targets = frappe.get_all(
		"Account Tafsili Target",
		filters={**filters, "parentfield": "tafsili_targets"},
		fields=["layer_number", "tafsili_group", "leaf_scope"],
		order_by="idx",
		limit_page_length=0,
	)
	listed = defaultdict(set)
	for row in frappe.get_all(
		"Account Tafsili Leaf",
		filters={**filters, "parentfield": "tafsili_leaves"},
		fields=["layer_number", "tafsili_group", "tafsili_leaf"],
		limit_page_length=0,
	):
		listed[(cint(row.layer_number), row.tafsili_group)].add(row.tafsili_leaf)
	result = {}
	for layer in layers:
		number = cint(layer.layer_number)
		result[number] = Layer(
			number,
			layer.mandatory,
			{
				target.tafsili_group: Target(
					target.tafsili_group,
					target.leaf_scope or ALL,
					listed.get((number, target.tafsili_group), ()),
				)
				for target in targets
				if cint(target.layer_number) == number
			},
			layer.default_leaf,
			layer.if_master_has_no_leaf,
			layer.auto_fill_single,
		)
	return result


def layers_from_document(doc):
	"""The same structure from the (possibly unsaved) child tables of an Account document."""
	listed = defaultdict(set)
	for row in doc.get("tafsili_leaves") or []:
		listed[(cint(row.layer_number), row.tafsili_group)].add(row.tafsili_leaf)
	result = {}
	for layer in doc.get("tafsili_layers") or []:
		number = cint(layer.layer_number)
		result[number] = Layer(
			number,
			layer.mandatory,
			{
				target.tafsili_group: Target(
					target.tafsili_group,
					target.leaf_scope or ALL,
					listed.get((number, target.tafsili_group), ()),
				)
				for target in doc.get("tafsili_targets") or []
				if cint(target.layer_number) == number
			},
			layer.get("default_leaf"),
			layer.get("if_master_has_no_leaf"),
			layer.get("auto_fill_single", 1),
		)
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
			leaf,
			as_dict=True,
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
			return _("Tafsili account {0} belongs to another company.").format(leaf_text(leaf))
		if identity.group_disabled:
			return _("The Tafsili group of Tafsili account {0} is disabled.").format(leaf_text(leaf))
		if identity.disabled:
			return _("Tafsili account {0} is disabled.").format(leaf_text(leaf))
		if not layer.allows(identity.tafsili_group, leaf):
			return _("Tafsili account {0} is not allowed in layer {1} of account {2}.").format(
				leaf_text(leaf), number, account
			)
	return None


# --- The link search and the client description -------------------------------------------


def normalize_digits(text):
	"""Persian and Arabic-Indic digits as ASCII, so a code typed on a Persian keyboard still matches."""
	from rahparvaz.tafsili.text import normalize_digits as digits

	return digits(text)


def _prefix_ranges(digits):
	"""Numeric ranges of every code number that starts with ``digits`` (no leading zero), up to 15 digits."""
	base = int(digits)
	return [(base * 10**extra, (base + 1) * 10**extra - 1) for extra in range(0, 16 - len(digits))]


FULLTEXT_MIN = 3  # the shortest word InnoDB's full-text index keeps (innodb_ft_min_token_size)
LARGE = 20000  # in a group above this many leaves a text inside a title is found through the full-text index


def _large_leaf_table():
	"""Whether the leaves of all groups together are that many (the engine's own estimate, instantly)."""
	cache = _cache()
	if "large" not in cache:
		row = frappe.db.sql(
			"select table_rows from information_schema.tables where table_schema = database() and table_name = 'tabTafsili Leaf'"
		)
		cache["large"] = bool(row and cint(row[0][0]) > LARGE)
	return cache["large"]


def _large_group(group):
	"""Whether a group has too many leaves to read every title at each keystroke. The count stops at the limit."""
	cache = _cache().setdefault("large_groups", {})
	if group not in cache:
		cache[group] = _large_leaf_table() and (
			frappe.db.sql(
				"""select count(*) from (
					select 1 from `tabTafsili Leaf` where tafsili_group = %s limit %s
				) counted""",
				(group, LARGE + 1),
			)[0][0]
			> LARGE
		)
	return cache[group]


def _contains_phase(text, group):
	"""(condition, values) that finds a text inside a title, or None when that would need a scan of a big group.

	Small groups are scanned with LIKE. A big one uses the full-text index, which matches the start of a word
	(``رضا`` finds ``رضایی``) for words of three letters or more; shorter words filter the rows it finds.
	"""
	tokens = text.split(" ")
	if not _large_group(group):
		return (
			" and ".join(f"leaf.title_key like %(token_{index})s" for index in range(len(tokens))),
			{f"token_{index}": f"%{token}%" for index, token in enumerate(tokens)},
		)
	words = [word for token in tokens for word in re.findall(r"\w+", token)]
	long_words = [word for word in words if len(word) >= FULLTEXT_MIN]
	if not long_words:
		return None
	short = [word for word in words if len(word) < FULLTEXT_MIN]
	condition = "match(leaf.title_key) against (%(fulltext)s in boolean mode)"
	values = {"fulltext": " ".join(f"+{word}*" for word in long_words)}
	for index, word in enumerate(short):
		condition += f" and leaf.title_key like %(short_{index})s"
		values[f"short_{index}"] = f"%{word}%"
	return condition, values


def _phases(text, raw, group, group_code):
	"""[(condition, values)] of the typed text for the leaves of one group, best matches first.

	Each phase uses one index (the primary key, the numeric code, the title key) except the last, which scans the
	group for the text inside a title; the caller asks for a phase only while the page is not full.
	"""
	phases = [("leaf.name = %(exact)s", {"exact": raw})]
	if text.replace("/", "").isdigit():
		numeric = text.replace("/", "")
		splits = []  # the leaf digits of "10/15" as typed, or of "1015" split at every position that is this group's code
		if "/" in text:
			head, _slash, tail = text.partition("/")
			if head and group_code.startswith(head):
				splits.append(tail)
		else:
			if group_code.startswith(text):
				phases.append(("1 = 1", {}))  # the typed digits start this group's code: all its leaves
			splits.append(text)
			splits.extend(numeric[k:] for k in range(1, len(numeric)) if group_code == numeric[:k])
		for digits in splits:
			if not digits:
				phases.append(("1 = 1", {}))
			elif digits.startswith("0"):
				phases.append(("leaf.leaf_code like %(code_like)s", {"code_like": f"{digits}%"}))
			else:
				ranges = " or ".join(
					f"leaf.code_number between {low} and {high}" for low, high in _prefix_ranges(digits)
				)
				phases.append((f"({ranges})", {}))  # integers only
	phases.append(("leaf.title_key like %(title_prefix)s", {"title_prefix": f"{text}%"}))
	contains = _contains_phase(text, group)
	if contains:
		phases.append(contains)
	return phases


def search_leaves(account, layer_number, txt="", start=0, page_len=20):
	"""[(leaf, "group/leaf - title")] a layer accepts, best matches first.

	Tafsili Leaf shows its title in links, and the link control takes the second column as the
	label it displays, so that column carries both the code and the title.

	The typed text is a code (also in Persian digits, with or without the slash: ``1015`` is group 10, leaf 15, and
	every other split of the digits) or part of a title (matched after Persian normalisation). The best matches come
	first: the exact name, the code, the start of a title, then a text inside a title; each step uses its own index
	and the next one is only asked for while the page is not full.
	"""
	from rahparvaz.tafsili.text import normalize_text

	layer = get_layers(account).get(cint(layer_number))
	if not layer:
		return []
	company = frappe.db.get_value("Account", account, "company")
	start, page_len = cint(start), cint(page_len) or 20
	wanted = start + page_len
	raw = normalize_digits(txt).strip()
	text = normalize_text(txt)
	groups = frappe.get_all(
		"Tafsili Group",
		filters={"name": ["in", list(layer.targets)], "disabled": 0},
		fields=["name", "group_code"],
		order_by="group_code asc",
		limit_page_length=0,
	)
	plans = {}
	for group in groups:
		target = layer.targets[group.name]
		base = ["leaf.company = %(company)s", "leaf.tafsili_group = %(group)s", "leaf.disabled = 0"]
		values = {"company": company, "group": group.name}
		if target.scope in (ONLY, EXCEPT):
			if not target.leaves and target.scope == ONLY:
				continue
			if target.leaves:
				values["listed"] = tuple(target.leaves)
				base.append(f"leaf.name {'in' if target.scope == ONLY else 'not in'} %(listed)s")
		plans[group.name] = (
			group.group_code,
			" and ".join(base),
			values,
			_phases(text, raw, group.name, group.group_code) if text else [("1 = 1", {})],
		)
	rows, seen = [], set()
	for phase_number in range(max((len(plan[3]) for plan in plans.values()), default=0)):
		for _name, (group_code, base, values, phases) in plans.items():
			if len(rows) >= wanted:
				return rows[start:wanted]
			if phase_number >= len(phases):
				continue
			condition, extra = phases[phase_number]
			query_values = {**values, **extra, "limit": wanted - len(rows), "seen": tuple(seen) or ("",)}
			for leaf, code, title in frappe.db.sql(
				f"""select leaf.name, leaf.leaf_code, leaf.leaf_title from `tabTafsili Leaf` leaf
				where {base} and ({condition}) and leaf.name not in %(seen)s order by leaf.code_number limit %(limit)s""",  # nosec B608 - fixed text, values bound
				query_values,
			):
				seen.add(leaf)
				rows.append((leaf, f"{group_code}/{code} - {title}"))
	return rows[start:wanted]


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
			row.name: row
			for row in frappe.get_all(
				"Tafsili Group",
				filters={"name": ["in", list(layer.targets)]},
				fields=["name", "group_code", "group_title"],
				limit_page_length=0,
			)
		}
		# The screens fill the same cells the server does (design 4.2 step 5): the only possible leaf of a
		# mandatory layer whose groups are all manual, unless the layer switches that off.
		single = None
		if layer.mandatory and layer.auto_single and completion._all_manual(directory, layer):
			single = single_leaf(company, layer)
		layers.append(
			{
				"layer": number,
				"mandatory": int(layer.mandatory),
				"targets": [
					{
						"group": group,
						"group_code": groups[group].group_code if group in groups else "",
						"group_title": groups[group].group_title if group in groups else "",
						"scope": target.scope,
					}
					for group, target in layer.targets.items()
				],
				"single_leaf": single,
				"default_leaf": layer.default_leaf,
			}
		)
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
				"Tafsili Leaf",
				filters={"name": ["in", candidates or [""]], "company": company, "disabled": 0},
				pluck="name",
				limit_page_length=3,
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
	table = (
		"Memorandum Ledger Entry" if frappe.db.get_value("Account", account, "is_memorandum") else "GL Entry"
	)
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
	places = [
		(doctype, [f"tafsili_{n}" for n in range(1, count + 1)])
		for doctype in (*settings.CUSTOM_COLUMN_DOCTYPES, *settings.OWN_COLUMN_DOCTYPES)
	]
	places += [
		(doctype, [f"{prefix}tafsili_{n}" for n in range(1, count + 1)])
		for doctype, headers in settings.HEADER_COLUMN_DOCTYPES.items()
		for prefix, _after, _caption in headers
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
	table = (
		"Memorandum Ledger Entry" if frappe.db.get_value("Account", account, "is_memorandum") else "GL Entry"
	)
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
