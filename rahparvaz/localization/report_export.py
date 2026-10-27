"""Jalali display-only CSV/XLSX exports for Frappe query reports."""

import json

import frappe
from frappe import _
from frappe.desk import query_report
from frappe.desk.reportview import clean_params, parse_json
from frappe.desk.utils import get_csv_bytes, pop_csv_params, provide_binary_file, send_report_email
from frappe.utils import cint, sbool
from frappe.utils.xlsxutils import handle_html, make_xlsx

from rahparvaz.localization.export_dates import localize_filter_value, localize_typed_rows


@frappe.whitelist()
def export_query():
	params = frappe._dict(frappe.local.form_dict)
	csv_params = pop_csv_params(params)
	clean_params(params)
	parse_json(params)
	frappe.permissions.can_export(
		frappe.get_cached_value("Report", params.report_name, "ref_doctype"),
		raise_exception=True,
	)
	if int(params.export_in_background or 0):
		frappe.enqueue(
			"rahparvaz.localization.report_export.run_export_query_job",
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
	send_report_email(user_email, name, extension, content, attached_to_name=form_params.report_name)


def _export_query(form_params, csv_params, populate_response=True):
	"""Keep upstream permissions and layout, localizing only export copies."""
	name = form_params.report_name
	file_format = form_params.file_format_type
	custom_columns = frappe.parse_json(form_params.custom_columns or "[]")
	include_indentation = form_params.include_indentation
	include_filters = form_params.include_filters
	visible_idx = form_params.visible_idx or []
	ignore_visible_idx = sbool(form_params.get("ignore_visible_idx"))
	include_hidden_columns = form_params.include_hidden_columns
	if isinstance(visible_idx, str):
		visible_idx = json.loads(visible_idx)

	data = frappe._dict(
		query_report.run(
			name,
			form_params.filters,
			custom_columns=custom_columns,
			are_default_filters=False,
		)
	)
	data.report_name = name
	data.filters = form_params.filters
	data.applied_filters = form_params.applied_filters
	if not data.columns:
		frappe.respond_as_web_page(
			_("No data to export"),
			_("You can try changing the filters of your report."),
		)
		return
	# visible_idx is the client's display order (total row excluded): follow it as a list so
	# the user's sort survives into the file; skip indices a re-run no longer returns.
	if visible_idx and not ignore_visible_idx:
		row_count = len(data.result)
		data.result = [data.result[index] for index in visible_idx if 0 <= index < row_count]
		if cint(data.get("add_total_row")):
			data.result = query_report.add_total_row(data.result, data.columns)

	# The export owns these rows; the JSON report response and database retain ISO dates.
	data.result = [row.copy() if isinstance(row, dict) else list(row) for row in data.result]
	localize_typed_rows(data.columns, data.result)
	query_report.format_fields(data, "Excel")  # preserves duration/currency handling
	if data.applied_filters:
		data.applied_filters = {
			label: localize_filter_value(value) for label, value in data.applied_filters.items()
		}

	xlsx_data, widths, styles = query_report.build_xlsx_data(
		data,
		include_indentation=include_indentation,
		include_filters=include_filters,
		include_hidden_columns=include_hidden_columns,
		build_styles=file_format == "Excel",
	)
	if file_format == "CSV":
		extension = "csv"
		content = get_csv_bytes(
			[[handle_html(value) if isinstance(value, str) else value for value in row] for row in xlsx_data],
			csv_params,
		)
	elif file_format == "Excel":
		extension = "xlsx"
		content = make_xlsx(xlsx_data, name, column_widths=widths, styles=styles).getvalue()
	else:
		frappe.throw(_("Only CSV and Excel formats are supported for export"))

	if include_filters:
		for value in (data.filters or {}).values():
			value = localize_filter_value(value)
			suffix = ""
			if isinstance(value, list):
				suffix = "_" + ",".join(map(str, value))
			elif isinstance(value, str) and value not in {"Yes", "No"}:
				suffix = f"_{value}"
			if query_report.valid_report_name(name, suffix):
				name += suffix
	if not populate_response:
		return name, extension, content
	provide_binary_file(_(name), extension, content)
