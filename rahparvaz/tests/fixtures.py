"""Synthetic books for the app's tests: a company, Jalali fiscal years, journal entries.

Everything here is meant to be created inside an IntegrationTestCase, which rolls it back.
"""

from unittest.mock import patch

import frappe
from frappe.utils import add_days

from rahparvaz.accounting.document_kinds import OPENING_ENTRY
from rahparvaz.localization.calendar import from_jalali


def make_company(name, abbr):
	"""A company with ERPNext's Standard chart, in Rial."""
	if frappe.db.exists("Company", name):
		return name
	# Adding the company to the shared "Cash" Mode of Payment saves that record, which fails
	# on a site whose Mode of Payment still names a deleted company; tests don't need it.
	with patch("erpnext.setup.doctype.company.company.Company.set_mode_of_payment_account"):
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": name,
				"abbr": abbr,
				"default_currency": "IRR",
				"country": "Iran",
				"chart_of_accounts": "Standard",
			}
		).insert()
	return name


def make_jalali_year(name, year, companies=(), first_month=1):
	"""A fiscal year from month ``first_month`` of Jalali ``year`` to the day before it a year later.

	ERPNext only takes a year ending one Gregorian year after it starts unless it is marked
	short, and a Jalali year can be a day longer or shorter, so it is marked short.
	"""
	start = from_jalali(year, first_month, 1)
	end = add_days(from_jalali(year + 1, first_month, 1), -1)
	frappe.get_doc(
		{
			"doctype": "Fiscal Year",
			"year": name,
			"year_start_date": start,
			"year_end_date": end,
			"is_short_year": 1,
			"companies": [{"company": company} for company in companies],
		}
	).insert()
	return name


def ledger_account(company, **filters):
	"""The first ledger (non-group) account of the company matching the filters."""
	return frappe.db.get_value("Account", {"company": company, "is_group": 0, **filters}, order_by="lft")


def make_journal(company, posting_date, debit_account, credit_account, amount, voucher_type="Journal Entry"):
	"""A submitted two-line Journal Entry."""
	cost_center = frappe.get_cached_value("Company", company, "cost_center")
	entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": company,
			"posting_date": posting_date,
			"voucher_type": voucher_type,
			"is_opening": "Yes" if voucher_type == OPENING_ENTRY else "No",
			"accounts": [
				{"account": debit_account, "debit_in_account_currency": amount, "cost_center": cost_center},
				{"account": credit_account, "credit_in_account_currency": amount, "cost_center": cost_center},
			],
		}
	)
	entry.insert()
	entry.submit()
	return entry
