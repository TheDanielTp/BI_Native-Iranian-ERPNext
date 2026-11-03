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
	frappe.has_permission("Tafsili Group", "read", throw=True)
	groups = frappe.db.sql(
		"""select grp.name, grp.group_code, grp.group_title, grp.tafsili_type, count(leaf.name) as leaf_count
		from `tabTafsili Group` grp
		left join `tabTafsili Leaf` leaf on leaf.tafsili_group = grp.name and leaf.disabled = 0
		where grp.company = %s and grp.disabled = 0
		group by grp.name order by grp.group_code""",
		company,
		as_dict=True,
	)
	# A manual group has no master row, or only Off ones: the layer option "fill the only possible leaf" is for those.
	behaviours = {}
	for row in frappe.get_all(
		"Tafsili Group Master",
		filters={"parent": ["in", [group.name for group in groups] or [""]]},
		fields=["parent", "voucher_behavior"],
		limit_page_length=0,
	):
		behaviours.setdefault(row.parent, []).append(row.voucher_behavior)
	for group in groups:
		group["manual"] = int(all(behaviour == "Off" for behaviour in behaviours.get(group.name, [])))
	return groups


@frappe.whitelist()
def search_group_leaves(company, group, txt="", start=0, page_len=50, selected=None):
	"""Leaves of a group for the editor's checklist, with the total number that match."""
	frappe.get_doc("Company", company).check_permission("read")
	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	conditions, values = (
		["leaf.company = %(company)s", "leaf.tafsili_group = %(group)s", "leaf.disabled = 0"],
		{
			"company": company,
			"group": group,
		},
	)
	if txt:
		conditions.append("(leaf.leaf_code like %(like)s or leaf.leaf_title like %(like)s)")
		values["like"] = f"%{txt}%"
	where = " and ".join(conditions)
	total = frappe.db.sql(f"select count(*) from `tabTafsili Leaf` leaf where {where}", values)[0][0]  # nosec B608
	values.update(start=cint(start), page_len=min(cint(page_len) or 50, 500))
	rows = frappe.db.sql(
		f"""select leaf.name, leaf.leaf_code, leaf.leaf_title from `tabTafsili Leaf` leaf where {where}
		order by leaf.code_number limit %(start)s, %(page_len)s""",  # nosec B608
		values,
		as_dict=True,
	)
	return {"total": total, "rows": rows}


@frappe.whitelist()
def match_group_leaves(company, group, txt=""):
	"""Every leaf name of the group that matches the text: the editor's "select all matching"."""
	frappe.get_doc("Company", company).check_permission("read")
	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	filters = {"company": company, "tafsili_group": group, "disabled": 0}
	or_filters = None
	if txt:
		or_filters = {"leaf_code": ["like", f"%{txt}%"], "leaf_title": ["like", f"%{txt}%"]}
	return frappe.get_all(
		"Tafsili Leaf", filters=filters, or_filters=or_filters, pluck="name", limit_page_length=0
	)


@frappe.whitelist()
def get_leaf_labels(leaves):
	"""{leaf: "group/leaf - title"} for the editor's default-leaf display."""
	from rahparvaz.tafsili.leaves import leaf_labels

	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	names = frappe.parse_json(leaves) or []
	# Only the Tafsili accounts the user may read (their company among them).
	names = frappe.get_list("Tafsili Leaf", filters={"name": ("in", names or [""])}, pluck="name")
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
	if context.get("cost_center") and completion.has_active_allocation(
		company, posting_date or frappe.utils.nowdate(), context["cost_center"]
	):
		context["will_split"] = True
	result = completion.complete_row(company, account, values, context, completion.STAGE_A, cint(auto))
	return {
		"values": result.values,
		"bits": completion.auto_bits(result.filled),
		"deferred": result.deferred,
		"problem": result.problem.message if result.problem else None,
	}


# --- Connecting masters and Tafsili accounts ------------------------------------------------------------------


def _master_readable(doctype, name):
	"""Read on the master and on the Tafsili accounts it is connected to, checked before the record is looked up."""
	frappe.has_permission(doctype, "read", throw=True)
	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	if not frappe.db.exists(doctype, name):
		frappe.throw(_("{0} {1} does not exist.").format(_(doctype), name))
	frappe.has_permission(doctype, "read", name, throw=True)


@frappe.whitelist()
def connection_targets(doctype, name):
	"""The dialog after a new master: per company, the groups it can go to and what it is connected to already."""
	from rahparvaz.tafsili import connection

	_master_readable(doctype, name)
	return {"title": connection.master_title(doctype, name), "blocks": connection.targets(doctype, name)}


@frappe.whitelist()
def connection_similar(company, doctype, name, title=None):
	from rahparvaz.tafsili import connection

	_master_readable(doctype, name)
	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	return connection.similar_leaves(company, doctype, name, title)


@frappe.whitelist()
def connection_apply(doctype, name, choices):
	"""Carry out the dialog's choices for a master (none, a new leaf, an existing leaf; per company)."""
	from rahparvaz.tafsili import connection

	_master_readable(doctype, name)
	return connection.apply_connection(doctype, name, frappe.parse_json(choices))


@frappe.whitelist()
def connection_remove(doctype, name, group):
	from rahparvaz.tafsili import connection

	_master_readable(doctype, name)
	frappe.has_permission("Tafsili Leaf", "write", throw=True)
	return connection.disconnect(doctype, name, group)


@frappe.whitelist()
def leaf_master_options(leaf):
	"""The master doctypes the dialog after a new leaf offers (those its group connects)."""
	from rahparvaz.tafsili import connection

	frappe.has_permission("Tafsili Leaf", "read", leaf, throw=True)
	return connection.master_options(leaf)


@frappe.whitelist()
def leaf_create_master(leaf, doctype, customer_type=None):
	"""Create the master of a leaf at once, or say which form to open prefilled."""
	from rahparvaz.tafsili import connection

	frappe.has_permission("Tafsili Leaf", "write", leaf, throw=True)
	return connection.create_master(leaf, doctype, customer_type)


@frappe.whitelist()
def leaf_link_master(leaf, doctype, name):
	from rahparvaz.tafsili import connection

	frappe.has_permission("Tafsili Leaf", "write", leaf, throw=True)
	_master_readable(doctype, name)
	return connection.link_master(leaf, doctype, name)


@frappe.whitelist()
def connection_connected_names(doctype):
	"""Names of the masters of ``doctype`` connected to some Tafsili account (the list filter "without one")."""
	frappe.has_permission(doctype, "read", throw=True)
	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	return frappe.db.sql_list(
		"select distinct reference_name from `tabTafsili Leaf Reference` where reference_doctype = %s limit 50000",
		doctype,
	)


@frappe.whitelist()
def type_masters(tafsili_type, company=None):
	"""The master rows a new group of this type starts with: the type's masters, the default box ticked for a doctype
	that has no default group in the company yet (the same rule the server applies when the group is saved empty)."""
	from rahparvaz.rah_parvaz.doctype.tafsili_group.tafsili_group import default_group

	frappe.has_permission("Tafsili Type", "read", tafsili_type, throw=True)
	return [
		{
			"master_doctype": row.master_doctype,
			"default_for_company": 0 if not company or default_group(company, row.master_doctype) else 1,
			"title_follows": 1,
			"voucher_behavior": "Fill and check",
		}
		for row in frappe.get_all(
			"Tafsili Type Master",
			filters={"parent": tafsili_type, "parenttype": "Tafsili Type"},
			fields=["master_doctype"],
			order_by="idx",
			limit_page_length=0,
		)
	]


# --- Bulk connection ------------------------------------------------------------------------------------------------


@frappe.whitelist()
def bulk_preview(company, doctype, group):
	from rahparvaz.tafsili import bulk

	return bulk.preview_connect(company, doctype, group)


@frappe.whitelist()
def bulk_start_connect(company, doctype, group):
	from rahparvaz.tafsili import bulk

	return bulk.start_connect(company, doctype, group)


@frappe.whitelist()
def bulk_start_disconnect(company, doctype, group, names):
	from rahparvaz.tafsili import bulk

	return bulk.start_disconnect(company, doctype, group, frappe.parse_json(names))


@frappe.whitelist()
def bulk_start_create_masters(company, doctype, group):
	from rahparvaz.tafsili import bulk

	return bulk.start_create_masters(company, doctype, group)


@frappe.whitelist()
def bulk_cancel(run):
	from rahparvaz.tafsili import bulk

	return bulk.cancel(run)


@frappe.whitelist()
def bulk_retry(run):
	from rahparvaz.tafsili import bulk

	return bulk.retry(run)


@frappe.whitelist()
def bulk_propose_pairs(company, doctype, group):
	from rahparvaz.tafsili import bulk

	return bulk.propose_pairs(company, doctype, group)


@frappe.whitelist()
def bulk_apply_pairs(company, doctype, group, pairs):
	from rahparvaz.tafsili import bulk

	return bulk.apply_pairs(company, doctype, group, frappe.parse_json(pairs))


# --- Excel ------------------------------------------------------------------------------------------------------------


def _read_uploaded_sheet(file_url):
	"""The rows of an uploaded .xlsx the user may read.

	The File's own permission is checked (the user uploaded it, or may read what it is attached
	to), so a file_url cannot be used to read someone else's private file.
	"""
	from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file

	files = frappe.get_all("File", filters={"file_url": file_url}, pluck="name")
	if not files:
		frappe.throw(_("File {0} does not exist.").format(file_url), frappe.DoesNotExistError)
	if not any(frappe.has_permission("File", "read", doc=name) for name in files):
		frappe.throw(_("You do not have permission to read this file."), frappe.PermissionError)
	return read_xlsx_file_from_attached_file(file_url=file_url)


@frappe.whitelist()
def excel_export(company, group=None):
	"""Download the Tafsili accounts of a company (or one group) as an Excel sheet, codes as text."""
	from frappe.utils.xlsxutils import build_xlsx_response

	from rahparvaz.tafsili import excel

	frappe.has_permission("Tafsili Leaf", "read", throw=True)
	frappe.get_doc("Company", company).check_permission("read")
	build_xlsx_response(excel.export_rows(company, group), "Tafsili accounts")


@frappe.whitelist()
def excel_import(company, file_url, dry_run=1):
	"""Read an uploaded sheet and create or update Tafsili accounts by code; ``dry_run`` only shows what would happen."""
	from rahparvaz.tafsili import excel

	frappe.get_doc("Company", company).check_permission("read")
	frappe.has_permission("Tafsili Leaf", "create", throw=True)
	rows = _read_uploaded_sheet(file_url)
	return excel.import_leaves(company, rows, cint(dry_run))


# --- Opening balances --------------------------------------------------------------------------------------------------


@frappe.whitelist()
def opening_template(company):
	"""The sheet to fill: one header row (the Tafsili columns the company uses) and one example row."""
	from frappe.utils.xlsxutils import build_xlsx_response

	from rahparvaz.tafsili import opening

	frappe.get_doc("Company", company).check_permission("read")
	build_xlsx_response(opening.template_rows(), "Opening balances")


@frappe.whitelist()
def opening_import(company, file_url, posting_date, temp_account=None, dry_run=1):
	"""Check an uploaded opening-balance sheet and, unless ``dry_run``, post it as Opening Entry vouchers."""
	from rahparvaz.tafsili import opening

	frappe.get_doc("Company", company).check_permission("read")
	frappe.has_permission("Journal Entry", "create", throw=True)
	rows = _read_uploaded_sheet(file_url)
	return opening.import_opening(company, rows, posting_date, temp_account or None, cint(dry_run))


@frappe.whitelist()
def opening_temporary_account(company):
	from rahparvaz.tafsili import opening

	frappe.get_doc("Company", company).check_permission("read")
	frappe.has_permission("Journal Entry", "create", throw=True)
	return opening.temporary_account(company)


@frappe.whitelist()
def cheque_opening_import(company, file_url, dry_run=1):
	"""Check an uploaded sheet of open cheques and, unless ``dry_run``, register them as opening cheques."""
	from rahparvaz.cheque import opening

	frappe.get_doc("Company", company).check_permission("read")
	frappe.has_permission("Cheque", "create", throw=True)
	rows = _read_uploaded_sheet(file_url)
	return opening.import_open_cheques(company, rows, cint(dry_run))


@frappe.whitelist()
def cheque_opening_template():
	from frappe.utils.xlsxutils import build_xlsx_response

	from rahparvaz.cheque import opening

	build_xlsx_response([[name[0].title() for name in opening.HEADERS.values()]], "Open cheques")


@frappe.whitelist()
def cheque_opening_reconcile(company, as_on=None):
	"""The opening cheques whose balance in the ledger differs from their amount."""
	from rahparvaz.cheque import opening

	frappe.get_doc("Company", company).check_permission("read")
	frappe.has_permission("Cheque", "read", throw=True)
	return opening.reconcile(company, as_on)


# --- Account tools ---------------------------------------------------------------------------------------------------


@frappe.whitelist()
def account_copy_layers(source, targets):
	from rahparvaz.tafsili import account_tools

	return account_tools.copy_layers(source, frappe.parse_json(targets))


@frappe.whitelist()
def account_below(group_account):
	from rahparvaz.tafsili import account_tools

	return account_tools.accounts_below(group_account)


@frappe.whitelist()
def account_apply_below(source, group_account, only_empty=1):
	from rahparvaz.tafsili import account_tools

	return account_tools.apply_below(source, group_account, cint(only_empty))
