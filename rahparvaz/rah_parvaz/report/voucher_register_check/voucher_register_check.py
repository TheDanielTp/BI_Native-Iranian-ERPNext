"""Voucher Register Check: gaps, vouchers without a number, numbers without a voucher (advisory; see register/check.py)."""

import frappe

from rahparvaz.register import check


def execute(filters=None):
	return check.report(frappe._dict(filters or {}))
