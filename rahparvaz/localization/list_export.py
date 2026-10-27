"""Jalali display-only CSV/XLSX exports for Frappe list/report-builder views."""

import json

import frappe
from frappe import _
from frappe.core.doctype.access_log.access_log import make_access_log
from frappe.desk import reportview
from frappe.desk.utils import get_csv_bytes, pop_csv_params, provide_binary_file, send_report_email
from frappe.model.qb_query import DatabaseQuery
from frappe.utils.xlsxutils import get_default_xlsx_styles, handle_html, make_xlsx

from rahparvaz.localization.export_dates import localize_typed_rows


@frappe.whitelist()
@frappe.read_only()
def export_query():
	params = reportview.get_form_params()
	params["limit_page_length"] = None
	params["as_list"] = True
	csv_params = pop_csv_params(params)
	# The report view sends this for its on-screen table; exports keep document names.
	params.pop("with_link_titles", None)
	background = int(params.pop("export_in_background", 0))
	if background:
		frappe.enqueue(
			"rahparvaz.localization.list_export.run_export_query_job",
			user_email=frappe.get_cached_value("User", frappe.session.user, "email"),
			form_params=params,
			csv_params=csv_params,
			queue="long",
			now=frappe.flags.in_test,
		)
		frappe.msgprint(_("Your report is being generated in the background."))
		return
	return _export_query(params, csv_params)


def run_export_query_job(user_email, form_params, csv_params):
	name, extension, content = _export_query(form_params, csv_params, populate_response=False)
	send_report_email(user_email, name, extension, content, attached_to_name=name)


def _export_query(form_params, csv_params, populate_response=True):
	# Mirror Frappe's owner and export checks before any file is assembled.
	params = frappe._dict(form_params.copy())
	doctype = params.pop("doctype")
	owner_field = f"`tab{doctype}`.`owner`"
	if isinstance(params["fields"], list):
		params["fields"] = [*params["fields"], owner_field]
	elif isinstance(params["fields"], tuple):
		params["fields"] = params["fields"] + (owner_field,)
	file_format = params.pop("file_format_type")
	title = params.pop("title", doctype)
	report_name = params.pop("report_name", None)
	add_totals_row = params.pop("add_totals_row", None) == "1"
	translate_values = params.pop("translate_values", None) == "1"
	visible_names = params.pop("visible_names", None)
	if isinstance(visible_names, str):
		visible_names = frappe.parse_json(visible_names)
	if not (isinstance(visible_names, list) and visible_names):
		visible_names = None
	if selection := params.pop("selected_items", None):
		params["filters"] = {"name": ("in", json.loads(selection))}
	# The client's displayed rows, in display order, override filters, sort and paging.
	if visible_names:
		params["filters"] = {"name": ("in", visible_names)}
		params["order_by"] = None
		for key in ("page_length", "limit_page_length", "start"):
			params.pop(key, None)
	make_access_log(
		doctype=doctype,
		file_type=file_format,
		report_name=report_name,
		filters=params.filters,
	)
	query = DatabaseQuery(doctype)
	rows = query.execute(**params)
	if visible_names:
		rows = reportview._reorder_by_visible_names(rows, params.get("fields", []), doctype, visible_names)
	if not frappe.permissions.can_export(doctype):
		if frappe.permissions.can_export(doctype, is_owner=True):
			for row in rows:
				if row[-1] != frappe.session.user:
					raise frappe.PermissionError(
						_("You are not allowed to export {} doctype").format(doctype)
					)
		else:
			raise frappe.PermissionError(_("You are not allowed to export {} doctype").format(doctype))
	if add_totals_row:
		rows = reportview.append_totals_row(rows)
	fields_info = reportview.get_field_info(query.fields, doctype)
	sr_label = _("Sr")
	data = [[sr_label, *[info["label"] for info in fields_info]]]
	if frappe.local.lang == "en" or not translate_values:
		data.extend([index + 1, *list(row)] for index, row in enumerate(rows))
	else:
		translatable = [field["translatable"] for field in fields_info]
		data.extend(
			[index + 1, *[_(value) if translatable[index] else value for index, value in enumerate(row)]]
			for index, row in enumerate(rows)
		)
	data = reportview.handle_duration_fieldtype_values(doctype, data, query.fields)
	localize_typed_rows([{"fieldtype": "Int", "fieldname": "sr"}, *fields_info], data[1:])
	if file_format == "CSV":
		extension = "csv"
		content = get_csv_bytes(
			[[handle_html(value) if isinstance(value, str) else value for value in row] for row in data],
			csv_params,
		)
	elif file_format == "Excel":
		extension = "xlsx"
		styles = get_default_xlsx_styles(
			columns=[{"fieldname": "sr", "label": sr_label, "fieldtype": "Int"}, *fields_info],
			data=data[1:],
			has_total_row=add_totals_row,
		)
		content = make_xlsx(data, doctype, styles=styles).getvalue()
	else:
		frappe.throw(_("Only CSV and Excel formats are supported for export"))
	if not populate_response:
		return title, extension, content
	provide_binary_file(_(title), extension, content)
