"""Auditable, presentation-only import of the Fund's code-only Excel ledger.

The source workbook is retained in the site's private files. Account titles and
root-type mappings created here are explicitly provisional; they are not a
replacement for the institution's authoritative chart of accounts.
"""

import hashlib
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import frappe
import jdatetime
from openpyxl import load_workbook

from rahparvaz.accounting.document_kinds import ensure_voucher_types
from rahparvaz.accounting_import.setup import create_import_custom_fields
from rahparvaz.accounting_import.source_kinds import FUND_SOURCE_KINDS, voucher_type_for


COMPANY = "موسسه صندوق پس انداز کارکنان راه آهن"
ABBR = "صندوق"
FISCAL_YEAR = "1403-1404 صندوق"
SOURCE = Path(frappe.get_site_path("private", "files", "اسناد حسابداری سال 14040331.xlsx"))
EXPECTED_SHA256 = "856814356fdb3b2825d2cf3c5b811b570cbff4837efe31dceac7734bd2a5958b"
ROOT_TYPES = {
    "1": "Asset",
    "2": "Asset",
    "3": "Liability",
    "5": "Liability",
    "6": "Equity",
    "7": "Income",
    "8": "Expense",
}
ROOT_TITLES = {
    "Asset": "دارایی‌ها",
    "Liability": "بدهی‌ها",
    "Equity": "حقوق مالکانه",
    "Income": "درآمدها",
    "Expense": "هزینه‌ها",
}


def _read_source():
    if not SOURCE.is_file():
        frappe.throw(f"The private source workbook is missing: {SOURCE}")
    digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    if digest != EXPECTED_SHA256:
        frappe.throw("The presentation source workbook has changed; import stopped.")
    book = load_workbook(SOURCE, read_only=True, data_only=True)
    try:
        if book.sheetnames != ["Sheet1"]:
            frappe.throw("Unexpected workbook sheets.")
        sheet = book.active
        expected_header = (
            "ردیف", "تاریخ", "سند", "رویداد", "معین", "شرح", "بدهکار", "بستانکار", "مانده"
        )
        if tuple(cell.value for cell in sheet[1]) != expected_header:
            frappe.throw("The source workbook columns have changed.")
        vouchers = defaultdict(list)
        codes = set()
        running = 0
        totals = [0, 0]
        for excel_row, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
            row_id, jalali_date, voucher, event, code, remark, debit, credit, balance = values
            if excel_row == 2 and not jalali_date and not code and not debit and not credit:
                continue  # Source's zero opening-balance marker, not a posting.
            if row_id != excel_row - 1 or not isinstance(debit, int) or not isinstance(credit, int):
                frappe.throw(f"Invalid source row {excel_row}.")
            if debit < 0 or credit < 0 or (debit > 0) == (credit > 0):
                frappe.throw(f"Invalid debit/credit on source row {excel_row}.")
            if not isinstance(code, str) or len(code) != 5 or not code.isdigit():
                frappe.throw(f"Invalid Moein code on source row {excel_row}.")
            if not isinstance(jalali_date, str):
                frappe.throw(f"Invalid date on source row {excel_row}.")
            try:
                year, month, day = map(int, jalali_date.split("/"))
                posting_date = jdatetime.date(year, month, day).togregorian()
            except (ValueError, TypeError) as exc:
                frappe.throw(f"Invalid Jalali date on source row {excel_row}: {exc}")
            if not date(2024, 6, 21) <= posting_date <= date(2025, 6, 21):
                frappe.throw(f"Date outside source fiscal year on row {excel_row}.")
            voucher = str(voucher)
            if vouchers[voucher] and vouchers[voucher][0][0] != posting_date:
                frappe.throw(f"Voucher {voucher} uses more than one posting date.")
            if balance != running + debit - credit:
                frappe.throw(f"Running balance mismatch on source row {excel_row}.")
            running = balance
            totals[0] += debit
            totals[1] += credit
            codes.add(code)
            vouchers[voucher].append((posting_date, code, str(remark or ""), debit, credit, excel_row, str(event)))
        if len(vouchers) != 1721 or len(codes) != 190 or sum(map(len, vouchers.values())) != 87487:
            frappe.throw(
                f"Workbook record counts differ from the reviewed source: "
                f"{len(vouchers)} vouchers, {len(codes)} codes, "
                f"{sum(map(len, vouchers.values()))} lines."
            )
        if totals != [265669486571788, 265669486571788] or running != 0:
            frappe.throw("Workbook control totals differ from the reviewed source.")
        for voucher, rows in vouchers.items():
            for memo in (False, True):
                selected = [row for row in rows if row[1].startswith("9") == memo]
                if sum(row[3] - row[4] for row in selected):
                    frappe.throw(f"Voucher {voucher} has an unbalanced {'memorandum' if memo else 'financial'} part.")
        return vouchers, codes
    finally:
        book.close()


def preview():
    vouchers, codes = _read_source()
    return {
        "company": COMPANY,
        "source_sha256": EXPECTED_SHA256,
        "fiscal_year": FISCAL_YEAR,
        "source_lines": sum(map(len, vouchers.values())),
        "vouchers": len(vouchers),
        "moein_codes": len(codes),
        "financial_lines": sum(not row[1].startswith("9") for rows in vouchers.values() for row in rows),
        "memorandum_lines": sum(row[1].startswith("9") for rows in vouchers.values() for row in rows),
    }


def _account(doctype, code, title, parent=None, root_type=None, is_group=False):
    code_field = "account_code" if doctype == "Memorandum Account" else "account_number"
    parent_field = "parent_memorandum_account" if doctype == "Memorandum Account" else "parent_account"
    existing = frappe.db.get_value(doctype, {"company": COMPANY, code_field: code}, "name")
    if existing:
        return existing
    values = {"doctype": doctype, "company": COMPANY, "account_name": title,
              code_field: code, parent_field: parent, "is_group": int(is_group)}
    if doctype == "Account":
        values.update(root_type=root_type, account_currency="IRR")
    doc = frappe.get_doc(values)
    doc.insert(ignore_permissions=True)
    return doc.name


def prepare():
    """Create only isolated presentation masters after a full source preflight."""
    vouchers, codes = _read_source()
    if not frappe.db.exists("Company", COMPANY):
        previous = getattr(frappe.local.flags, "ignore_chart_of_accounts", False)
        frappe.local.flags.ignore_chart_of_accounts = True
        try:
            frappe.get_doc({"doctype": "Company", "company_name": COMPANY, "abbr": ABBR,
                            "country": "Iran", "default_currency": "IRR", "website": "https://psrai.ir/"}).insert(ignore_permissions=True)
        finally:
            frappe.local.flags.ignore_chart_of_accounts = previous
    elif frappe.db.get_value("Company", COMPANY, "abbr") != ABBR:
        frappe.throw("A company with this name but a different abbreviation already exists.")

    if not frappe.db.exists("Fiscal Year", FISCAL_YEAR):
        # 1403 is a Jalali leap year: this period is 366 days. ERPNext's flag
        # bypasses its Gregorian 365-day validation despite its misleading name.
        frappe.get_doc({"doctype": "Fiscal Year", "year": FISCAL_YEAR,
                        "year_start_date": "2024-06-21", "year_end_date": "2025-06-21",
                        "is_short_year": 1, "companies": [{"company": COMPANY}]}).insert(ignore_permissions=True)

    # Existing Nowruz-based year 1404-1405 overlaps the Fund's final quarter.
    # Preserve it for every already-configured company, but do not let it
    # supersede this company's explicitly assigned July-to-June year.
    overlapping = frappe.get_doc("Fiscal Year", "1404-1405")
    if not overlapping.companies:
        existing_users = frappe.db.sql_list(
            """select distinct company from `tabGL Entry`
               where posting_date between %s and %s and is_cancelled = 0""",
            (overlapping.year_start_date, overlapping.year_end_date),
        )
        if not existing_users or COMPANY in existing_users:
            frappe.throw("Cannot safely scope the pre-existing overlapping fiscal year.")
        for other in existing_users:
            overlapping.append("companies", {"company": other})
        overlapping.save(ignore_permissions=True)
    elif COMPANY in {row.company for row in overlapping.companies}:
        frappe.throw("The Fund is assigned to a conflicting Nowruz-based fiscal year.")

    roots = {}
    for root_type, title in ROOT_TITLES.items():
        roots[root_type] = frappe.db.get_value(
            "Account", {"company": COMPANY, "root_type": root_type,
                        "parent_account": ("is", "not set")}, "name")
        if not roots[root_type]:
            root = frappe.get_doc({"doctype": "Account", "company": COMPANY,
                                   "account_name": title, "is_group": 1,
                                   "root_type": root_type, "account_currency": "IRR",
                                   "report_type": "Profit and Loss" if root_type in ("Income", "Expense") else "Balance Sheet"})
            root.flags.ignore_mandatory = True
            roots[root_type] = root.insert(ignore_permissions=True).name

    names = {}
    for digit in sorted({code[0] for code in codes}):
        if digit == "9":
            names[digit] = _account("Memorandum Account", digit, f"گروه {digit}", is_group=True)
        else:
            root_type = ROOT_TYPES.get(digit)
            if not root_type:
                frappe.throw(f"No provisional root mapping for code prefix {digit}.")
            names[digit] = _account("Account", digit, f"گروه {digit}", roots[root_type], root_type, True)
    for prefix in sorted({code[:3] for code in codes}):
        is_memo = prefix.startswith("9")
        doctype = "Memorandum Account" if is_memo else "Account"
        names[prefix] = _account(doctype, prefix, f"کل {prefix}", names[prefix[0]],
                                 ROOT_TYPES.get(prefix[0]), True)
    for code in sorted(codes):
        is_memo = code.startswith("9")
        doctype = "Memorandum Account" if is_memo else "Account"
        names[code] = _account(doctype, code, f"معین {code}", names[code[:3]],
                               ROOT_TYPES.get(code[0]))
    create_import_custom_fields()
    frappe.db.commit()
    return {**preview(), "company_abbr": ABBR, "created_account_codes": len(codes),
            "root_type_mapping": ROOT_TYPES}


def import_vouchers(start=0, count=25):
    """Import a bounded, idempotent voucher slice; rerun safely after failure."""
    vouchers, codes = _read_source()
    if not frappe.db.exists("Company", COMPANY) or not frappe.db.exists("Fiscal Year", FISCAL_YEAR):
        frappe.throw("Run prepare() before importing vouchers.")
    ensure_voucher_types()
    numbers = sorted(vouchers, key=lambda number: (number == "0", int(number)))
    start, count = int(start), int(count)
    selected = numbers[start:start + count]
    financial_accounts = {
        row.account_number: row.name for row in frappe.get_all("Account",
            filters={"company": COMPANY, "is_group": 0}, fields=["account_number", "name"], limit_page_length=0)
    }
    memorandum_accounts = {
        row.account_code: row.name for row in frappe.get_all("Memorandum Account",
            filters={"company": COMPANY, "is_group": 0}, fields=["account_code", "name"], limit_page_length=0)
    }
    if (set(financial_accounts) | set(memorandum_accounts)) != codes:
        frappe.throw("The provisional chart does not exactly match the source Moein codes.")
    cost_center = frappe.db.get_value("Company", COMPANY, "cost_center")
    created = []
    reused = []
    pending = []
    for number in selected:
        rows = vouchers[number]
        posting_date = rows[0][0]
        financial_rows = [row for row in rows if not row[1].startswith("9")]
        memorandum_rows = [row for row in rows if row[1].startswith("9")]
        fingerprint = hashlib.sha256(
            f"{EXPECTED_SHA256}\x1fFund\x1f{number}".encode()
        ).hexdigest()
        journal_row = frappe.db.get_value("Journal Entry", {
            "company": COMPANY, "accounting_import_fingerprint": fingerprint,
        }, ["name", "docstatus"], as_dict=True)
        if journal_row and journal_row.docstatus == 2:
            frappe.throw(f"Imported Fund voucher {number} was cancelled; refusing to recreate it.")
        journal = journal_row.name if journal_row and journal_row.docstatus == 1 else None
        memo = frappe.db.get_value("Memorandum Voucher", {
            "company": COMPANY, "source_voucher_key": number,
            "docstatus": 1}, "name")
        if (not financial_rows or journal) and (not memorandum_rows or memo):
            reused.append(number)
            continue
        if financial_rows and journal_row and journal_row.docstatus == 0:
            _validate_draft(journal_row.name, financial_rows, financial_accounts)
            draft = frappe.get_doc("Journal Entry", journal_row.name)
            if draft.is_locked:
                pending.append(number)
                continue
            draft._submit()  # ERPNext's submit() queues journals with >100 lines.
            journal = draft.name
        elif financial_rows and not journal:
            source_kind = "Closing" if number == "0" else "Presentation Excel"
            doc = frappe.get_doc({"doctype": "Journal Entry",
                "voucher_type": voucher_type_for(FUND_SOURCE_KINDS, source_kind),
                "company": COMPANY, "posting_date": posting_date,
                "title": f"سند منبع {number}", "user_remark": f"ورود نمایشی از فایل اسناد حسابداری، سند {number}",
                "accounting_import_source_key": number,
                "accounting_import_voucher_number": number,
                "accounting_import_fiscal_year": FISCAL_YEAR,
                "accounting_import_source_kind": source_kind,
                "accounting_import_fingerprint": fingerprint})
            for _, code, remark, debit, credit, excel_row, _event in financial_rows:
                doc.append("accounts", {"account": financial_accounts[code],
                    "debit_in_account_currency": debit, "credit_in_account_currency": credit,
                    "exchange_rate": 1, "cost_center": cost_center, "user_remark": remark,
                    "accounting_import_source_line_key": str(excel_row)})
            doc.insert(ignore_permissions=True)
            doc._submit()  # Keep source order; do not leave large vouchers queued as drafts.
            journal = doc.name
        if memorandum_rows and not memo:
            doc = frappe.get_doc({"doctype": "Memorandum Voucher", "company": COMPANY,
                "posting_date": posting_date, "title": f"سند انتظامی منبع {number}",
                "source_journal_entry": journal, "source_voucher_number": number,
                "source_voucher_key": number, "source_kind": "Closing" if number == "0" else "Presentation Excel"})
            for _, code, remark, debit, credit, excel_row, _event in memorandum_rows:
                doc.append("lines", {"memorandum_account": memorandum_accounts[code],
                    "debit": debit, "credit": credit, "remark": remark,
                    "source_line_key": str(excel_row)})
            doc.insert(ignore_permissions=True)
            doc.submit()
        frappe.db.commit()
        created.append(number)
        if len(created) % 10 == 0:
            print(f"Imported {len(created)} vouchers in slice starting {start}; last source voucher {number}", flush=True)
    return {"start": start, "count": len(selected), "created": created, "reused": reused,
            "pending": pending,
            "next_start": start + len(selected), "total_vouchers": len(numbers)}


def _validate_draft(name, source_rows, accounts):
    actual = frappe.get_all(
        "Journal Entry Account", filters={"parent": name},
        fields=["account", "debit_in_account_currency", "credit_in_account_currency",
                "accounting_import_source_line_key"], limit_page_length=0,
    )
    expected = {
        str(row[5]): (accounts[row[1]], Decimal(row[3]), Decimal(row[4]))
        for row in source_rows
    }
    if len(actual) != len(expected):
        frappe.throw(f"Draft {name} no longer matches source line count.")
    for line in actual:
        key = line.accounting_import_source_line_key
        if key not in expected:
            frappe.throw(f"Draft {name} has an unexpected source row.")
        account, debit, credit = expected.pop(key)
        if (line.account != account or Decimal(str(line.debit_in_account_currency or 0)) != debit
                or Decimal(str(line.credit_in_account_currency or 0)) != credit):
            frappe.throw(f"Draft {name} has been changed since import.")
    if expected:
        frappe.throw(f"Draft {name} is missing source rows.")


def reconcile():
    """Compare source line counts and totals with submitted presentation postings."""
    vouchers, _ = _read_source()
    expected = defaultdict(lambda: [0, 0, 0])
    for rows in vouchers.values():
        for row in rows:
            bucket = "memorandum" if row[1].startswith("9") else "financial"
            expected[bucket][0] += 1
            expected[bucket][1] += row[3]
            expected[bucket][2] += row[4]
    posted = {}
    for bucket, doctype, child, amount_fields, parent_field in (
        ("financial", "Journal Entry", "Journal Entry Account", ("debit_in_account_currency", "credit_in_account_currency"), "parent"),
        ("memorandum", "Memorandum Voucher", "Memorandum Voucher Line", ("debit", "credit"), "parent"),
    ):
        docs = frappe.get_all(doctype, filters={"company": COMPANY, "docstatus": 1}, pluck="name", limit_page_length=0)
        totals = [0, 0, 0]
        for name in docs:
            for row in frappe.get_all(child, filters={parent_field: name}, fields=list(amount_fields), limit_page_length=0):
                totals[0] += 1
                totals[1] += int(row[amount_fields[0]])
                totals[2] += int(row[amount_fields[1]])
        posted[bucket] = {"vouchers": len(docs), "lines": totals[0], "debit": totals[1], "credit": totals[2]}
    errors = [bucket for bucket in expected if expected[bucket] != [posted[bucket]["lines"], posted[bucket]["debit"], posted[bucket]["credit"]]]
    return {"expected": dict(expected), "posted": posted, "errors": errors}
