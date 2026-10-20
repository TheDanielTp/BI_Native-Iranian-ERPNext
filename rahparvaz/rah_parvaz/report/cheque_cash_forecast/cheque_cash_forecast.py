"""Cheque Cash Forecast: expected receipts and payments by due date, from open cheques (see cheque/reports.py)."""

import frappe

from rahparvaz.cheque import reports


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns, rows = reports.forecast(filters)
	return columns, rows
