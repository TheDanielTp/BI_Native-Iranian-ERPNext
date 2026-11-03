import frappe
from frappe import _
from frappe.model.document import Document

# A consolidation module provides profit attribution to owners and non-controlling
# interests through this hook (Iranian Accounting Standard 39). Until one is installed,
# the consolidated scope cannot be chosen.
CONSOLIDATION_HOOK = "rahparvaz_consolidation_attribution"


class FinancialReportingProfile(Document):
	def validate(self):
		self._validate_layouts()
		if self.statement_scope == "Consolidated" and not frappe.get_hooks(CONSOLIDATION_HOOK):
			frappe.throw(_("Consolidated statements need a consolidation module, which is not installed."))
		if self.entity_type == "Non-profit" and self.present_eps:
			frappe.throw(_("Earnings per share are presented only by entities with share capital."))
		self._validate_unique("labels", ("reference_code",), _("Line Title Overrides"))
		self._validate_unique("notes", ("fiscal_year", "reference_code"), _("Note References"))
		self._validate_unique("template_history", ("fiscal_year",), _("Layout History"))
		self._validate_unique("dilution", ("fiscal_year",), _("Dilutive Potential Shares"))

	def _validate_layouts(self):
		for fieldname, report_type in (
			("pl_template", "Profit and Loss Statement"),
			("oci_template", "Custom Financial Statement"),
			("bs_template", "Balance Sheet"),
		):
			template = self.get(fieldname)
			if (
				template
				and frappe.db.get_value("Financial Report Template", template, "report_type") != report_type
			):
				frappe.throw(
					_("{0} must be a layout of type {1}.").format(
						_(self.meta.get_label(fieldname)), _(report_type)
					)
				)

	def _validate_unique(self, table, keys, label):
		seen = set()
		for row in self.get(table):
			key = tuple(row.get(field) for field in keys)
			if key in seen:
				frappe.throw(_("{0}: row {1} repeats an earlier row.").format(label, row.idx))
			seen.add(key)


def get_profile(company):
	"""The company's reporting profile, or None when it has none."""
	if company and frappe.db.exists("Financial Reporting Profile", company):
		return frappe.get_cached_doc("Financial Reporting Profile", company)
	return None


def default_profile(company):
	"""The settings a company without a profile is reported with: the doctype's own defaults.

	That is the Audit Organization's model statement: a for-profit entity, expenses by
	function, separate statements, amounts in million Rial, no earnings per share.
	"""
	meta = frappe.get_meta("Financial Reporting Profile")
	profile = frappe._dict(company=company, is_default=True)
	for field in meta.fields:
		if field.fieldtype == "Table":
			profile[field.fieldname] = []
		elif field.fieldtype not in ("Section Break", "Column Break", "Tab Break"):
			profile[field.fieldname] = (
				frappe.utils.cint(field.default) if field.fieldtype == "Check" else (field.default or None)
			)
	profile.company = company
	return profile


def get_reporting_profile(company):
	"""The company's profile, or the defaults when it has none."""
	return get_profile(company) or default_profile(company)
