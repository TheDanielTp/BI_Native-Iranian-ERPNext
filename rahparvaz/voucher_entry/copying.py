"""A new voucher, or rows for one, from an existing voucher.

Frappe's own Duplicate leaves out what should not be repeated, and with it the description of every row, which a person who
copies a voucher wants most. ``copy_voucher`` keeps the descriptions, the Tafsili accounts, the parties and the cost centers. It
leaves out what ties the original to other documents: references, cheques, the bill, a reversal, where it was imported from.
Nothing is saved: the form opens the copy, and saving it checks it as any voucher.
"""

import frappe
from frappe import _
from frappe.model import no_value_fields
from frappe.utils import cint, flt, getdate, nowdate

TABLES = ("accounts", "memorandum_accounts")
# What a copy keeps although Frappe's copy leaves it out: {table: fields}.
KEPT = {"accounts": ("user_remark", "debit", "credit"), "memorandum_accounts": ()}
AMOUNTS = {
	"accounts": (
		("debit_in_account_currency", "credit_in_account_currency"),
		("debit", "credit"),
	),
	"memorandum_accounts": (("debit", "credit"),),
}
# Links of the original to other documents that Frappe's copy keeps.
TIES = (
	"inter_company_journal_entry_reference",
	"reversal_of",
	"stock_entry",
	"process_deferred_accounting",
	"bill_no",
	"bill_date",
	"due_date",
)
# Types only a process makes (the depreciation run, the exchange revaluation): a person's copy is an ordinary voucher.
PROCESS_TYPES = (
	"Depreciation Entry",
	"Asset Disposal",
	"Exchange Rate Revaluation",
	"Exchange Gain Or Loss",
	"Deferred Revenue",
	"Deferred Expense",
)
IMPORT_FINGERPRINT = "accounting_import_fingerprint"


def copy_voucher(source, posting_date=None, keep_amounts=True, swap=False):
	"""An unsaved Journal Entry like ``source`` (a Journal Entry document)."""
	doc = frappe.copy_doc(source, ignore_no_copy=False)
	doc.docstatus = 0
	doc.posting_date = getdate(posting_date or nowdate())
	doc.naming_series = source.naming_series
	doc.user_remark = source.user_remark
	if cint(source.custom_remark):
		doc.remark = source.remark
	if doc.voucher_type in PROCESS_TYPES:
		doc.voucher_type = "Journal Entry"
	for fieldname in TIES:
		doc.set(fieldname, None)
	for table in TABLES:
		for row, original in zip(doc.get(table) or [], source.get(table) or [], strict=True):
			for fieldname in KEPT[table]:
				row.set(fieldname, original.get(fieldname))
			_set_amounts(row, AMOUNTS[table], keep_amounts, swap)
	doc.total_debit = sum(flt(row.debit) for row in doc.accounts)
	doc.total_credit = sum(flt(row.credit) for row in doc.accounts)
	doc.difference = flt(doc.total_debit - doc.total_credit, doc.precision("difference"))
	return doc


def _set_amounts(row, pairs, keep, swap):
	for debit, credit in pairs:
		if not keep:
			row.update({debit: 0, credit: 0})
		elif swap:
			row.update({debit: row.get(credit), credit: row.get(debit)})


def rows_of(source, keep_amounts=True, swap=False):
	"""{table: [row values]} of a voucher, to add to another one of the same company."""
	doc = copy_voucher(source, source.posting_date, keep_amounts, swap)
	return {table: [_values(row) for row in doc.get(table) or []] for table in TABLES}


def _values(row):
	return {
		field.fieldname: row.get(field.fieldname)
		for field in row.meta.fields
		if field.fieldtype not in no_value_fields and row.get(field.fieldname) not in (None, "")
	}


def drop_copied_fingerprint(doc, method=None):
	"""The correction of an imported voucher is no import: only the voucher the importer made has the import's unique mark.

	An amendment keeps the source voucher's number and year, but the mark can be on one document only.
	"""
	if doc.amended_from and doc.get(IMPORT_FINGERPRINT):
		original = frappe.db.get_value("Journal Entry", doc.amended_from, IMPORT_FINGERPRINT)
		if original == doc.get(IMPORT_FINGERPRINT):
			doc.set(IMPORT_FINGERPRINT, None)


def check_company(source, company):
	if source.company != company:
		frappe.throw(_("{0} is a voucher of another company.").format(source.name))
