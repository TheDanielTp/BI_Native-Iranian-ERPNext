"""Excel import and export of Tafsili accounts by code (design 3.4).

One sheet, one row per Tafsili account: the group code, the account's own code (text: leading zeros are real), the title, a
disabled flag, and the masters it is connected to (``Customer:CUST-001; Supplier:SUP-9``). An import creates the accounts
that do not exist (an empty code takes the group's next number), updates the title, the flag and the connections of the ones
that do, and never deletes. ``dry_run`` shows what would happen, including the codes that would be given, and changes nothing.
"""

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.tafsili import connection, numbering, safety
from rahparvaz.tafsili.leaves import leaf_text
from rahparvaz.tafsili.text import normalize_digits, normalize_text

HEADERS = ["Group Code", "Leaf Code", "Title", "Disabled", "Connected Masters"]
SYNONYMS = {
	"group code": 0,
	"کد گروه": 0,
	"گروه": 0,
	"leaf code": 1,
	"code": 1,
	"کد": 1,
	"کد حساب": 1,
	"کد تفصیلی": 1,
	"title": 2,
	"عنوان": 2,
	"نام": 2,
	"disabled": 3,
	"غیرفعال": 3,
	"connected masters": 4,
	"masters": 4,
	"اصل‌های وصل‌شده": 4,
	"اصل ها": 4,
}


# --- Export ------------------------------------------------------------------------------------------------------------------


def export_rows(company, group=None):
	"""[header] + one row per Tafsili account of the company (or one group), in code order."""
	conditions, values = ["leaf.company = %(company)s"], {"company": company}
	if group:
		conditions.append("leaf.tafsili_group = %(group)s")
		values["group"] = group
	leaves = frappe.db.sql(
		f"""select leaf.name, grp.group_code, leaf.leaf_code, leaf.leaf_title, leaf.disabled
		from `tabTafsili Leaf` leaf inner join `tabTafsili Group` grp on grp.name = leaf.tafsili_group
		where {" and ".join(conditions)} order by grp.group_code, leaf.code_number""",  # nosec B608 - fixed text, values bound
		values,
		as_dict=True,
	)
	refs = {}
	for row in frappe.db.sql(
		"""select ref.parent, ref.reference_doctype, ref.reference_name from `tabTafsili Leaf Reference` ref
		inner join `tabTafsili Leaf` leaf on leaf.name = ref.parent where leaf.company = %s""",
		company,
	):
		refs.setdefault(row[0], []).append(f"{row[1]}:{row[2]}")
	return [HEADERS] + [
		[
			leaf.group_code,
			leaf.leaf_code,
			leaf.leaf_title,
			1 if leaf.disabled else 0,
			"; ".join(refs.get(leaf.name, [])),
		]
		for leaf in leaves
	]


# --- Import ------------------------------------------------------------------------------------------------------------------


def _text(value):
	"""A cell as text: a number from Excel is a whole number written without its zeros."""
	if value is None:
		return ""
	if isinstance(value, float) and value.is_integer():
		value = int(value)
	return normalize_digits(str(value)).strip()


def _columns(header):
	mapping = {}
	for index, name in enumerate(header or []):
		position = SYNONYMS.get(normalize_text(_text(name)))
		if position is not None and position not in mapping:
			mapping[position] = index
	missing = [HEADERS[position] for position in (0, 2) if position not in mapping]
	if missing:
		frappe.throw(_("The sheet needs the columns {0}.").format(", ".join(_(name) for name in missing)))
	return mapping


def import_leaves(company, rows, dry_run=True):
	"""Apply (or, with ``dry_run``, only show) the rows of a sheet. Returns the result of every row and totals."""
	frappe.has_permission("Tafsili Leaf", "create", throw=True)
	if not rows:
		frappe.throw(_("The sheet is empty."))
	mapping = _columns(rows[0])
	groups = {
		row.group_code: row
		for row in frappe.get_all(
			"Tafsili Group",
			filters={"company": company, "disabled": 0},
			fields=["name", "group_code", "code_mode", "code_width"],
			limit_page_length=0,
		)
	}
	results, savepoint = [], "tafsili_excel_import"
	frappe.db.savepoint(savepoint)
	try:
		for number, row in enumerate(rows[1:], start=2):
			cells = [
				row[mapping[position]] if position in mapping and mapping[position] < len(row) else None
				for position in range(5)
			]
			if not any(_text(cell) for cell in cells):
				continue
			outcome, error = safety.run_in_savepoint("excel_row", _import_row, company, groups, cells)
			results.append({"row": number, **(outcome or {"status": "error", "message": str(error)})})
	finally:
		if dry_run:
			frappe.db.rollback(save_point=savepoint)
		else:
			frappe.db.release_savepoint(savepoint)
	totals = {}
	for result in results:
		totals[result["status"]] = totals.get(result["status"], 0) + 1
	return {"dry_run": bool(dry_run), "rows": results, "totals": totals}


def _import_row(company, groups, cells):
	group_code, leaf_code_cell, title, disabled, masters = cells
	group = groups.get(_text(group_code))
	if not group:
		frappe.throw(
			_("Group {0} does not exist in this company (or is disabled).").format(_text(group_code))
		)
	typed = _text(leaf_code_cell)
	title = _text(title)
	if typed and not typed.isdigit():
		frappe.throw(_("The code {0} must contain digits only.").format(typed))
	if typed and isinstance(leaf_code_cell, (int, float)) and cint(group.code_width):
		typed = numbering.format_code(
			int(typed), group.code_width
		)  # Excel dropped the zeros: restore the group's width
	existing = None
	if typed:
		existing = frappe.db.get_value(
			"Tafsili Leaf", {"tafsili_group": group.name, "code_number": numbering.to_number(typed)}, "name"
		)
	status = "unchanged"
	if existing:
		leaf = frappe.get_doc("Tafsili Leaf", existing)
	else:
		if not title:
			frappe.throw(_("A new Tafsili account needs a title."))
		leaf = frappe.get_doc(
			{"doctype": "Tafsili Leaf", "company": company, "tafsili_group": group.name, "leaf_title": title}
		)
		if typed:
			leaf.leaf_code = typed
		status = "created"
	changed = []
	if existing and title and leaf.leaf_title != title:
		leaf.leaf_title = title
		changed.append("title")
	flag = _text(disabled).lower()
	if flag:
		wanted = 1 if flag in ("1", "yes", "true", "بله", "بلی") else 0
		if cint(leaf.disabled) != wanted:
			leaf.disabled = wanted
			changed.append("disabled")
	existing_refs = {(row.reference_doctype, row.reference_name) for row in leaf.get("references") or []}
	for token in [part.strip() for part in _text(masters).replace("\n", ";").split(";") if part.strip()]:
		doctype, _colon, name = token.partition(":")
		doctype, name = doctype.strip(), name.strip()
		if not name or not frappe.db.exists("DocType", doctype) or not frappe.db.exists(doctype, name):
			frappe.throw(_("The master {0} does not exist.").format(token))
		if (doctype, name) not in existing_refs:
			other = frappe.db.get_value(
				"Tafsili Leaf Reference",
				{
					"tafsili_group": group.name,
					"reference_doctype": doctype,
					"reference_name": name,
					"parenttype": "Tafsili Leaf",
				},
				"parent",
			)
			if other and other != leaf.name:
				frappe.throw(
					_("{0} is already connected to Tafsili account {1} in this group.").format(
						token, leaf_text(other)
					)
				)
			leaf.append("references", {"reference_doctype": doctype, "reference_name": name})
			changed.append(token)
	if status == "created" or changed:
		leaf.save() if existing else leaf.insert()
		status = "created" if status == "created" else "updated"
	return {
		"status": status,
		"code": f"{group.group_code}/{leaf.leaf_code}",
		"title": leaf.leaf_title,
		"changed": ", ".join(changed),
	}
