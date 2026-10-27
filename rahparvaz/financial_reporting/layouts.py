"""The shipped performance-statement layouts, their sync, and line titles.

The layouts are Financial Report Templates kept as JSON in
``rah_parvaz/financial_report_template/<folder>/<folder>.json``. They are owned by the app:
``sync_layouts`` (after_migrate) makes the site match the files, so a layout changes only
through a reviewed commit (Commercial Code art. 233 asks for the same format every year).
A company that needs another layout copies one under a new name and selects the copy in its
Financial Reporting Profile; copies are never touched.
"""

import json
import os

import frappe
from frappe import _

from rahparvaz.financial_reporting.classification import categories_path

BY_FUNCTION = "iranian_profit_and_loss_by_function"
BY_NATURE = "iranian_profit_and_loss_by_nature"
COMPREHENSIVE = "iranian_comprehensive_income"
FOLDERS = (BY_FUNCTION, BY_NATURE, COMPREHENSIVE)

FOR_PROFIT = "For-profit"
NON_PROFIT = "Non-profit"

# Statement titles by entity type (Iranian Accounting Standard 1, para 5 lets non-profit
# entities retitle statements and lines; the non-profit wording is a default to override).
TITLES = {
	"profit_and_loss": {FOR_PROFIT: "صورت سود و زیان", NON_PROFIT: "صورت درآمد و هزینه"},
	"comprehensive_income": {FOR_PROFIT: "صورت سود و زیان جامع", NON_PROFIT: "صورت درآمد و هزینه جامع"},
	# The profit and loss as the chart of accounts holds it, without the standard's lines.
	"books": {FOR_PROFIT: "سود و زیان طبق دفاتر", NON_PROFIT: "درآمد و هزینه طبق دفاتر"},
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
# Rows that only check the statement; never shown.
CHECK_ROWS = ("ACT_INCOME", "ACT_EXPENSE", "ACT_NP", "VAL_DIFF")


def layout_file(folder):
	return os.path.join(categories_path(), folder, f"{folder}.json")


def load_layout(folder):
	with open(layout_file(folder), encoding="utf-8") as handle:
		return json.load(handle)


def layout_name(folder):
	return load_layout(folder)["name"]


def sync_layouts():
	"""Make the shipped layouts on the site match their files, and validate them."""
	from erpnext.accounts.doctype.financial_report_template.financial_report_validation import (
		TemplateValidator,
	)

	synced = {}
	previous = frappe.flags.in_import
	frappe.flags.in_import = True  # never export the documents back over the files
	try:
		for folder in FOLDERS:
			data = load_layout(folder)
			exists = frappe.db.exists("Financial Report Template", data["name"])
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
				frappe.throw(
					_("The shipped layout {0} is invalid: {1}").format(
						data["name"], "; ".join(str(issue) for issue in result.issues)
					)
				)
			doc.flags.ignore_permissions = True
			doc.save() if exists else doc.insert()
			synced[doc.name] = [str(warning) for warning in result.warnings]
	finally:
		frappe.flags.in_import = previous
	return synced


def profile_layout(profile, kind="profit_and_loss"):
	"""The layout a company's statement uses: its profile's choice or the shipped default."""
	if kind == "comprehensive_income":
		return profile.oci_template or layout_name(COMPREHENSIVE)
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
