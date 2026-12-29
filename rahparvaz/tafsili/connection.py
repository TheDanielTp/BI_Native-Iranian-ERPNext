"""Connecting masters (customers, suppliers, cost centers ...) and Tafsili accounts, in both directions (design 3).

The company decides what is connected. Nothing here creates a leaf or a master by itself: every function is an answer to
an explicit choice (a dialog, a bulk run), or a hook that keeps an existing connection consistent (title, rename, merge,
delete). A leaf belongs to a group; a group lists the master doctypes it connects; one master has at most one leaf per
group and a leaf may be shared by several masters (a customer who is also a supplier).
"""

import difflib

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili import registry, safety
from rahparvaz.tafsili.leaves import leaf_text
from rahparvaz.tafsili.text import normalize_text

NONE, NEW, EXISTING = "none", "new", "existing"
RECIPE_TYPES = {
	"Customer": ("customer_name", "customer_type"),
	"Supplier": ("supplier_name", "supplier_type"),
}


# --- What a master is -------------------------------------------------------------------------------------------


def master_title(doctype, name):
	"""The title a Tafsili account takes from a master (its title field, else its name)."""
	field = registry.master_info(doctype)["title_field"]
	return (name if field == "name" else frappe.db.get_value(doctype, name, field)) or name


def master_company(doctype, name):
	"""The company a master belongs to, or None for a global one (a customer)."""
	info = registry.master_info(doctype)
	field = info["company_field"]
	if field and frappe.get_meta(doctype).has_field(field):
		return frappe.db.get_value(doctype, name, field)
	return None


def is_eligible(doctype, name):
	"""Whether the record can be posted to at all (a group cost center cannot)."""
	info = registry.master_info(doctype)
	meta = frappe.get_meta(doctype)
	return all(
		cint(frappe.db.get_value(doctype, name, field)) == wanted
		for field, wanted in info["eligible"].items()
		if meta.has_field(field)
	)


def connectable_groups(company, doctype):
	"""The company's enabled groups that connect ``doctype``, the default one first."""
	groups = frappe.db.sql(
		"""select grp.name, grp.group_code, grp.group_title, grp.tafsili_type, master.default_for_company
		from `tabTafsili Group` grp inner join `tabTafsili Group Master` master on master.parent = grp.name
		where grp.company = %s and grp.disabled = 0 and master.master_doctype = %s
		order by master.default_for_company desc, grp.group_code""",
		(company, doctype),
		as_dict=True,
	)
	for group in groups:
		group["default"] = cint(group.pop("default_for_company"))
	return groups


def connections(doctype, name):
	"""[{group, company, leaf, code, title}] every leaf the master is connected to."""
	return frappe.db.sql(
		"""select ref.tafsili_group as `group`, leaf.company, leaf.name as leaf,
			concat(grp.group_code, '/', leaf.leaf_code) as code, leaf.leaf_title as title
		from `tabTafsili Leaf Reference` ref
		inner join `tabTafsili Leaf` leaf on leaf.name = ref.parent
		inner join `tabTafsili Group` grp on grp.name = leaf.tafsili_group
		where ref.reference_doctype = %s and ref.reference_name = %s order by grp.group_code""",
		(doctype, name),
		as_dict=True,
	)


def companies_for(doctype, name):
	"""The companies where this master can be connected: they have an enabled group that connects its doctype.

	A global master (a customer) is connectable in every such company; a per-company one only in its own.
	"""
	rows = [
		row[0]
		for row in frappe.db.sql(
			"""select distinct grp.company from `tabTafsili Group` grp
			inner join `tabTafsili Group Master` master on master.parent = grp.name
			where grp.disabled = 0 and master.master_doctype = %s order by grp.company""",
			doctype,
		)
	]
	own = master_company(doctype, name)
	return [company for company in rows if not own or company == own]


# --- Master to leaf ---------------------------------------------------------------------------------------------


def targets(doctype, name):
	"""What the dialog after a new master shows: one block per company that has a group to connect it to."""
	blocks = []
	if not is_eligible(doctype, name):
		return blocks
	can_create = bool(frappe.has_permission("Tafsili Leaf", "create"))
	for company in companies_for(doctype, name):
		if not frappe.has_permission("Company", "read", company):
			continue
		groups = connectable_groups(company, doctype)
		current = [row for row in connections(doctype, name) if row.company == company]
		blocks.append(
			{
				"company": company,
				"groups": groups,
				"default_group": next((group.name for group in groups if group["default"]), None),
				"connected": current,
				"can_create": can_create,
				"skipped": bool(
					frappe.db.exists(
						"Tafsili Connection Skip",
						{
							"company": company,
							"master_doctype": doctype,
							"master_name": name,
							"user": frappe.session.user,
						},
					)
				),
			}
		)
	return blocks


def similar_leaves(company, doctype, name, title=None, limit=8):
	"""Leaves of the groups that connect ``doctype`` whose title looks like the master's, best first.

	Each says which masters of the same doctype it is connected to, so a leaf that already belongs to another master
	can be offered with the question "the same person?" (a re-hired employee is a new record for the same person).
	"""
	title = title or master_title(doctype, name)
	key = normalize_text(title)
	groups = [group.name for group in connectable_groups(company, doctype)]
	if not key or not groups:
		return []
	tokens = [token for token in key.split(" ") if len(token) >= 2] or [key]
	conditions, values = [], {"groups": tuple(groups), "company": company}
	for index, token in enumerate(tokens[:4]):
		conditions.append(f"leaf.title_key like %(token_{index})s")
		values[f"token_{index}"] = f"%{token}%"
	candidates = frappe.db.sql(
		f"""select leaf.name, leaf.leaf_title, leaf.title_key, concat(grp.group_code, '/', leaf.leaf_code) as code, leaf.tafsili_group
		from `tabTafsili Leaf` leaf inner join `tabTafsili Group` grp on grp.name = leaf.tafsili_group
		where leaf.company = %(company)s and leaf.tafsili_group in %(groups)s and leaf.disabled = 0
			and ({" or ".join(conditions)}) limit 300""",  # nosec B608 - fixed text, values bound
		values,
		as_dict=True,
	)
	found = []
	for leaf in candidates:
		refs = frappe.get_all(
			"Tafsili Leaf Reference",
			filters={"parent": leaf.name, "parenttype": "Tafsili Leaf"},
			fields=["reference_doctype", "reference_name"],
			limit_page_length=0,
		)
		if (doctype, name) in {(ref.reference_doctype, ref.reference_name) for ref in refs}:
			continue
		score = difflib.SequenceMatcher(None, key, leaf.title_key).ratio()
		if leaf.title_key == key:
			score = 2.0
		found.append(
			{
				"leaf": leaf.name,
				"code": leaf.code,
				"title": leaf.leaf_title,
				"group": leaf.tafsili_group,
				"score": round(score, 3),
				"connected_to": [
					(ref.reference_doctype, ref.reference_name)
					for ref in refs
					if ref.reference_doctype == doctype
				],
			}
		)
	return sorted(found, key=lambda row: -row["score"])[:limit]


def create_leaf(group, title, doctype, name):
	"""A new Tafsili account in ``group`` for the master, its code allocated by the group's numbering."""
	company = frappe.db.get_value("Tafsili Group", group, "company")
	leaf = frappe.get_doc(
		{
			"doctype": "Tafsili Leaf",
			"company": company,
			"tafsili_group": group,
			"leaf_title": title,
			"references": [{"reference_doctype": doctype, "reference_name": name}],
		}
	)
	leaf.insert()
	return leaf.name


def link_leaf(leaf, doctype, name, confirmed=False):
	"""Connect the master to an existing leaf. Returns None, or the question to ask when the leaf is another master's."""
	doc = frappe.get_doc("Tafsili Leaf", leaf)
	for row in doc.get("references") or []:
		if (row.reference_doctype, row.reference_name) == (doctype, name):
			return None
	others = [row.reference_name for row in doc.get("references") or [] if row.reference_doctype == doctype]
	if others and not confirmed:
		return _("{0} belongs to {1} {2}: the same person?").format(
			doc.leaf_title, _(doctype), ", ".join(others)
		)
	doc.append("references", {"reference_doctype": doctype, "reference_name": name})
	doc.save()
	return None


def apply_connection(doctype, name, choices):
	"""Carry out the choices of the dialog: [{company, action (none|new|existing), group, leaf, title, confirmed}].

	Returns {company: {"leaf": ..., "status": ...}}. A company whose choice needs a confirmation is not changed and
	answers ``{"status": "confirm", "message": ...}``; nothing else is half-done.
	"""
	allowed = set(companies_for(doctype, name))
	result = {}
	for choice in choices or []:
		company, action = choice.get("company"), choice.get("action")
		if company not in allowed:
			frappe.throw(_("{0} cannot be connected in company {1}.").format(_(doctype), company))
		frappe.has_permission("Company", "read", company, throw=True)
		if action == NONE:
			if not frappe.db.exists(
				"Tafsili Connection Skip",
				{
					"company": company,
					"master_doctype": doctype,
					"master_name": name,
					"user": frappe.session.user,
				},
			):
				frappe.get_doc(
					{
						"doctype": "Tafsili Connection Skip",
						"company": company,
						"master_doctype": doctype,
						"master_name": name,
					}
				).insert()
			result[company] = {"status": "none"}
		elif action == NEW:
			group = choice.get("group")
			_check_group(group, company, doctype)
			existing = frappe.db.get_value(
				"Tafsili Leaf Reference",
				{"tafsili_group": group, "reference_doctype": doctype, "reference_name": name},
				"parent",
			)
			if existing:
				frappe.throw(
					_("{0} {1} is already connected to Tafsili account {2} in this group.").format(
						_(doctype), name, leaf_text(existing)
					)
				)
			frappe.has_permission("Tafsili Leaf", "create", throw=True)
			leaf = create_leaf(group, choice.get("title") or master_title(doctype, name), doctype, name)
			result[company] = {"status": "created", "leaf": leaf}
		elif action == EXISTING:
			leaf = choice.get("leaf")
			_check_group(frappe.db.get_value("Tafsili Leaf", leaf, "tafsili_group"), company, doctype)
			question = link_leaf(leaf, doctype, name, cint(choice.get("confirmed")))
			result[company] = (
				{"status": "confirm", "message": question, "leaf": leaf}
				if question
				else {"status": "linked", "leaf": leaf}
			)
		else:
			frappe.throw(_("Unknown choice {0}.").format(action))
	return result


def _check_group(group, company, doctype):
	row = (
		frappe.db.get_value("Tafsili Group", group, ["company", "disabled"], as_dict=True) if group else None
	)
	if not row or row.company != company or row.disabled:
		frappe.throw(_("Choose an enabled Tafsili group of company {0}.").format(company))
	if not frappe.db.exists("Tafsili Group Master", {"parent": group, "master_doctype": doctype}):
		frappe.throw(_("Group {0} is not set up for {1} records.").format(group, _(doctype)))


def disconnect(doctype, name, group):
	"""Remove the connection of a master in a group (the leaf stays; postings keep their values)."""
	leaf = frappe.db.get_value(
		"Tafsili Leaf Reference",
		{"tafsili_group": group, "reference_doctype": doctype, "reference_name": name},
		"parent",
	)
	if not leaf:
		return None
	doc = frappe.get_doc("Tafsili Leaf", leaf)
	doc.set(
		"references",
		[row for row in doc.references if (row.reference_doctype, row.reference_name) != (doctype, name)],
	)
	doc.save()
	return leaf


# --- Leaf to master ---------------------------------------------------------------------------------------------


def master_options(leaf):
	"""The master doctypes the leaf's group connects (what the dialog after a new leaf offers)."""
	group = frappe.db.get_value("Tafsili Leaf", leaf, "tafsili_group")
	return [
		row.master_doctype
		for row in frappe.get_all(
			"Tafsili Group Master",
			filters={"parent": group, "voucher_behavior": ["!=", "Off"]},
			fields=["master_doctype"],
			order_by="idx",
			limit_page_length=0,
		)
	]


def master_values(doctype, title, company, customer_type=None):
	"""The fields a master gets from a leaf's title (and company), before anything else is asked. It also gets what makes
	it connectable, or the leaf could not be linked to it."""
	info = registry.master_info(doctype)
	values = {
		field: value for field, value in info["eligible"].items() if not isinstance(value, (list, tuple))
	}
	values[info["title_field"]] = title
	if info["company_field"]:
		values[info["company_field"]] = company
	if doctype in RECIPE_TYPES and customer_type:
		values[RECIPE_TYPES[doctype][1]] = customer_type
	if doctype == "Employee":
		values["first_name"] = title
	for field, find in (info.get("prefill") or {}).items():
		values[field] = find(company)
	return values


def create_master(leaf, doctype, customer_type=None):
	"""Make the master for a leaf at once when nothing more than its title is needed, else say which form to open.

	``{"status": "created", "name"}`` (linked to the leaf), or ``{"status": "needs_form", "values", "missing",
	"message"}``: the master's own form opens prefilled, linked to the leaf when it is saved.
	"""
	doc = frappe.get_doc("Tafsili Leaf", leaf)
	if doctype not in master_options(leaf):
		frappe.throw(_("Group {0} is not set up for {1} records.").format(doc.tafsili_group, _(doctype)))
	if not frappe.has_permission(doctype, "create"):
		# Its own form would not open for this person either.
		frappe.throw(
			_("You do not have permission to create {0} records.").format(_(doctype)), frappe.PermissionError
		)
	values = master_values(doctype, doc.leaf_title, doc.company, customer_type)
	master = frappe.new_doc(doctype)
	master.update(values)
	empty = [
		field.fieldname for field in master.meta.get("fields", {"reqd": 1}) if not master.get(field.fieldname)
	]

	def insert():
		try:
			return master.insert()
		except TypeError as error:
			# A master may build its name on a mandatory field before Frappe checks that it is there (Bank Account does).
			if not empty:
				raise
			raise frappe.MandatoryError(f"{doctype}: {', '.join(empty)}") from error

	made, error = safety.run_in_savepoint("create_master", insert)
	if error is None:
		doc.append("references", {"reference_doctype": doctype, "reference_name": made.name})
		doc.save()
		return {"status": "created", "name": made.name}
	# Whatever the master refused (a missing mandatory field, a parent to choose): its own form is the place to answer.
	# Frappe's own check names the empty fields; a master may also say it in a sentence (Asset does), which is shown as it is.
	names = str(error).split(": ")[-1].split(", ") if isinstance(error, frappe.MandatoryError) else []
	fields = [field for field in map(master.meta.get_field, names) if field]
	message = str(error)
	if fields:
		message = _("Needs the master's own form for: {0}").format(
			", ".join(_(field.label, context=doctype) for field in fields)
		)
	return {
		"status": "needs_form",
		"values": values,
		"missing": [field.fieldname for field in fields],
		"message": message,
	}


def link_master(leaf, doctype, name):
	"""Connect an existing master to a leaf (a master already connected to another leaf of the group is refused)."""
	group = frappe.db.get_value("Tafsili Leaf", leaf, "tafsili_group")
	other = frappe.db.get_value(
		"Tafsili Leaf Reference",
		{"tafsili_group": group, "reference_doctype": doctype, "reference_name": name},
		"parent",
	)
	if other and other != leaf:
		frappe.throw(
			_("{0} {1} is already connected to Tafsili account {2} in this group.").format(
				_(doctype), name, leaf_text(other)
			)
		)
	return link_leaf(leaf, doctype, name, confirmed=True)


# --- Lifecycle: hooks on the masters ------------------------------------------------------------------------------

# The doctypes whose records leaves follow: the registry's, every doctype a group connects, every doctype a leaf still
# references. The lifecycle hooks are registered for every doctype ("*") and act only for these, so a master a company
# connects that the registry does not list (a Branch, say) keeps its leaves in step too.
MASTER_DOCTYPES_KEY = "rahparvaz_tafsili_master_doctypes"


def master_doctypes():
	return frappe.cache.get_value(MASTER_DOCTYPES_KEY, generator=_master_doctypes)


def _master_doctypes():
	masters = set(registry.known_masters())
	for doctype, field in (
		("Tafsili Group Master", "master_doctype"),
		("Tafsili Leaf Reference", "reference_doctype"),
	):
		if frappe.db.table_exists(doctype):  # not yet while the app is being installed
			masters.update(frappe.get_all(doctype, pluck=field, distinct=True))
	return sorted(masters)


def clear_master_doctypes(doc=None, method=None):
	"""Tafsili Group and Tafsili Leaf ``on_update`` / ``on_trash``: the connected doctypes may have changed."""
	frappe.cache.delete_value(MASTER_DOCTYPES_KEY)


def boot_session(bootinfo):
	"""The desk's list of masters (the connect dialog, the "Tafsili account" button, the list filter)."""
	bootinfo.rahparvaz_tafsili_masters = master_doctypes()


def on_any_update(doc, method=None):
	if doc.doctype in master_doctypes():
		master_on_update(doc, method)


def on_any_before_rename(doc, method=None, old=None, new=None, merge=False):
	if doc.doctype in master_doctypes():
		master_before_rename(doc, method, old, new, merge)


def on_any_after_rename(doc, method=None, old=None, new=None, merge=False):
	if doc.doctype in master_doctypes():
		master_after_rename(doc, method, old, new, merge)


def on_any_trash(doc, method=None):
	if doc.doctype in master_doctypes():
		master_on_trash(doc, method)


def master_on_update(doc, method=None):
	"""A master's title changed: the leaves that follow it change too (only a leaf with exactly one master)."""
	info = registry.master_info(doc.doctype)
	field = info["title_field"]
	if field == "name" or not doc.has_value_changed(field):
		return
	refs = frappe.get_all(
		"Tafsili Leaf Reference",
		filters={"reference_doctype": doc.doctype, "reference_name": doc.name},
		fields=["parent", "tafsili_group"],
		limit_page_length=0,
	)
	for ref in refs:
		_retitle(ref.parent, ref.tafsili_group, doc.doctype, doc.get(field))


def _retitle(leaf, group, doctype, title):
	follows = frappe.db.get_value(
		"Tafsili Group Master", {"parent": group, "master_doctype": doctype}, "title_follows"
	)
	count = frappe.db.count("Tafsili Leaf Reference", {"parent": leaf, "parenttype": "Tafsili Leaf"})
	if (
		not cint(follows)
		or count != 1
		or not title
		or frappe.db.get_value("Tafsili Leaf", leaf, "leaf_title") == title
	):
		return

	def change():
		doc = frappe.get_doc("Tafsili Leaf", leaf)
		doc.leaf_title = title
		doc.flags.ignore_permissions = True
		doc.save()

	safety.run_in_savepoint(
		"retitle", change
	)  # a title that cannot be followed must not stop the master's own save


def master_before_rename(doc, method=None, old=None, new=None, merge=False):
	"""Merging two masters: refused when both have a different leaf in one group; a shared leaf loses its duplicate."""
	if not merge or not new or old == new:
		return
	for ref in frappe.get_all(
		"Tafsili Leaf Reference",
		filters={"reference_doctype": doc.doctype, "reference_name": old},
		fields=["name", "parent", "tafsili_group"],
		limit_page_length=0,
	):
		survivor = frappe.db.get_value(
			"Tafsili Leaf Reference",
			{"reference_doctype": doc.doctype, "reference_name": new, "tafsili_group": ref.tafsili_group},
			["name", "parent"],
			as_dict=True,
		)
		if not survivor:
			continue  # the connection simply moves to the surviving master
		if survivor.parent != ref.parent:
			frappe.throw(
				_(
					"{0} and {1} cannot be merged: they have different Tafsili accounts ({2} and {3}) in group {4}. Merge the Tafsili accounts first."
				).format(
					old,
					new,
					leaf_text(ref.parent),
					leaf_text(survivor.parent),
					frappe.db.get_value("Tafsili Group", ref.tafsili_group, "group_title"),
				)
			)
		frappe.db.delete("Tafsili Leaf Reference", {"name": ref.name})  # the same leaf twice: keep one


def master_after_rename(doc, method=None, old=None, new=None, merge=False):
	"""A master named by its title changed its name: the leaf follows."""
	info = registry.master_info(doc.doctype)
	field = info["title_field"]
	if field == "name":
		title = new
	else:
		title = frappe.db.get_value(doc.doctype, new, field)
	for ref in frappe.get_all(
		"Tafsili Leaf Reference",
		filters={"reference_doctype": doc.doctype, "reference_name": new},
		fields=["parent", "tafsili_group"],
		limit_page_length=0,
	):
		_retitle(ref.parent, ref.tafsili_group, doc.doctype, title)


def master_on_trash(doc, method=None):
	"""A master is deleted: its connections go, the leaf stays (listed by the health check as a leaf with no master)."""
	frappe.db.delete("Tafsili Leaf Reference", {"reference_doctype": doc.doctype, "reference_name": doc.name})
	frappe.db.delete("Tafsili Connection Skip", {"master_doctype": doc.doctype, "master_name": doc.name})
