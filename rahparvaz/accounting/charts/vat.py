"""The VAT setup of a company made from one of our chart templates (HK-X1's seed, with HK-A11), in place of ERPNext's 7%.

What ERPNext's model needs for Iranian VAT, on the accounts the template's roles name (VAT Output, VAT Input, VAT
Non-recoverable):

- the default Sales and Purchase Taxes and Charges Templates at the general rate in force (``RATES``);
- a purchase template for VAT that cannot be deducted, posted to its expense account, chosen on the invoice;
- for the party's tax category, through ERPNext's Tax Rules: exports and imports (category «خارجی») and purchases from a
  supplier outside the VAT system carry no VAT on the invoice;
- an Item Tax Template for exempt goods and services at 0%, which the company gives to its items or item groups.

When the rate changes, a new pair of templates becomes the default; the readiness check compares the default templates' rate
with ``RATES``. Special-rate goods stay company configuration (Item Tax Templates of its own).
"""

import frappe
from frappe.utils import flt, getdate

from rahparvaz.localization.calendar import from_jalali

# (from Jalali date, general rate %): the rate of the VAT law with the budget laws' increase. 10% since 1403, confirmed by
# the owner for 1405 (2026-12-15).
RATES = (("1403/01/01", 10),)

FOREIGN = "خارجی"
UNREGISTERED = "فاقد ثبت‌نام در نظام مالیات بر ارزش افزوده"
TAX_CATEGORIES = (FOREIGN, UNREGISTERED)

VAT = "مالیات بر ارزش افزوده"
SALES = "Sales Taxes and Charges Template"
PURCHASE = "Purchase Taxes and Charges Template"
ITEM = "Item Tax Template"
EXEMPT = "معاف از مالیات بر ارزش افزوده"

PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def rate_on(day=None):
	"""The general rate in force on ``day`` (today), or None before the first one known."""
	day = getdate(day)
	rate = None
	for start, value in RATES:
		if getdate(from_jalali(*start.split("/"))) <= day:
			rate = value
	return rate


def _percent(rate):
	return f"{flt(rate):g}".translate(PERSIAN_DIGITS) + "٪"


def titles(rate):
	"""{key: title} of the templates the seed makes at ``rate``."""
	return {
		"sales": f"فروش - {VAT} {_percent(rate)}",
		"export": f"صادرات - {EXEMPT}",
		"purchase": f"خرید - {VAT} {_percent(rate)}",
		"non_recoverable": f"خرید - {VAT} غیرقابل کسر {_percent(rate)}",
		"import": f"واردات - {VAT} در گمرک",
		"unregistered": f"خرید بدون {VAT}",
		"exempt": EXEMPT,
	}


def seed(company, accounts=None):
	"""Make the VAT templates and rules of ``company`` on its VAT role accounts; skipped when a role has no account."""
	from rahparvaz.accounting.charts.readiness import role_accounts

	roles = accounts or role_accounts(company)
	output, input_, cost = roles.get("VAT Output"), roles.get("VAT Input"), roles.get("VAT Non-recoverable")
	rate = rate_on()
	if not (output and input_ and cost and rate):
		return
	for category in TAX_CATEGORIES:
		if not frappe.db.exists("Tax Category", category):
			frappe.get_doc({"doctype": "Tax Category", "title": category}).insert(ignore_permissions=True)

	title = titles(rate)
	cost_center = frappe.db.get_value("Company", company, "cost_center")

	def row(account, description, **extra):
		return {
			"charge_type": "On Net Total",
			"account_head": account,
			"rate": rate,
			"description": description,
			"cost_center": cost_center,
			**extra,
		}

	purchase_row = {"category": "Total", "add_deduct_tax": "Add"}
	export = _template(company, SALES, title["export"], tax_category=FOREIGN)
	_template(company, SALES, title["sales"], [row(output, VAT)], is_default=1)
	imports = _template(company, PURCHASE, title["import"], tax_category=FOREIGN)
	unregistered = _template(company, PURCHASE, title["unregistered"], tax_category=UNREGISTERED)
	_template(company, PURCHASE, title["purchase"], [row(input_, VAT, **purchase_row)], is_default=1)
	_template(
		company,
		PURCHASE,
		title["non_recoverable"],
		[row(cost, f"{VAT} غیرقابل کسر", **purchase_row)],
	)
	_rule(company, "Sales", FOREIGN, sales_tax_template=export)
	_rule(company, "Purchase", FOREIGN, purchase_tax_template=imports)
	_rule(company, "Purchase", UNREGISTERED, purchase_tax_template=unregistered)
	if not frappe.db.exists(ITEM, {"company": company, "title": title["exempt"]}):
		frappe.get_doc(
			{
				"doctype": ITEM,
				"company": company,
				"title": title["exempt"],
				"taxes": [{"tax_type": output, "tax_rate": 0}, {"tax_type": input_, "tax_rate": 0}],
			}
		).insert(ignore_permissions=True)


def _template(company, doctype, title, taxes=(), **values):
	name = frappe.db.get_value(doctype, {"company": company, "title": title})
	if name:
		return name
	return (
		frappe.get_doc(
			{"doctype": doctype, "company": company, "title": title, "taxes": list(taxes), **values}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _rule(company, tax_type, category, **template):
	if frappe.db.exists("Tax Rule", {"company": company, "tax_type": tax_type, "tax_category": category}):
		return
	frappe.get_doc(
		{
			"doctype": "Tax Rule",
			"company": company,
			"tax_type": tax_type,
			"tax_category": category,
			"use_for_shopping_cart": 0,
			"priority": 1,
			**template,
		}
	).insert(ignore_permissions=True)


def default_rate(company, doctype, account):
	"""(template, rate of its row on ``account``) of the company's default template of ``doctype``; (None, None) without one."""
	template = frappe.db.get_value(doctype, {"company": company, "is_default": 1, "disabled": 0}, "name")
	if not template:
		return None, None
	child = "Sales Taxes and Charges" if doctype == SALES else "Purchase Taxes and Charges"
	rate = frappe.db.get_value(
		child, {"parent": template, "parenttype": doctype, "account_head": account}, "rate"
	)
	return template, rate
