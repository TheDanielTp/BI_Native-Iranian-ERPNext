"""M-2 and M-17: the runtime wrappers of ERPNext, and the ERPNext internals the adapters use.

An ERPNext upgrade that renames or reshapes one of these fails here instead of silently
changing what a statement shows.
"""

import dataclasses
import inspect
import types

import frappe
from erpnext.accounts.doctype.financial_report_template import financial_report_engine as engine
from erpnext.accounts.report import financial_statements
from erpnext.accounts.report.cash_flow import cash_flow
from frappe.desk import reportview
from frappe.tests import IntegrationTestCase

from rahparvaz.accounting import statement_hooks
from rahparvaz.accounting.document_kinds import excluding
from rahparvaz.localization import standard_reports

WRAPPED = (
	(financial_statements, "apply_additional_conditions"),
	(financial_statements, "get_accounting_entries"),
	(financial_statements, "set_gl_entries_by_account"),
	(reportview, "build_match_conditions"),
	(cash_flow, "get_account_type_based_gl_data"),
)


def closing_conditions():
	"""A GL query through ERPNext's shared condition function, leaving out closing documents."""
	gl = frappe.qb.DocType("GL Entry")
	with excluding({"closing"}):
		query = financial_statements.apply_additional_conditions(
			"GL Entry", frappe.qb.from_(gl).select(gl.name), None, False, frappe._dict()
		)
	return str(query).count("Closing Entry")


class TestStatementHooks(IntegrationTestCase):
	def test_each_function_is_wrapped_exactly_once(self):
		statement_hooks.install()
		functions = [getattr(module, name) for module, name in WRAPPED]
		statement_hooks.install()
		for (module, name), function in zip(WRAPPED, functions, strict=True):
			self.assertIs(getattr(module, name), function, name)
			self.assertTrue(statement_hooks.is_installed(module, name), name)
			self.assertFalse(getattr(function.__wrapped__, statement_hooks.MARKER, False), name)

	def test_a_statement_leaves_the_kinds_out_once(self):
		# Both blocks used to install their own wrapper of the same function, so after
		# a fast block the next run added the exclusions a second time.
		with standard_reports.fast_account_queries():
			pass
		self.assertEqual(closing_conditions(), 1)
		self.assertEqual(closing_conditions(), 1)

	def test_outside_a_block_the_query_is_erpnexts(self):
		gl = frappe.qb.DocType("GL Entry")
		query = financial_statements.apply_additional_conditions(
			"GL Entry", frappe.qb.from_(gl).select(gl.name), None, False, frappe._dict()
		)
		self.assertNotIn("Closing Entry", str(query))

	def test_a_changed_upstream_signature_is_refused(self):
		def apply_additional_conditions(query, from_date):
			return query

		upstream = types.ModuleType("upstream")
		upstream.apply_additional_conditions = apply_additional_conditions
		with self.assertRaises(frappe.ValidationError):
			statement_hooks._wrap(
				upstream, "apply_additional_conditions", ("doctype",), statement_hooks._statement_conditions
			)
		self.assertIs(upstream.apply_additional_conditions, apply_additional_conditions)


# The ERPNext Financial Report Template engine has no public extension API. These are the
# members the Jalali engine, its query builder and the Iranian statements override or call,
# with the parameters they pass.
METHODS = {
	engine.FinancialReportEngine: {
		"_initialize_context": ["self", "filters"],
		"collect_financial_data": ["self", "context"],
		"process_calculations": ["self", "context"],
		"execute": ["self", "filters"],
	},
	engine.DataCollector: {
		"__init__": ["self", "filters", "periods"],
		"add_account_request": ["self", "row"],
		"collect_all_data": ["self"],
		"_parse_account_filter": ["company", "report_row"],
	},
	engine.FinancialQueryBuilder: {
		"__init__": ["self", "filters", "periods"],
		"_apply_standard_filters": ["self", "query", "table", "doctype"],
		"_get_opening_balances": ["self", "accounts"],
		"_get_gl_movements": ["self", "account_names"],
		"_execute_with_permissions": ["self", "query", "doctype"],
	},
	engine.DependencyResolver: {"__init__": ["self", "template"], "get_processing_order": ["self"]},
	engine.AccountData: {
		"get_period": ["self", "period_key"],
		"get_ordered_values": ["self", "period_keys", "balance_type"],
	},
}
FIELDS = {
	engine.ReportContext: {
		"template",
		"filters",
		"period_list",
		"processed_rows",
		"account_data",
		"raw_data",
	},
	engine.RowData: {"row", "values", "account_details"},
	engine.PeriodValue: {"opening"},
}
INSTANCE_ATTRIBUTES = {
	engine.DataCollector: {"filters", "periods", "company", "account_requests", "query_builder"},
	engine.FinancialQueryBuilder: {"filters", "periods", "company"},
}


class TestReportEngineContract(IntegrationTestCase):
	def test_methods_keep_their_parameters(self):
		for cls, methods in METHODS.items():
			for name, parameters in methods.items():
				self.assertTrue(hasattr(cls, name), f"{cls.__name__}.{name}")
				self.assertEqual(
					list(inspect.signature(getattr(cls, name)).parameters),
					parameters,
					f"{cls.__name__}.{name}",
				)

	def test_data_models_keep_their_fields(self):
		for cls, names in FIELDS.items():
			self.assertLessEqual(names, {field.name for field in dataclasses.fields(cls)}, cls.__name__)

	def test_collectors_keep_their_state(self):
		filters = frappe._dict(company=frappe.db.get_value("Company", {}, "name"))
		for cls, names in INSTANCE_ATTRIBUTES.items():
			self.assertLessEqual(names, set(vars(cls(filters, []))), cls.__name__)

	def test_formula_functions_are_shared(self):
		self.assertIn("ceil", engine.FORMULA_FUNCTIONS)
