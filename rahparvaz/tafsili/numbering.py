"""Leaf codes: text on screen, an integer underneath.

A code stays text because leading zeros are real (``001``). ``code_number`` is its integer, which
makes ordering, prefix search and the uniqueness of "01" and "1" one indexed column. New numbers are
allocated without locks: MariaDB runs repeatable read with snapshot isolation, so a locking read of a
row another user committed after our snapshot fails. Instead the next number is read, inserted under a
savepoint and, when the unique key refuses it, tried again with the following number.
"""

import frappe
from frappe import _
from frappe.utils import cint

MAX_DIGITS = 15
MAX_ATTEMPTS = 60


def to_number(code):
	"""The integer of a digit-only code (at most 15 digits)."""
	if len(code) > MAX_DIGITS:
		frappe.throw(_("A code may have at most {0} digits.").format(MAX_DIGITS))
	return int(code)


def format_code(number, width=0):
	text = str(int(number))
	return text.zfill(cint(width)) if cint(width) else text


def highest_number(group):
	value = frappe.db.sql("select max(code_number) from `tabTafsili Leaf` where tafsili_group = %s", group)[
		0
	][0]
	return cint(value) if value is not None else 0


def next_number(group, start=1, floor=None):
	"""The number after the group's highest, never below ``start`` or ``floor``."""
	candidate = max(highest_number(group) + 1, cint(start) or 1)
	return max(candidate, cint(floor)) if floor is not None else candidate
