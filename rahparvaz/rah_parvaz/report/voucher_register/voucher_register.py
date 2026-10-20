"""Voucher Register: the company's book of numbered documents (see register/reports.py)."""

import frappe

from rahparvaz.register import reports


def execute(filters=None):
	return reports.register(frappe._dict(filters or {}))
