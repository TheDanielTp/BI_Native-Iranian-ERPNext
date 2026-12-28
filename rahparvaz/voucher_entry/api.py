"""Server calls of the voucher entry aids (public/js/voucher_entry.js). None of them saves anything."""

import base64
import binascii
import json

import frappe
from frappe import _
from frappe.utils import cint

from rahparvaz.memorandum.posting import LEDGER
from rahparvaz.voucher_entry import balances, copying, descriptions, sheet

VOUCHER = "Journal Entry"


def _account(account):
	if not frappe.db.exists("Account", account):
		frappe.throw(_("Account not found."))
	frappe.get_doc("Account", account).check_permission("read")


def _company_for_entry(company):
	frappe.get_doc("Company", company).check_permission("read")
	frappe.has_permission(VOUCHER, "create", throw=True)


def _source(name):
	source = frappe.get_doc(VOUCHER, name)
	source.check_permission("read")
	frappe.has_permission(VOUCHER, "create", throw=True)
	return source


@frappe.whitelist()
def get_row_balances(
	company, account, posting_date=None, voucher=None, party_type=None, party=None, leaves=None
):
	"""The balance panel's lines for a row, or None for a person who may not read the ledger."""
	_account(account)
	memorandum = cint(frappe.get_cached_value("Account", account, "is_memorandum"))
	if not frappe.has_permission(LEDGER if memorandum else "GL Entry", "read"):
		return None
	return balances.row_balances(
		company, account, posting_date, voucher, party_type, party, frappe.parse_json(leaves)
	)


@frappe.whitelist()
def get_standard_descriptions(account):
	_account(account)
	return descriptions.standard_descriptions(account)


@frappe.whitelist()
def copy_voucher(source, posting_date=None, keep_amounts=1, swap=0):
	"""An unsaved copy of a voucher, for the form to open."""
	return copying.copy_voucher(_source(source), posting_date, cint(keep_amounts), cint(swap))


@frappe.whitelist()
def get_voucher_rows(source, company, keep_amounts=1, swap=0):
	"""The rows of a voucher to pick from, with the names of their accounts and Tafsili accounts."""
	from rahparvaz.tafsili.leaves import leaf_labels

	document = _source(source)
	copying.check_company(document, company)
	rows = copying.rows_of(document, cint(keep_amounts), cint(swap))
	every = [row for table in rows.values() for row in table]
	leaves = [value for row in every for key, value in row.items() if _is_layer(key)]
	return {
		**rows,
		"leaf_labels": {name: f"{label.code} - {label.title}" for name, label in leaf_labels(leaves).items()},
	}


def _is_layer(fieldname):
	return fieldname.startswith("tafsili_") and fieldname != "tafsili_auto"


@frappe.whitelist()
def read_sheet(company, content):
	"""Check the rows of an Excel file (base64, not stored) and return them ready for the form."""
	_company_for_entry(company)
	return sheet.read(company, _sheet_rows(content))


def _sheet_rows(content):
	from zipfile import BadZipFile

	from frappe.core.api.file import get_max_file_size
	from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file
	from openpyxl.utils.exceptions import InvalidFileException

	# A data URL has its type before the comma.
	encoded = content.rsplit(",", 1)[-1]
	if len(encoded) * 3 // 4 > get_max_file_size():
		frappe.throw(_("The file is too large."))
	try:
		return read_xlsx_file_from_attached_file(fcontent=base64.b64decode(encoded, validate=True))
	except (binascii.Error, BadZipFile, InvalidFileException, KeyError, ValueError):
		frappe.throw(_("The file cannot be read. Choose an Excel file (.xlsx)."))


@frappe.whitelist(methods=["POST"])
def download_sheet(company, accounts=None, memorandum_accounts=None):
	"""The rows on the screen as a sheet; without rows, the empty sheet to fill."""
	from frappe.utils.xlsxutils import build_xlsx_response

	_company_for_entry(company)
	build_xlsx_response(sheet.write(company, _rows(accounts), _rows(memorandum_accounts)), _("Voucher Rows"))


def _rows(text):
	rows = json.loads(text) if text else []
	return [row for row in rows if isinstance(row, dict)]
