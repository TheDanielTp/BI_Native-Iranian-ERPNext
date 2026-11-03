"""The shipped statement layouts, their sync, and line titles.

The layouts are Financial Report Templates kept as JSON in
``rah_parvaz/financial_report_template/<folder>/<folder>.json``. They are owned by the app:
``sync_layouts`` (after_migrate) makes the site match the files, so a layout changes only
through a reviewed commit (Commercial Code art. 233 asks for the same format every year).
Outside developer mode (where an edit is written back to the files) a shipped layout cannot
be edited on the site. A company that needs another layout copies one under a new name and
selects the copy in its Financial Reporting Profile; copies are never touched.
"""

import hashlib
import json
import os

import frappe
from frappe import _

from rahparvaz.financial_reporting.classification import categories_path

BY_FUNCTION = "iranian_profit_and_loss_by_function"
BY_NATURE = "iranian_profit_and_loss_by_nature"
COMPREHENSIVE = "iranian_comprehensive_income"
FINANCIAL_POSITION = "iranian_statement_of_financial_position"
FOLDERS = (BY_FUNCTION, BY_NATURE, COMPREHENSIVE, FINANCIAL_POSITION)

FOR_PROFIT = "For-profit"
NON_PROFIT = "Non-profit"

# Statement titles by entity type (Iranian Accounting Standard 1, para 5 lets non-profit
# entities retitle statements and lines; the non-profit wording is a default to override).
TITLES = {
	"profit_and_loss": {FOR_PROFIT: "صورت سود و زیان", NON_PROFIT: "صورت درآمد و هزینه"},
	"comprehensive_income": {FOR_PROFIT: "صورت سود و زیان جامع", NON_PROFIT: "صورت درآمد و هزینه جامع"},
	# The profit and loss as the chart of accounts holds it, without the standard's lines.
	"books": {FOR_PROFIT: "سود و زیان طبق دفاتر", NON_PROFIT: "درآمد و هزینه طبق دفاتر"},
	"balance_sheet": {FOR_PROFIT: "صورت وضعیت مالی", NON_PROFIT: "صورت وضعیت مالی"},
}
# Result lines that a non-profit entity names as surplus or deficit of income over expense.
NON_PROFIT_LABELS = {
	"GP": "مازاد (کسری) ناخالص",
	"OP": "مازاد (کسری) عملیاتی",
	"PBT": "مازاد (کسری) درآمد بر هزینه عملیات در حال تداوم قبل از مالیات",
	"NP_CONT": "مازاد (کسری) درآمد بر هزینه عملیات در حال تداوم",
	"DISC": "مازاد (کسری) درآمد بر هزینه عملیات متوقف‌شده",
	"NP": "مازاد (کسری) درآمد بر هزینه",
	"CI": "مازاد (کسری) جامع دوره",
}
# The ledger's balances by root type, against which the financial position is checked; the
# result is the income and expense not yet closed into equity.
BALANCE_CHECK_ROWS = ("ACT_ASSET", "ACT_LIABILITY", "ACT_EQUITY", "ACT_RESULT")
# Rows that only check the statement; never shown.
CHECK_ROWS = ("ACT_INCOME", "ACT_EXPENSE", "ACT_NP", "VAL_DIFF", *BALANCE_CHECK_ROWS)


def layout_file(folder):
	return os.path.join(categories_path(), folder, f"{folder}.json")


def load_layout(folder):
	with open(layout_file(folder), encoding="utf-8") as handle:
		return json.load(handle)


def layout_name(folder):
	return load_layout(folder)["name"]


def _synced_key(folder):
	return f"rahparvaz_synced_layout:{folder}"


def _file_hash(folder):
	with open(layout_file(folder), "rb") as handle:
		return hashlib.sha1(handle.read()).hexdigest()


def sync_layouts():
	"""Bring the site's shipped layouts up to their files, writing only those whose file changed.

	A layout whose file fails ERPNext's template validation is logged and left as it is on the
	site, so a broken file never blocks a migrate. Returns the written layouts' warnings.
	"""
	from erpnext.accounts.doctype.financial_report_template.financial_report_validation import (
		TemplateValidator,
	)

	synced = {}
	previous = frappe.flags.in_import
	frappe.flags.in_import = True  # never export the documents back over the files
	try:
		for folder in FOLDERS:
			data = load_layout(folder)
			file_hash = _file_hash(folder)
			exists = frappe.db.exists("Financial Report Template", data["name"])
			if exists and frappe.db.get_global(_synced_key(folder)) == file_hash:
				continue
			if exists:
				doc = frappe.get_doc("Financial Report Template", data["name"])
				doc.update(
					{key: value for key, value in data.items() if key not in ("name", "rows", "doctype")}
				)
				doc.set("rows", [])
			else:
				doc = frappe.get_doc({key: value for key, value in data.items() if key != "rows"})
			for row in data["rows"]:
				doc.append("rows", row)
			result = TemplateValidator(doc).validate()
			if result.issues:
				frappe.log_error(
					title=f"Shipped layout {data['name']} not updated",
					message="\n".join(str(issue) for issue in result.issues),
				)
				continue
			doc.flags.ignore_permissions = True
			doc.save() if exists else doc.insert()
			frappe.db.set_global(_synced_key(folder), file_hash)
			synced[doc.name] = [str(warning) for warning in result.warnings]
	finally:
		frappe.flags.in_import = previous
	return synced


def protect_shipped_layout(doc, method=None):
	"""Financial Report Template validate: a shipped layout changes only through its file."""
	flags = frappe.flags
	if (
		flags.in_import
		or flags.in_install
		or flags.in_migrate
		or flags.in_patch
		or frappe.conf.developer_mode
	):
		return
	if not doc.is_new() and doc.name in {layout_name(folder) for folder in FOLDERS}:
		frappe.throw(
			_(
				"{0} ships with the app and changes only with it. Copy it under a new name to "
				"change it, and select the copy in the company's Financial Reporting Profile."
			).format(frappe.bold(doc.name))
		)


def profile_layout(profile, kind="profit_and_loss"):
	"""The layout a company's statement uses: its profile's choice or the shipped default."""
	if kind == "comprehensive_income":
		return profile.oci_template or layout_name(COMPREHENSIVE)
	if kind == "balance_sheet":
		return profile.get("bs_template") or layout_name(FINANCIAL_POSITION)
	if profile.pl_template:
		return profile.pl_template
	return layout_name(BY_NATURE if profile.expense_analysis == "By Nature" else BY_FUNCTION)


def statement_title(profile, kind="profit_and_loss"):
	overrides = {row.reference_code: row.label for row in profile.labels}
	return overrides.get(f"TITLE_{kind.upper()}") or TITLES[kind][profile.entity_type or FOR_PROFIT]


def line_labels(profile, template):
	"""Titles of the layout's lines: the layout's own, the entity-type set, then the overrides."""
	labels = {row.reference_code: row.display_name for row in template.rows if row.reference_code}
	if profile.entity_type == NON_PROFIT:
		labels.update({code: label for code, label in NON_PROFIT_LABELS.items() if code in labels})
	labels.update({row.reference_code: row.label for row in profile.labels if row.reference_code in labels})
	return labels
