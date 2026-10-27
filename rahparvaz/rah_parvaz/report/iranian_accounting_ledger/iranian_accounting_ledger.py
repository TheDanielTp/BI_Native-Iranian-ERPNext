"""One report with distinct daybook, Kol, Moein and Tafsili presentations."""

import frappe
from frappe import _

from rahparvaz.ledger_reports.account import execute as account_ledger
from rahparvaz.ledger_reports.core import is_group_account, validate_common_filters, validate_tafsili
from rahparvaz.ledger_reports.columns import apply_layout
from rahparvaz.ledger_reports.journal import execute as journal_book
from rahparvaz.ledger_reports.kol import execute as kol_ledger
from rahparvaz.ledger_reports.tafsili import execute as tafsili_ledger


LEDGER_TYPES = ("Journal", "Kol", "Moein", "Tafsili")
# Line-level selections that only the Journal implements; the other books must
# refuse them rather than silently ignore a filter the user can still see applied.
JOURNAL_ONLY_FILTERS = ("remarks_search", "recorded_by", "min_amount", "max_amount")


def _with_context(result, description, book):
	"""Apply the user's column layout of this book, then add the explanatory message."""
	columns, rows, *other = result
	columns, rows = apply_layout(book, columns, rows)
	message = "<strong>{0}</strong>".format(frappe.utils.escape_html(description))
	if other and other[0]:
		message += "<br>" + frappe.utils.escape_html(str(other[0]))
	return columns, rows, message


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def fiscal_year_query(doctype, txt, searchfield, start, page_len, filters):
	"""Fiscal years that apply to the company: global ones plus those listing it."""
	company = (filters or {}).get("company")
	if not company:
		return []
	frappe.get_doc("Company", company).check_permission("read")
	return frappe.db.sql(
		"""select fy.name from `tabFiscal Year` fy
		where fy.disabled = 0 and fy.name like %(txt)s
			and (
				not exists (select 1 from `tabFiscal Year Company` c where c.parent = fy.name)
				or exists (
					select 1 from `tabFiscal Year Company` c
					where c.parent = fy.name and c.company = %(company)s
				)
			)
		order by fy.year_start_date desc limit %(start)s, %(page_len)s""",
		{"txt": f"%{txt}%", "company": company, "start": int(start), "page_len": int(page_len)},
	)


@frappe.whitelist()
def get_group_account_options(company, txt=""):
	"""Every group account of the company, in chart order: Kol and every level above it."""
	if not frappe.has_permission("Account", "read"):
		frappe.throw(_("You do not have permission to read accounts."), frappe.PermissionError)
	frappe.get_doc("Company", company).check_permission("read")
	search = f"%{txt or ''}%"
	# get_list applies the user's permissions on Account, as a Link field would.
	rows = frappe.get_list(
		"Account",
		filters={"company": company, "is_group": 1, "is_memorandum": 0},
		or_filters=[
			["name", "like", search],
			["account_number", "like", search],
			["account_name", "like", search],
		],
		fields=["name", "account_name"],
		order_by="lft",
		limit_page_length=50,
	)
	return [{"value": row.name, "description": row.account_name} for row in rows]


def execute(filters=None):
	filters = validate_common_filters(filters)
	ledger_type = filters.get("ledger_type")
	if ledger_type and ledger_type not in LEDGER_TYPES:
		frappe.throw(_("Invalid ledger type."))
	if filters.get("layer_number") and not (filters.get("tafsili_leaf") or filters.get("tafsili_group")):
		frappe.throw(_("Select a Tafsili group or account before applying a Tafsili layer filter."))
	journal_only_set = any(filters.get(name) for name in JOURNAL_ONLY_FILTERS)
	if journal_only_set and (
		ledger_type in ("Kol", "Moein", "Tafsili")
		or (
			not ledger_type
			and (filters.get("account") or filters.get("tafsili_leaf") or filters.get("tafsili_group"))
		)
	):
		frappe.throw(_("Description, recorded-by and amount filters apply only to the Journal."))
	if ledger_type == "Journal":
		# A leftover Tafsili or Categorize-by value would otherwise silently turn the
		# daybook into another book while still labelled as the daybook. An account
		# selection is a legitimate daybook filter and shows only its lines.
		if (
			filters.get("tafsili_leaf")
			or filters.get("tafsili_group")
			or filters.get("layer_number")
			or filters.get("categorize_by")
		):
			frappe.throw(_("Clear the Tafsili and Categorize by filters for the Journal."))
		return _with_context(journal_book(filters), "دفتر روزنامه - ردیف‌های ثبت‌شده به ترتیب سند", "Journal")
	if ledger_type == "Kol":
		if filters.get("tafsili_leaf") or filters.get("tafsili_group") or filters.get("categorize_by"):
			frappe.throw(_("Clear Tafsili and Categorize by filters for the Kol ledger."))
		if not filters.get("account"):
			return [], [], "برای نمایش دفتر کل، یک حساب گروه یا کل انتخاب کنید."
		if len(filters.account) != 1 or not is_group_account(filters.account[0], filters.company):
			frappe.throw(_("Select exactly one group account."))
		return _with_context(kol_ledger(filters), "دفتر کل - گردش تجمیعی حساب گروه یا کل به تفکیک سند", "Kol")
	if ledger_type == "Moein":
		if filters.get("tafsili_leaf") or filters.get("tafsili_group"):
			frappe.throw(_("Clear Tafsili filters for the Moein ledger."))
		if not filters.get("account"):
			return [], [], "برای نمایش دفتر معین، یک حساب معین انتخاب کنید."
		if len(filters.account) != 1 or frappe.db.get_value("Account", filters.account[0], "is_group"):
			frappe.throw(_("Select exactly one Moein account."))
		return _with_context(account_ledger(filters), "دفتر معین - ردیف‌های حساب معین", "Moein")
	if ledger_type == "Tafsili":
		if not (filters.get("tafsili_leaf") or filters.get("tafsili_group")):
			return [], [], "برای نمایش دفتر تفصیلی، گروه یا حساب تفصیلی را انتخاب کنید."
		validate_tafsili(filters)
		if filters.get("categorize_by"):
			frappe.throw(_("Clear Categorize by when filtering by a Tafsili account."))
		return _with_context(
			tafsili_ledger(filters),
			"دفتر تفصیلی - مانده مستقل برای هر حساب معین"
			if filters.get("tafsili_leaf")
			else "نمای تحلیلی گروه تفصیلی - مانده مستقل برای هر تفصیلی و معین",
			"Tafsili",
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
			if filters.get("tafsili_leaf")
			else "نمای تحلیلی گروه تفصیلی - مانده مستقل برای هر تفصیلی و معین",
			"Tafsili",
		)
	if filters.get("account"):
		if (
			len(filters.account) == 1
			and not filters.get("categorize_by")
			and is_group_account(filters.account[0], filters.company)
		):
			return _with_context(
				kol_ledger(filters), "دفتر کل - گردش تجمیعی حساب گروه یا کل به تفکیک سند", "Kol"
			)
		is_single_moein = len(filters.account) == 1 and not frappe.db.get_value(
			"Account", filters.account[0], "is_group"
		)
		return _with_context(
			account_ledger(filters),
			"دفتر معین - ردیف‌های حساب معین"
			if is_single_moein
			else "نمای تحلیلی حساب‌ها - چند حساب یا شاخه‌ای از درخت حساب",
			"Moein",
		)
	return _with_context(journal_book(filters), "دفتر روزنامه - ردیف‌های ثبت‌شده به ترتیب سند", "Journal")
