"""Give the labels of a shipped sidebar back their translatable names.

Frappe translates sidebar labels when it builds the desk. A sidebar edited in a Persian desk is saved with the Persian of
that day as the label itself, so later wording («صورتحساب فروش» for «فاکتور فروش») never reaches it. This patch puts the
app's own label back on every such item of a standard sidebar. An item that was added takes the name of what it opens.
The items, their order and every other setting stay as they are, and labels in Latin script are not touched.
"""

import json
import re
from pathlib import Path

import frappe

PERSIAN = re.compile("[؀-ۿ]")


def execute():
	if not frappe.db.table_exists("Sidebar"):
		return  # a Frappe version that keeps its sidebars elsewhere
	for sidebar in frappe.get_all("Sidebar", filters={"standard": 1}, fields=["name", "module"]):
		items = frappe.get_all(
			"Sidebar Item",
			filters={"parent": sidebar.name, "parenttype": "Sidebar"},
			fields=["name", "type", "label", "link_type", "link_to", "url"],
			order_by="idx",
		)
		if not any(PERSIAN.search(item.label or "") for item in items):
			continue
		for name, label in translatable_labels(items, shipped_items(sidebar)).items():
			frappe.db.set_value("Sidebar Item", name, "label", label, update_modified=False)


def shipped_items(sidebar):
	folder = frappe.scrub(sidebar.name)
	path = Path(frappe.get_module_path(sidebar.module, "sidebar", folder, f"{folder}.json"))
	return json.loads(path.read_text(encoding="utf-8")).get("items") or [] if path.exists() else []


def translatable_labels(items, shipped):
	"""``{item name: label}`` for the items whose label is Persian."""
	labels = {target(row): row["label"] for row in shipped if target(row)}
	sections = {target(row): section for section, rows in by_section(shipped) for row in rows}
	restored = {}
	for section, rows in by_section(items):
		if section and PERSIAN.search(section["label"] or ""):
			# A section opens nothing; it is the shipped section that most of its links come from.
			homes = [sections[target(row)]["label"] for row in rows if sections.get(target(row))]
			if homes:
				restored[section["name"]] = max(homes, key=homes.count)
		for row in rows:
			if PERSIAN.search(row["label"] or "") and target(row):
				label = labels.get(target(row)) or row.get("link_to")
				if label:
					restored[row["name"]] = label
	return restored


def target(row):
	"""What a link opens; None for sections and spacers."""
	if row.get("type") != "Link":
		return None
	return row.get("link_type"), row.get("link_to") or row.get("url")


def by_section(rows):
	groups = [(None, [])]
	for row in rows:
		if row.get("type") == "Section Break":
			groups.append((row, []))
		else:
			groups[-1][1].append(row)
	return groups
