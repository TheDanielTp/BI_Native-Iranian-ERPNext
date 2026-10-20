"""Server calls of the Tafsili screens: the entry columns and the account layer editor."""

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili import layers as rules


def _readable_account(account):
	if not frappe.db.exists("Account", account):
		frappe.throw(_("Account not found."))
	frappe.get_doc("Account", account).check_permission("read")


@frappe.whitelist()
def get_account_layers(account):
	"""The layers of an account, with the groups they take and the leaf a layer fills by itself.

	One call per account; the entry screens keep the answer.
	"""
	_readable_account(account)
	return rules.describe(account)


@frappe.whitelist()
def get_company_layers(company):
	"""How many layers any ledger account of the company defines: the columns a voucher shows."""
	from rahparvaz.tafsili.reporting import get_max_layers

	frappe.get_doc("Company", company).check_permission("read")
	return get_max_layers(company)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_allowed_leaves(doctype, txt, searchfield, start, page_len, filters):
	"""Link search for a posting row's ``tafsili_<n>`` column: the leaves layer n of the account takes."""
	filters = frappe.parse_json(filters) or {}
	account, layer = filters.get("account"), cint(filters.get("layer"))
	if not account or not layer:
		return []
	_readable_account(account)
	return rules.search_leaves(account, layer, txt, start, page_len)


@frappe.whitelist()
def resolve_leaf(text, filters):
	"""The Tafsili account a typed text stands for in a cell (see layers.resolve_leaf)."""
	filters = frappe.parse_json(filters) or {}
	account, layer = filters.get("account"), cint(filters.get("layer"))
	if not account or not layer or not text:
		return None
	_readable_account(account)
	return rules.resolve_leaf(account, layer, text)


# --- The account editor ---------------------------------------------------------------------

@frappe.whitelist()
def get_editor_groups(company):
	"""The company's enabled Tafsili groups, with their leaf counts, for the layer editor."""
	frappe.get_doc("Company", company).check_permission("read")
	groups = frappe.db.sql(
		"""select grp.name, grp.group_code, grp.group_title, grp.tafsili_type, count(leaf.name) as leaf_count
		from `tabTafsili Group` grp
		left join `tabTafsili Leaf` leaf on leaf.tafsili_group = grp.name and leaf.disabled = 0
		where grp.company = %s and grp.disabled = 0
		group by grp.name order by grp.group_code""",
		company, as_dict=True,
	)
	# A manual group has no master row, or only Off ones: the layer option "fill the only possible leaf" is for those.
	behaviours = {}
	for row in frappe.get_all(
		"Tafsili Group Master", filters={"parent": ["in", [group.name for group in groups] or [""]]},
		fields=["parent", "voucher_behavior"], limit_page_length=0,
	):
		behaviours.setdefault(row.parent, []).append(row.voucher_behavior)
	for group in groups:
		group["manual"] = int(all(behaviour == "Off" for behaviour in behaviours.get(group.name, [])))
	return groups


@frappe.whitelist()
def search_group_leaves(company, group, txt="", start=0, page_len=50, selected=None):
	"""Leaves of a group for the editor's checklist, with the total number that match."""
	frappe.get_doc("Company", company).check_permission("read")
	conditions, values = ["leaf.company = %(company)s", "leaf.tafsili_group = %(group)s", "leaf.disabled = 0"], {
		"company": company, "group": group,
	}
	if txt:
		conditions.append("(leaf.leaf_code like %(like)s or leaf.leaf_title like %(like)s)")
		values["like"] = f"%{txt}%"
	where = " and ".join(conditions)
	total = frappe.db.sql(f"select count(*) from `tabTafsili Leaf` leaf where {where}", values)[0][0]  # nosec B608
	values.update(start=cint(start), page_len=min(cint(page_len) or 50, 500))
	rows = frappe.db.sql(
		f"""select leaf.name, leaf.leaf_code, leaf.leaf_title from `tabTafsili Leaf` leaf where {where}
		order by cast(leaf.leaf_code as unsigned), leaf.leaf_code limit %(start)s, %(page_len)s""",  # nosec B608
		values, as_dict=True,
	)
	return {"total": total, "rows": rows}


@frappe.whitelist()
def match_group_leaves(company, group, txt=""):
	"""Every leaf name of the group that matches the text: the editor's "select all matching"."""
	frappe.get_doc("Company", company).check_permission("read")
	filters = {"company": company, "tafsili_group": group, "disabled": 0}
	or_filters = None
	if txt:
		or_filters = {"leaf_code": ["like", f"%{txt}%"], "leaf_title": ["like", f"%{txt}%"]}
	return frappe.get_all("Tafsili Leaf", filters=filters, or_filters=or_filters, pluck="name", limit_page_length=0)


@frappe.whitelist()
def get_leaf_labels(leaves):
	"""{leaf: "group/leaf - title"} for the editor's default-leaf display."""
	from rahparvaz.tafsili.leaves import leaf_labels

	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	names = frappe.parse_json(leaves) or []
	return {name: f"{label.code} - {label.title}" for name, label in leaf_labels(names).items()}


@frappe.whitelist()
def complete_row(company, account, values=None, context=None, auto=0, posting_date=None):
	"""Completion of one voucher row for the entry screens (design 4.2).

	A convenience: the cell shows what saving would store. The server completes again when the voucher is saved,
	so nothing here is trusted. ``bits`` is the new automatic marker of the row.
	"""
	from rahparvaz.tafsili import completion

	_readable_account(account)
	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	values = {cint(layer): leaf for layer, leaf in (frappe.parse_json(values) or {}).items() if leaf}
	context = dict(frappe.parse_json(context) or {})
	if context.get("cost_center") and completion.has_active_allocation(company, posting_date or frappe.utils.nowdate(), context["cost_center"]):
		context["will_split"] = True
	result = completion.complete_row(company, account, values, context, completion.STAGE_A, cint(auto))
	return {
		"values": result.values,
		"bits": completion.auto_bits(result.filled),
		"deferred": result.deferred,
		"problem": result.problem.message if result.problem else None,
	}
