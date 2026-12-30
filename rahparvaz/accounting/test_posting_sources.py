"""Posting sources of an account (HK-A6), on synthetic books.

Run with ``bench --site <site> run-tests --module rahparvaz.accounting.test_posting_sources``; everything is created inside the
test and rolled back.
"""

from unittest.mock import patch

import frappe
from erpnext.accounts.doctype.journal_entry.journal_entry import make_reverse_journal_entry
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, cint

from rahparvaz.accounting import posting_sources as ps
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.register import lock
from rahparvaz.register.core import ENTRY
from rahparvaz.setup.property_setters import ensure_voucher_types
from rahparvaz.tests.fixtures import ledger_account, make_company, make_jalali_year

COMPANY, ABBR = "_Test Rahparvaz Sources", "_TRPS"
YEAR, NEXT_YEAR = "_Test RP Sources 1469", "_Test RP Sources 1470"
CLERK = "zz.sources.clerk@example.com"


def restrict(account, *sources):
	"""Let only ``sources`` post to the account, set on the account itself."""
	doc = frappe.get_doc("Account", account)
	doc.set(ps.RESTRICT_FIELD, 1)
	for source, fieldname in ps.SOURCE_FIELDS.items():
		doc.set(fieldname, int(source in sources))
	doc.save()
	return doc


def settings(account):
	row = frappe.db.get_value("Account", account, [*ps.INHERITED_FIELDS, ps.OWN_FIELD], as_dict=True)
	return cint(row[ps.RESTRICT_FIELD]), ps.allowed_sources(row), cint(row[ps.OWN_FIELD])


class SourcesCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_voucher_types()
		frappe.db.set_single_value("Voucher Register Settings", "enabled", 1)
		make_company(COMPANY, ABBR)
		make_jalali_year(YEAR, 1469, [COMPANY])
		cls.date = from_jalali(1469, 3, 10)
		cls.cash = ledger_account(COMPANY, account_type="Cash")
		cls.equity = ledger_account(COMPANY, root_type="Equity")
		cls.expense = ledger_account(COMPANY, root_type="Expense", account_type="")
		cls.cost_center = frappe.get_cached_value("Company", COMPANY, "cost_center")
		if not frappe.db.exists("User", CLERK):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": CLERK,
					"first_name": "Zz Clerk",
					"send_welcome_email": 0,
					"roles": [{"role": "Accounts User"}],
				}
			).insert(ignore_permissions=True)

	def setUp(self):
		frappe.db.savepoint("posting_sources")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.flags.in_import = False
		frappe.flags.register_reason = None
		frappe.db.rollback(save_point="posting_sources")
		frappe.clear_document_cache("Account")
		frappe.clear_messages()

	def journal(self, debit=None, credit=None, amount=100, submit=True, rows=1, flags=None, **values):
		entry = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": COMPANY,
				"voucher_type": "Journal Entry",
				"posting_date": self.date,
				**values,
			}
		)
		for _row in range(rows):
			for account, side in ((debit or self.cash, "debit"), (credit or self.equity, "credit")):
				entry.append(
					"accounts",
					{
						"account": account,
						f"{side}_in_account_currency": amount,
						"cost_center": self.cost_center,
					},
				)
		entry.flags.update(flags or {})
		entry.insert()
		if submit:
			entry.submit()
		return entry

	def payment(self, amount=100):
		supplier = frappe.db.get_value("Supplier", {"disabled": 0}) or (
			frappe.get_doc({"doctype": "Supplier", "supplier_name": "Zz Sources Supplier"}).insert().name
		)
		payment = frappe.get_doc(
			{
				"doctype": "Payment Entry",
				"payment_type": "Pay",
				"company": COMPANY,
				"posting_date": self.date,
				"party_type": "Supplier",
				"party": supplier,
				"paid_from": self.cash,
				"paid_to": ledger_account(COMPANY, account_type="Payable"),
				"paid_amount": amount,
				"received_amount": amount,
				"source_exchange_rate": 1,
				"target_exchange_rate": 1,
			}
		)
		payment.insert()
		payment.submit()
		return payment

	def refused(self, call, text="takes postings only from"):
		"""A request rolls a refused submit back; a test does it with a savepoint."""
		frappe.db.savepoint("refused_source")
		with self.assertRaisesRegex(frappe.ValidationError, text) as caught:
			call()
		frappe.db.rollback(save_point="refused_source")
		return str(caught.exception)


class TestSettings(SourcesCase):
	def test_accounts_below_follow_until_one_has_its_own(self):
		group = frappe.db.get_value("Account", self.cash, "parent_account")
		other = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"company": COMPANY,
					"account_name": "Zz Petty Cash",
					"parent_account": group,
				}
			)
			.insert()
			.name
		)
		restrict(group, ps.TREASURY)
		self.assertEqual(settings(self.cash), (1, [ps.TREASURY], 0))
		self.assertEqual(settings(group)[2], 1)

		restrict(other, ps.TREASURY, ps.MANUAL)
		self.assertEqual(settings(other), (1, [ps.MANUAL, ps.TREASURY], 1))
		restrict(group, ps.TREASURY, ps.SALES)
		self.assertEqual(settings(self.cash)[1], [ps.TREASURY, ps.SALES])
		self.assertEqual(settings(other)[1], [ps.MANUAL, ps.TREASURY])

		doc = frappe.get_doc("Account", other)
		doc.set(ps.OWN_FIELD, 0)
		doc.save()
		self.assertEqual(settings(other), (1, [ps.TREASURY, ps.SALES], 0))

	def test_an_account_can_be_free_under_a_restricted_group(self):
		restrict(frappe.db.get_value("Account", self.cash, "parent_account"), ps.TREASURY)
		doc = frappe.get_doc("Account", self.cash)
		doc.set(ps.OWN_FIELD, 1)
		doc.set(ps.RESTRICT_FIELD, 0)
		doc.save()
		# The ticks go with the restriction.
		self.assertEqual(settings(self.cash), (0, [], 1))
		self.journal()

	def test_a_new_account_takes_its_parents(self):
		group = frappe.db.get_value("Account", self.cash, "parent_account")
		restrict(group, ps.TREASURY)
		new = frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": "Zz New Cash",
				"parent_account": group,
			}
		).insert()
		self.assertEqual(settings(new.name), (1, [ps.TREASURY], 0))

	def test_the_settings_are_not_a_change_of_the_chart(self):
		from rahparvaz.financial_reporting.inheritance import allow_classification_in_child_company

		doc = frappe.get_doc("Account", self.cash)
		doc._doc_before_save = frappe.get_doc("Account", self.cash)
		doc.set(ps.RESTRICT_FIELD, 1)
		doc.set(ps.SOURCE_FIELDS[ps.TREASURY], 1)
		doc.set(ps.OWN_FIELD, 1)
		allow_classification_in_child_company(doc)
		self.assertTrue(doc.flags.ignore_root_company_validation)

	def test_the_section_holds_its_own_fields_only(self):
		section, found = None, {}
		for field in frappe.get_meta("Account").fields:
			if field.fieldtype == "Section Break":
				section = field.fieldname
			elif not field.hidden:
				found.setdefault(section, set()).add(field.fieldname)
		self.assertEqual(
			found["rahparvaz_sources_section"],
			{*ps.INHERITED_FIELDS, ps.OWN_FIELD, "rahparvaz_sources_column"},
		)
		self.assertEqual(
			found["rahparvaz_standard_descriptions_section"], {"rahparvaz_standard_descriptions"}
		)


class TestSourceOfAJournalEntry(SourcesCase):
	"""What the part of the system that made an entry leaves on it."""

	def source(self, header=None, row=None, **values):
		entry = self.journal(self.expense, submit=False, **values)
		if header:
			frappe.db.set_value("Journal Entry", entry.name, header)
		if row:
			frappe.db.set_value("Journal Entry Account", entry.accounts[0].name, row)
		return ps.journal_sources([entry.name])[entry.name]

	def test_an_entry_without_a_mark_was_entered_by_hand(self):
		self.assertEqual(self.source(), ps.MANUAL)
		self.assertEqual(self.source({"voucher_type": "Bank Entry"}), ps.MANUAL)
		# Settling an invoice by hand names it too.
		self.assertEqual(self.source(row={"reference_type": "Sales Invoice"}), ps.MANUAL)

	def test_documents_named_on_the_rows(self):
		for reference, source in {
			"Asset": ps.ASSETS,
			"Payroll Entry": ps.PAYROLL,
			"Employee Advance": ps.PAYROLL,
			"Invoice Discounting": ps.TREASURY,
		}.items():
			with self.subTest(reference):
				self.assertEqual(self.source(row={"reference_type": reference}), source)

	def test_rows_from_two_parts_of_the_system_are_by_hand(self):
		entry = self.journal(self.expense, submit=False)
		for row, reference in zip(entry.accounts, ("Asset", "Payroll Entry"), strict=True):
			frappe.db.set_value("Journal Entry Account", row.name, "reference_type", reference)
		self.assertEqual(ps.journal_sources([entry.name])[entry.name], ps.MANUAL)

	def test_a_cheque_step(self):
		self.assertEqual(self.source(row={"cheque": "Zz cheque"}), ps.TREASURY)

	def test_entries_the_system_makes(self):
		for header in (
			{"voucher_type": "Opening Entry"},
			{"is_opening": "Yes"},
			{"voucher_type": "Closing Entry"},
			{"voucher_type": "Account Closing Entry"},
			{"is_system_generated": 1},
			# An imported opening is an opening.
			{"voucher_type": "Opening Entry", ps.FINGERPRINT: "zz-fingerprint"},
		):
			with self.subTest(header):
				self.assertEqual(self.source(header), ps.SYSTEM)

	def test_an_imported_voucher(self):
		self.assertEqual(self.source({ps.FINGERPRINT: "zz-fingerprint"}), ps.IMPORTED)
		self.assertFalse(ps.is_outside(ps.IMPORTED, []))

	def test_a_revaluation_needs_its_document(self):
		kind = {"voucher_type": "Exchange Rate Revaluation"}
		self.assertEqual(self.source(kind), ps.MANUAL)
		self.assertEqual(self.source(kind, {"reference_type": "Exchange Rate Revaluation"}), ps.SYSTEM)

	def test_types_made_for_one_part(self):
		self.assertEqual(self.source({"voucher_type": "Deferred Revenue"}), ps.SALES)
		self.assertEqual(self.source({"voucher_type": "Deferred Expense"}), ps.PURCHASE)
		self.assertEqual(self.source({"voucher_type": "Periodic Accounting Entry"}), ps.STOCK)

	def test_a_year_end_voucher(self):
		entry = self.journal(self.expense, submit=False)
		frappe.get_doc(
			{
				"doctype": "Year End Step",
				"parent": "Zz closing",
				"parenttype": "Year End Closing",
				"parentfield": "steps",
				"voucher_type": "Journal Entry",
				"voucher_no": entry.name,
			}
		).db_insert()
		self.assertEqual(ps.journal_sources([entry.name])[entry.name], ps.SYSTEM)

	def test_a_reversal_belongs_where_its_original_does(self):
		original = self.journal(self.expense)
		self.assertEqual(self.source({"reversal_of": original.name}), ps.MANUAL)
		frappe.db.set_value(
			"Journal Entry Account", original.accounts[0].name, "reference_type", "Payroll Entry"
		)
		self.assertEqual(self.source({"reversal_of": original.name}), ps.PAYROLL)

	def test_another_app_names_its_own_documents(self):
		hooks = {
			"rahparvaz_posting_journal_links": {"cheque_no": ["payroll"]},
			"rahparvaz_posting_doctypes": {"Loan Disbursement": ["treasury"]},
		}
		real = frappe.get_hooks

		def get_hooks(hook=None, *args, **kwargs):
			return hooks[hook] if hook in hooks else real(hook, *args, **kwargs)

		with patch.object(frappe, "get_hooks", get_hooks):
			self.assertEqual(self.source({"cheque_no": "PAY-1"}), ps.PAYROLL)
			self.assertEqual(ps.doctype_source("Loan Disbursement"), ps.TREASURY)
			self.assertEqual(ps.doctype_source("Payment Entry"), ps.TREASURY)
			self.assertEqual(ps.doctype_source("Zz Unknown"), ps.OTHER)
			hooks["rahparvaz_posting_doctypes"] = {"Loan Disbursement": ["treasurry"]}
			with self.assertRaisesRegex(frappe.ValidationError, "treasurry"):
				ps.doctype_source("Loan Disbursement")

	def test_every_source_has_a_label_and_a_field(self):
		self.assertEqual({*ps.SOURCES, *ps.ALWAYS}, set(ps.LABELS))
		mapped = {
			*ps.DOCTYPE_SOURCES.values(),
			*ps.REFERENCE_SOURCES.values(),
			*ps.TYPE_SOURCES.values(),
		}
		self.assertLessEqual(mapped, set(ps.LABELS))


class TestCheck(SourcesCase):
	def test_without_a_restriction_everything_posts(self):
		self.assertEqual(self.journal().docstatus, 1)

	def test_cash_only_from_receipts_and_payments(self):
		restrict(self.cash, ps.TREASURY)
		message = self.refused(self.journal)
		self.assertIn(self.cash, message)
		self.assertIn(ps.LABELS[ps.TREASURY], message)
		self.assertIn(ps.LABELS[ps.MANUAL], message)
		self.assertEqual(self.payment().docstatus, 1)

	def test_a_payment_is_refused_where_only_vouchers_by_hand_post(self):
		restrict(self.cash, ps.MANUAL)
		self.assertEqual(self.journal().docstatus, 1)
		self.refused(self.payment)

	def test_only_the_restricted_account_is_named(self):
		restrict(self.cash, ps.TREASURY)
		restrict(self.equity, ps.MANUAL)
		message = self.refused(self.journal)
		self.assertIn(self.cash, message)
		self.assertNotIn(self.equity, message)

	def test_nothing_ticked_leaves_openings_and_closings(self):
		restrict(self.equity)
		self.assertIn(ps.LABELS[ps.SYSTEM], self.refused(self.journal))
		self.journal(voucher_type="Opening Entry", is_opening="Yes")
		self.journal(flags={"from_year_end": True})

	def test_an_import_is_not_checked(self):
		restrict(self.cash, ps.TREASURY)
		frappe.flags.in_import = True
		self.assertEqual(self.journal().docstatus, 1)

	def test_older_vouchers_can_be_cancelled(self):
		entry = self.journal()
		restrict(self.cash, ps.TREASURY)
		entry.reload()
		entry.cancel()
		self.assertEqual(entry.docstatus, 2)

	def test_a_reversal_by_hand_of_a_voucher_by_hand_is_refused(self):
		entry = self.journal()
		restrict(self.cash, ps.TREASURY)
		reversal = make_reverse_journal_entry(entry.name)
		reversal.posting_date = self.date
		reversal.insert()
		self.refused(reversal.submit)

	def trail(self, name):
		return frappe.db.get_value(ENTRY, {"voucher_no": name}, ["status", "trail"], as_dict=True)

	def test_the_changer_posts_with_a_reason(self):
		restrict(self.cash, ps.TREASURY)
		draft = self.journal(submit=False)
		lock.submit_with_reason("Journal Entry", draft.name, "bank charge of the statement")
		entry = self.trail(draft.name)
		self.assertIn("bank charge of the statement", entry.trail)
		self.assertIn(self.cash, entry.trail)
		# Unlike a posting into a locked period, the voucher stays open to change.
		self.assertEqual(entry.status, "Temporary")

	def test_a_long_voucher_is_submitted_with_its_reason(self):
		restrict(self.cash, ps.TREASURY)
		draft = self.journal(submit=False, rows=51)
		self.assertEqual(lock.submit_with_reason("Journal Entry", draft.name, "long list"), 1)
		self.assertIn("long list", self.trail(draft.name).trail)

	def test_without_the_register_the_reason_is_a_comment(self):
		restrict(self.cash, ps.TREASURY)
		draft = self.journal(submit=False)
		with patch("rahparvaz.register.core.entry_of", return_value=None):
			lock.submit_with_reason("Journal Entry", draft.name, "kept <b>here</b>")
		comment = frappe.get_all(
			"Comment", filters={"reference_name": draft.name, "comment_type": "Info"}, pluck="content"
		)
		self.assertTrue(any("kept" in text and "<b>" not in text for text in comment), comment)

	def test_a_person_without_the_changer_role_is_refused_even_with_a_reason(self):
		restrict(self.cash, ps.TREASURY)
		draft = self.journal(submit=False)
		frappe.set_user(CLERK)
		self.refused(
			lambda: lock.submit_with_reason("Journal Entry", draft.name, "please"),
			"can post it anyway, with a reason",
		)

	def test_the_refusal_offers_the_reason_only_on_the_vouchers_own_form(self):
		restrict(self.cash, ps.TREASURY)
		draft = self.journal(submit=False)

		def action(sent):
			frappe.clear_messages()
			with patch.object(frappe.local, "form_dict", frappe._dict(doc=sent)):
				self.refused(frappe.get_doc("Journal Entry", draft.name).submit)
			return frappe.message_log[-1].get("primary_action")

		form = frappe.as_json({"doctype": "Journal Entry", "name": draft.name})
		self.assertEqual(action(form)["args"], frappe._dict({"doctype": "Journal Entry", "name": draft.name}))
		self.assertIsNone(action(frappe.as_json({"doctype": "Cheque", "name": "CHQ-1"})))
		self.assertIsNone(action("not json {"))
		self.assertIsNone(action(None))

	def test_the_draft_says_it_before_anyone_submits(self):
		draft = self.journal(submit=False)
		self.assertIsNone(ps.draft_info(draft.name))
		restrict(self.cash, ps.TREASURY)
		lines = ps.draft_info(draft.name)
		self.assertIn(self.cash, lines[0])
		self.assertEqual(len(lines), 2)
		frappe.db.set_value(
			"Journal Entry", draft.name, {"voucher_type": "Opening Entry", "is_opening": "Yes"}
		)
		self.assertIsNone(ps.draft_info(draft.name))

	def test_the_entry_panel_names_the_sources(self):
		from rahparvaz.voucher_entry import balances

		def only_from():
			return balances.row_balances(COMPANY, self.cash, posting_date=self.date)["only_from"]

		self.assertIsNone(only_from())
		restrict(self.cash, ps.TREASURY)
		self.assertEqual(only_from(), ps.LABELS[ps.TREASURY])
		restrict(self.cash, ps.TREASURY, ps.MANUAL)
		self.assertIsNone(only_from())


class TestReport(SourcesCase):
	def report(self, **filters):
		return self.run_report(**filters)[1]

	def run_report(self, **filters):
		from rahparvaz.rah_parvaz.report.account_posting_sources.account_posting_sources import execute

		return execute(
			{
				"company": COMPANY,
				"from_date": from_jalali(1469, 1, 1),
				"to_date": from_jalali(1469, 12, 1),
				**filters,
			}
		)

	def test_the_vouchers_of_each_account_by_source(self):
		self.journal()
		self.journal(rows=2)
		self.payment()
		self.journal(voucher_type="Opening Entry", is_opening="Yes")
		row = next(row for row in self.report() if row["account"] == self.cash)
		self.assertEqual(
			(row[ps.MANUAL], row[ps.TREASURY], row[ps.SYSTEM], row[ps.SALES], row["outside"]),
			(2, 1, 1, 0, 0),
		)
		self.assertEqual(row["takes"], "All sources")
		restrict(self.cash, ps.TREASURY)
		row = self.report(account=self.cash)
		self.assertEqual(len(row), 1)
		self.assertEqual((row[0]["outside"], row[0]["takes"]), (2, ps.LABELS[ps.TREASURY]))

	def test_only_sources_that_posted_have_a_column(self):
		self.payment()
		self.journal(voucher_type="Opening Entry", is_opening="Yes")
		columns = [column["fieldname"] for column in self.run_report()[0]]
		self.assertEqual(columns, ["account", "takes", "outside", ps.TREASURY, ps.SYSTEM])

	def test_the_vouchers_outside_the_sources(self):
		entry = self.journal(amount=70)
		self.payment()
		self.assertEqual(self.report(view="Outside the Sources"), [])
		restrict(self.cash, ps.TREASURY)
		rows = self.report(view="Outside the Sources")
		self.assertEqual(
			[(row["account"], row["voucher_no"], row["debit"]) for row in rows],
			[(self.cash, entry.name, 70)],
		)
		self.assertEqual(rows[0]["source"], ps.LABELS[ps.MANUAL])

	def test_it_opens_on_the_year_of_the_last_posting(self):
		from rahparvaz.rah_parvaz.report.account_posting_sources import account_posting_sources as report

		def opens_on(date):
			with patch.object(report, "today", return_value=str(date)):
				return report.opening_period(COMPANY)

		make_jalali_year(NEXT_YEAR, 1470, [COMPANY])
		start = from_jalali(1469, 1, 1)
		# Nothing posted yet: the year covering today.
		self.assertEqual(opens_on(self.date), [start, self.date])
		self.journal()
		self.assertEqual(opens_on(self.date), [start, self.date])
		# Nothing in the new year yet: all of the year before it.
		new_year = from_jalali(1470, 1, 1)
		later = from_jalali(1470, 2, 1)
		self.assertEqual(opens_on(later), [start, add_days(new_year, -1)])
		self.date = from_jalali(1470, 1, 20)
		self.journal()
		self.assertEqual(opens_on(later), [new_year, later])
		with patch("rahparvaz.utils.permissions.build_match_conditions", return_value="1 = 0"):
			self.assertEqual(opens_on(later), [new_year, later])
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, report.opening_period, COMPANY)

	def test_a_restricted_user_sees_only_permitted_rows(self):
		self.journal()
		with patch("rahparvaz.utils.permissions.build_match_conditions", return_value="1 = 0"):
			self.assertEqual(self.report(), [])
