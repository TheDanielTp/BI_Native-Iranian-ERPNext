"""Preserve adequate integer range for large Rial journal and GL amounts.

Frappe's default DECIMAL(21,9) has only twelve digits before the decimal
point. This site has valid whole-Rial vouchers larger than that. Keep nine
storage decimal places for compatibility while widening the integer range.
"""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter


AMOUNT_COLUMNS = {
    "tabJournal Entry": ("difference", "total_amount", "total_credit", "total_debit", "write_off_amount"),
    "tabJournal Entry Account": ("credit", "credit_in_account_currency", "debit", "debit_in_account_currency"),
    "tabGL Entry": (
        "credit", "credit_in_account_currency", "credit_in_reporting_currency",
        "credit_in_transaction_currency", "debit", "debit_in_account_currency",
        "debit_in_reporting_currency", "debit_in_transaction_currency",
    ),
    "tabJournal Entry Memorandum Account": ("credit", "debit"),
    "tabMemorandum Ledger Entry": ("credit", "debit"),
}


def ensure_accounting_capacity():
    """Persist field lengths, then widen storage without changing scale."""
    changed = {}
    for table, columns in AMOUNT_COLUMNS.items():
        doctype = table.removeprefix("tab")
        for column in columns:
            setter = frappe.db.get_value("Property Setter", {
                "doc_type": doctype, "field_name": column, "property": "length",
            }, "value")
            if setter is None:
                make_property_setter(doctype, column, "length", "30", "Int")
            elif str(setter) != "30":
                frappe.throw(f"Conflicting monetary field length: {doctype}.{column}={setter}")
        current = {
            row[0]: (row[1].lower(), row[2], str(row[3] or ""))
            for row in frappe.db.sql(
                """select column_name, column_type, is_nullable, column_default
                   from information_schema.columns
                   where table_schema = database() and table_name = %s
                     and column_name in ({})""".format(",".join(["%s"] * len(columns))),
                (table, *columns),
            )
        }
        if set(current) != set(columns):
            frappe.throw(f"Monetary schema is missing expected columns on {table}.")
        to_widen = []
        for column in columns:
            dtype, nullable, default = current[column]
            if dtype == "decimal(30,9)":
                continue
            if dtype != "decimal(21,9)" or nullable != "NO" or not default.startswith("0"):
                frappe.throw(f"Unexpected monetary column definition: {table}.{column}: {current[column]}")
            to_widen.append(column)
        if to_widen:
            definitions = ", ".join(
                f"MODIFY COLUMN `{column}` DECIMAL(30,9) NOT NULL DEFAULT 0" for column in to_widen
            )
            # DDL commits implicitly; Frappe refuses it with writes pending (new Property Setters).
            frappe.db.commit()
            frappe.db.sql(f"ALTER TABLE `{table}` {definitions}")
            changed[table] = to_widen
    frappe.db.commit()
    return changed
