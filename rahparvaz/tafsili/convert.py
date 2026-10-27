"""Build an Account's layer, target and leaf tables from rule rows.

A rule row is (layer, mandatory, entire group or one specific leaf, group): the way the Nosa XML
and Behandish sources and the test fixtures say which Tafsili an account takes (the one-time
move from the old flat rules used the same shape). Rows of one layer are alternatives. A group
allowed as a whole becomes a target of scope *All Leaves*; a group allowed through specific
leaves becomes *Only Selected* with those leaves listed.
"""

from rahparvaz.tafsili import layers as rules


def rules_to_tables(rows):
	"""(layers, targets, leaves) as lists of row dicts for the three Account child tables."""
	mandatory = {}
	targets = {}
	for row in rows:
		number = int(row.get("layer_number") or 0)
		mandatory[number] = max(mandatory.get(number, 0), int(row.get("mandatory") or 0))
		target = targets.setdefault((number, row.get("tafsili_group")), {"entire": False, "leaves": []})
		if (row.get("restriction_type") or "Entire Group") == "Entire Group":
			target["entire"] = True
		elif row.get("tafsili_leaf") and row["tafsili_leaf"] not in target["leaves"]:
			target["leaves"].append(row["tafsili_leaf"])
	layer_rows = [{"layer_number": number, "mandatory": flag} for number, flag in sorted(mandatory.items())]
	target_rows, leaf_rows = [], []
	for (number, group), target in sorted(targets.items(), key=lambda item: (item[0][0], str(item[0][1]))):
		scope = rules.ALL if target["entire"] else rules.ONLY
		target_rows.append({"layer_number": number, "tafsili_group": group, "leaf_scope": scope})
		if scope == rules.ONLY:
			leaf_rows.extend(
				{"layer_number": number, "tafsili_group": group, "tafsili_leaf": leaf}
				for leaf in target["leaves"]
			)
	return layer_rows, target_rows, leaf_rows


def set_account_layers(account, rows):
	"""Replace the layer tables of an Account document with the converted old-style ``rows``."""
	layer_rows, target_rows, leaf_rows = rules_to_tables(rows)
	account.set("tafsili_layers", layer_rows)
	account.set("tafsili_targets", target_rows)
	account.set("tafsili_leaves", leaf_rows)
