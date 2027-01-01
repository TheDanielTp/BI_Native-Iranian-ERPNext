"""Remove what early experiments and removed models left in the database (audit, step 10).

Each step checks first, so a site without the leftovers is not touched and a second run finds nothing. Nothing here changes a
voucher, an account or a ledger row:

* tables of DocTypes that were made on screen as a trial and deleted again;
* columns of accounting dimensions tried out before the Tafsili layers, and of the first Veresk import. A column goes only
  when no field uses it and it holds nothing in any row;
* settings of the old memorandum DocTypes, two ad-hoc translations the app ships itself and one for a deleted DocType;
* the empty section that carried the Tafsili tables on Account, the empty module "Accounting", three private number cards;
* accounts of a mode of payment for a company that no longer exists. They stop ERPNext from creating a company.
"""

import frappe

from rahparvaz.setup import custom_fields

TRIAL_DOCTYPES = ("Detail Account", "Detail Account Type", "Tafsili 1", "Tafsili Account", "Tashilat")
OLD_COLUMNS = (
	"تسهیلات_و_اعتبارات",
	"تفصیلی_1",
	"tafsili_account",
	"veresk_key",
	"veresk_det_key",
	"veresk_det2_key",
)
OLD_MEMORANDUM = ("Memorandum Voucher", "Memorandum Voucher Line")
SHIPPED_TRANSLATIONS = {"Accounts Setup": "حساب‌ها", "Dr": "بد"}
NUMBER_CARDS = {
	"Sum of Debit": "Iranian Accounting Ledger",
	"Sum of Opening_debit": "Trial Balance",
	"Sum of Period_0": "Iranian Profit and Loss Statement",
}
MODULE = "Accounting"


def execute():
	drop_trial_tables()
	drop_old_columns()
	delete_old_settings()
	delete_old_section()
	delete_module()
	delete_number_cards()
	delete_accounts_of_missing_companies()
	frappe.clear_cache()


def drop_trial_tables():
	for doctype in TRIAL_DOCTYPES:
		if not frappe.db.exists("DocType", doctype):
			frappe.db.sql_ddl(f"drop table if exists `tab{doctype}`")


def drop_old_columns():
	for table, columns in old_columns().items():
		unused = [column for column in columns if is_unused(table, column)]
		if unused:
			frappe.db.sql_ddl(
				f"alter table `{table}` " + ", ".join(f"drop column `{name}`" for name in unused)
			)
			frappe.client_cache.delete_value(f"table_columns::{table}")


def old_columns():
	"""``{table: its old columns}``, for the tables of a DocType."""
	found = {}
	for table, column in frappe.db.sql(
		"""select table_name, column_name from information_schema.columns
		where table_schema = database() and column_name in %s""",
		(OLD_COLUMNS,),
	):
		if table.startswith("tab") and frappe.db.exists("DocType", table[3:]):
			found.setdefault(table, []).append(column)
	return found


def is_unused(table, column):
	"""No field has this name and no row holds a value."""
	doctype = table[3:]
	if frappe.db.exists("DocField", {"parent": doctype, "fieldname": column}) or frappe.db.exists(
		"Custom Field", {"dt": doctype, "fieldname": column}
	):
		return False
	return not frappe.db.sql(f"select 1 from `{table}` where ifnull(`{column}`, '') != '' limit 1")


def delete_old_settings():
	for doctype in OLD_MEMORANDUM:
		if not frappe.db.exists("DocType", doctype):
			frappe.db.delete("Property Setter", {"doc_type": doctype})
	if not frappe.db.exists("DocType", "Detail Account"):
		delete_all("Translation", {"source_text": "Detail Account", "language": "fa"})
	for source, translated in SHIPPED_TRANSLATIONS.items():
		delete_all("Translation", {"source_text": source, "translated_text": translated, "language": "fa"})


def delete_old_section():
	"""The Tafsili tables first get their new place; then the section is empty."""
	custom_fields.create(custom_fields.tafsili_account_tables())
	delete_all("Custom Field", {"dt": "Account", "fieldname": "tafsili_rules_section"})


def delete_module():
	"""Only the record: the app no longer lists the module, so Frappe does not look for its files."""
	if frappe.db.get_value("Module Def", MODULE, "app_name") != "rahparvaz":
		return
	linked = [
		doctype
		for doctype in (
			"DocType",
			"Report",
			"Custom Field",
			"Property Setter",
			"Workspace",
			"Page",
			"Print Format",
		)
		if frappe.db.exists(doctype, {"module": MODULE})
	]
	if not linked:
		delete_all("Module Def", {"name": MODULE})


def delete_number_cards():
	for card, report in NUMBER_CARDS.items():
		used = frappe.db.exists("Workspace Number Card", {"number_card_name": card}) or frappe.db.exists(
			"Number Card Link", {"card": card}
		)
		if not used:
			delete_all("Number Card", {"name": card, "report_name": report, "is_public": 0, "is_standard": 0})


def delete_accounts_of_missing_companies():
	companies = frappe.get_all("Company", pluck="name")
	if companies:
		frappe.db.delete("Mode of Payment Account", {"company": ("not in", companies)})


def delete_all(doctype, filters):
	for name in frappe.get_all(doctype, filters=filters, pluck="name"):
		frappe.delete_doc(doctype, name, ignore_permissions=True)
