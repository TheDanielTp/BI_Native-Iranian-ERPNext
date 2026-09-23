import re

import frappe
from frappe import _


def clean_code(value: str | None, label: str) -> str:
	value = (value or "").strip()
	if not value:
		frappe.throw(_("{0} is required.").format(_(label)))
	if not re.fullmatch(r"[0-9]+", value):
		frappe.throw(_("{0} must contain digits only.").format(_(label)))
	return value


def make_full_code(group_code: str, leaf_code: str) -> str:
	return f"{group_code}{leaf_code}"


def natural_layer_sort(value):
	return int(value or 0)
