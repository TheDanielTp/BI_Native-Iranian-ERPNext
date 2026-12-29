"""Display of Tafsili accounts. A code is shown as group code / leaf code and never stored."""

import frappe


def display_code(group_code, leaf_code):
	return f"{group_code}/{leaf_code}"


def leaf_labels(names):
	"""{leaf name: frappe._dict(code, title, group, group_code, leaf_code)} for the given leaves."""
	names = [name for name in dict.fromkeys(names or []) if name]
	labels = {}
	for start in range(0, len(names), 500):
		for row in frappe.db.sql(
			"""select leaf.name, leaf.leaf_code, leaf.leaf_title, leaf.tafsili_group as `group`, grp.group_code
			from `tabTafsili Leaf` leaf inner join `tabTafsili Group` grp on grp.name = leaf.tafsili_group
			where leaf.name in %s""",
			(tuple(names[start : start + 500]),),
			as_dict=True,
		):
			labels[row.name] = frappe._dict(
				row,
				code=display_code(row.group_code, row.leaf_code),
				title=row.leaf_title,
			)
	return labels


def leaf_texts(names):
	"""{leaf name: "group/leaf - title"}, how a message names Tafsili accounts: many have a random name nobody knows.
	A name without an account stays as it is."""
	names = {name for name in names if name}
	labels = leaf_labels(names)
	return {name: f"{labels[name].code} - {labels[name].title}" if name in labels else name for name in names}


def leaf_text(name):
	return leaf_texts([name]).get(name, name)


# SQL fragments for reports that join the leaf and group tables themselves.
CODE_SQL = "concat(grp.group_code, '/', leaf.leaf_code)"
ORDER_SQL = "grp.group_code, leaf.code_number"
