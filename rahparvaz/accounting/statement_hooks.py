"""The one place that replaces ERPNext and Frappe functions at runtime.

ERPNext's financial statements have no extension point for leaving document kinds out
(they only know Period Closing Vouchers) or for their query plans, so five functions are
wrapped. ``install`` wraps each of them once, in a fixed order, and marks the wrapper; it is
cheap to call before every use. Before wrapping, it checks that the upstream function still
takes the parameters its wrapper reads, and refuses with a clear error if an upgrade
changed them, instead of letting a statement silently show other figures.

Every wrapper calls the original unchanged unless the current request set its flag:

- ``document_kinds.excluding``: leave document kinds out of the statement queries, and move
  a left-out closing document to the next opening date (``apply_additional_conditions``,
  ``get_accounting_entries``, and for the cash flow ``get_account_type_based_gl_data`` with
  ``build_match_conditions``);
- ``fast_account_queries``: skip other companies' roots and let the database choose the
  index (``set_gl_entries_by_account``, ``apply_additional_conditions``).
"""

import copy
import functools
import inspect
from contextlib import contextmanager

import frappe
from frappe import _

from rahparvaz.accounting import document_kinds

MARKER = "_rahparvaz_statement_hook"
FAST_FLAG = "rahparvaz_fast_statement_queries"
CASH_FLOW_KINDS = "rahparvaz_cash_flow_excluded_kinds"


def install():
	from erpnext.accounts.report import financial_statements
	from erpnext.accounts.report.cash_flow import cash_flow
	from frappe.desk import reportview

	_wrap(financial_statements, "apply_additional_conditions", ("doctype",), _statement_conditions)
	_wrap(
		financial_statements,
		"get_accounting_entries",
		("doctype", "filters", "group_by_account"),
		_deferred_closing,
	)
	_wrap(
		financial_statements,
		"set_gl_entries_by_account",
		("company", "gl_entries_by_account", "root_lft", "root_rgt"),
		_company_roots_only,
	)
	_wrap(reportview, "build_match_conditions", ("doctype",), _cash_flow_match_conditions)
	_wrap(cash_flow, "get_account_type_based_gl_data", (), _cash_flow_exclusions)


def is_installed(module, name):
	return getattr(getattr(module, name), MARKER, False)


def _wrap(module, name, parameters, make_wrapper):
	if is_installed(module, name):
		return
	original = getattr(module, name)
	signature = inspect.signature(original)
	if missing := [parameter for parameter in parameters if parameter not in signature.parameters]:
		frappe.throw(
			_("{0}.{1} no longer takes {2}; Rah Parvaz's statement adjustments must be updated.").format(
				module.__name__, name, ", ".join(missing)
			),
			title=_("Incompatible ERPNext version"),
		)
	wrapper = functools.wraps(original)(make_wrapper(original, signature))
	setattr(wrapper, MARKER, True)
	setattr(module, name, wrapper)


@contextmanager
def fast_account_queries():
	"""Make ERPNext's per-root GL queries cheap without changing what they return.

	``get_data`` queries every root account of the root type, of every company, and
	forces ``posting_date_company_index``. With all of a company's rows before the
	report date in range, that index reads the whole company's GL once per root (about
	1.3 s each for the Fund's 107k rows, 15 roots). Inside this block, roots of other
	companies are skipped (their accounts cannot carry this company's GL rows; ERPNext
	would reject such a row anyway), and the database picks the index, which for a
	subtree is the account index. Index hints never change a query's result.
	"""
	install()
	previous = frappe.flags.get(FAST_FLAG)
	frappe.flags[FAST_FLAG] = True
	try:
		yield
	finally:
		frappe.flags[FAST_FLAG] = previous


# --- the wrappers ------------------------------------------------------------------------------


def _statement_conditions(original, signature):
	def apply_additional_conditions(*args, **kwargs):
		query = original(*args, **kwargs)
		query = document_kinds.statement_query(signature.bind(*args, **kwargs).arguments["doctype"], query)
		if frappe.flags.get(FAST_FLAG) and getattr(query, "_force_indexes", None):
			query = copy.copy(query)
			query._force_indexes = []
		return query

	return apply_additional_conditions


def _deferred_closing(original, signature):
	def get_accounting_entries(*args, **kwargs):
		entries = original(*args, **kwargs)
		return document_kinds.with_deferred_closing(entries, original, args, kwargs, signature)

	return get_accounting_entries


def _company_roots_only(original, signature):
	def set_gl_entries_by_account(*args, **kwargs):
		if frappe.flags.get(FAST_FLAG):
			arguments = signature.bind(*args, **kwargs).arguments
			lft, rgt = arguments.get("root_lft"), arguments.get("root_rgt")
			if (
				lft
				and rgt
				and not frappe.db.exists(
					"Account", {"company": arguments["company"], "lft": (">=", lft), "rgt": ("<=", rgt)}
				)
			):
				return arguments["gl_entries_by_account"]
		return original(*args, **kwargs)

	return set_gl_entries_by_account


# ERPNext computes the cash flow's account-type sums in one query of its own, which only knows
# Period Closing Vouchers, so the statement query hook does not reach them. Its only extension
# point is the GL Entry permission condition it fetches from ``build_match_conditions``: while
# the wrapped function runs inside an ``excluding`` block, that condition also carries the
# exclusions. Everything else (finance book, cost center, project, dimensions, permissions)
# stays ERPNext's own; outside a block it is the original.


def _cash_flow_match_conditions(original, signature):
	def build_match_conditions(*args, **kwargs):
		conditions = original(*args, **kwargs)
		kinds = frappe.flags.get(CASH_FLOW_KINDS)
		if (
			not kinds
			or signature.bind(*args, **kwargs).arguments["doctype"] != "GL Entry"
			or not isinstance(conditions, str)
		):
			return conditions
		return f"({conditions or '1=1'}){document_kinds.exclusion_sql(kinds, '`tabGL Entry`.')}"

	return build_match_conditions


def _cash_flow_exclusions(original, signature):
	def get_account_type_based_gl_data(*args, **kwargs):
		kinds = document_kinds.active_exclusions()
		if not kinds:
			return original(*args, **kwargs)
		previous = frappe.flags.get(CASH_FLOW_KINDS)
		frappe.flags[CASH_FLOW_KINDS] = kinds
		try:
			return original(*args, **kwargs)
		finally:
			frappe.flags[CASH_FLOW_KINDS] = previous

	return get_account_type_based_gl_data
