"""Write the Rial after the amount ("۱۲۰,۰۰۰ ریال"), as Persian does, instead of before it.

Frappe puts a currency's symbol before the amount unless the Currency has symbol_on_right; in right-to-left text that
showed «ریال» on the right of the number. Both of Frappe's formatters (fmt_money and format_currency) read the flag, so
forms, lists, reports, the account tree and prints all follow it. accounting_import.rial_precision.configure sets it for
a new setup; this patch sets it once on an existing site. Only the IRR Currency record changes.
"""

import frappe


def execute():
	if frappe.db.exists("Currency", "IRR"):
		frappe.db.set_value("Currency", "IRR", "symbol_on_right", 1)
