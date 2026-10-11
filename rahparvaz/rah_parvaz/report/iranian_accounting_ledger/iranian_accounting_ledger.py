"""One report with distinct daybook, Kol, Moein and Tafsili presentations."""

import frappe
from frappe import _

from rahparvaz.ledger_reports.account import execute as account_ledger
from rahparvaz.ledger_reports.core import is_kol_account, validate_common_filters, validate_tafsili
from rahparvaz.ledger_reports.journal import execute as journal_book
from rahparvaz.ledger_reports.kol import execute as kol_ledger
from rahparvaz.ledger_reports.tafsili import execute as tafsili_ledger


LEDGER_TYPES = ("Journal", "Kol", "Moein", "Tafsili")


def _with_context(result, description):
	columns, rows, *other = result
	message = "<strong>{0}</strong>".format(frappe.utils.escape_html(description))
	if other and other[0]:
		message += "<br>" + frappe.utils.escape_html(str(other[0]))
	return columns, rows, message


@frappe.whitelist()
def get_kol_account_options(company, txt=""):
	"""Offer only group accounts whose direct children are all Moein accounts."""
	if not frappe.has_permission("Account", "read"):
		frappe.throw(_("You do not have permission to read accounts."), frappe.PermissionError)
	frappe.get_doc("Company", company).check_permission("read")
	search = f"%{txt or ''}%"
	rows = frappe.db.sql(
		"""select parent.name, parent.account_name
		from `tabAccount` parent
		where parent.company = %(company)s and parent.is_group = 1
			and exists (
				select 1 from `tabAccount` child
				where child.parent_account = parent.name and child.company = parent.company
			)
			and not exists (
				select 1 from `tabAccount` child
				where child.parent_account = parent.name and child.company = parent.company
					and child.is_group = 1
			)
			and (parent.name like %(search)s or parent.account_number like %(search)s)
		order by parent.account_number, parent.name limit 30""",
		{"company": company, "search": search},
		as_dict=True,
	)
	return [{"value": row.name, "description": row.account_name} for row in rows]


def execute(filters=None):
	filters = validate_common_filters(filters)
	ledger_type = filters.get("ledger_type")
	if ledger_type and ledger_type not in LEDGER_TYPES:
		frappe.throw(_("Invalid ledger type."))
	if filters.get("layer_number") and not (filters.get("tafsili_leaf") or filters.get("tafsili_group")):
		frappe.throw(_("Select a Tafsili group or account before applying a Tafsili layer filter."))
	if ledger_type == "Kol":
		if filters.get("tafsili_leaf") or filters.get("tafsili_group") or filters.get("categorize_by"):
			frappe.throw(_("Clear Tafsili and Categorize by filters for the Kol ledger."))
		if not filters.get("account"):
			return [], [], "برای نمایش دفتر کل، یک حساب کل انتخاب کنید."
		if len(filters.account) != 1 or not is_kol_account(filters.account[0], filters.company):
			frappe.throw(_("Select exactly one Kol account."))
		return _with_context(kol_ledger(filters), "دفتر کل - گردش تجمیعی حساب کل به تفکیک سند")
	if ledger_type == "Moein":
		if filters.get("tafsili_leaf") or filters.get("tafsili_group"):
			frappe.throw(_("Clear Tafsili filters for the Moein ledger."))
		if not filters.get("account"):
			return [], [], "برای نمایش دفتر معین، یک حساب معین انتخاب کنید."
		if len(filters.account) != 1 or frappe.db.get_value(
			"Account", filters.account[0], "is_group"
		):
			frappe.throw(_("Select exactly one Moein account."))
		return _with_context(account_ledger(filters), "دفتر معین - ردیف‌های حساب معین")
	if ledger_type == "Tafsili":
		if not (filters.get("tafsili_leaf") or filters.get("tafsili_group")):
			return [], [], "برای نمایش دفتر تفصیلی، گروه یا حساب تفصیلی را انتخاب کنید."
		validate_tafsili(filters)
		if filters.get("categorize_by"):
			frappe.throw(_("Clear Categorize by when filtering by a Tafsili account."))
		return _with_context(
			tafsili_ledger(filters),
			"دفتر تفصیلی - مانده مستقل برای هر حساب معین"
			if filters.get("tafsili_leaf") else
			"نمای تحلیلی گروه تفصیلی - مانده مستقل برای هر تفصیلی و معین",
		)
	# An older bookmarked URL may supply Account/Tafsili filters without the new
	# selector. Keep its established automatic dispatch until the user picks a type.
	if filters.get("tafsili_leaf") or filters.get("tafsili_group"):
		validate_tafsili(filters)
		if filters.get("categorize_by"):
			frappe.throw(_("Clear Categorize by when filtering by a Tafsili account."))
		return _with_context(
			tafsili_ledger(filters),
			"دفتر تفصیلی - مانده مستقل برای هر حساب معین"
			if filters.get("tafsili_leaf") else
			"نمای تحلیلی گروه تفصیلی - مانده مستقل برای هر تفصیلی و معین",
		)
	if filters.get("account"):
		if (
			len(filters.account) == 1
			and not filters.get("categorize_by")
			and is_kol_account(filters.account[0], filters.company)
		):
			return _with_context(kol_ledger(filters), "دفتر کل - گردش تجمیعی حساب کل به تفکیک سند")
		is_single_moein = len(filters.account) == 1 and not frappe.db.get_value(
			"Account", filters.account[0], "is_group"
		)
		return _with_context(
			account_ledger(filters),
			"دفتر معین - ردیف‌های حساب معین" if is_single_moein else
			"نمای تحلیلی حساب‌ها - چند حساب یا شاخه‌ای از درخت حساب",
		)
	return _with_context(journal_book(filters), "دفتر روزنامه - ردیف‌های ثبت‌شده به ترتیب سند")
