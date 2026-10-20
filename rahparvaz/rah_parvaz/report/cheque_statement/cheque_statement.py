"""Cheque Statement: the submitted cheques of a company by status and due date (see cheque/reports.py)."""

import frappe

from rahparvaz.cheque import reports


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns, rows = reports.statement(filters)
	return columns, rows, None, None, reports.statement_summary(rows)
