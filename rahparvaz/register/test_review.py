"""HK-A5: the review of posted documents between Temporary and Permanent.

Run with ``bench --site <site> run-tests --module rahparvaz.register.test_review``; everything is rolled back.
"""

from unittest.mock import patch

import frappe
from frappe.utils import add_days

from rahparvaz.legal_books.build import check_period
from rahparvaz.localization.calendar import from_jalali
from rahparvaz.register import core, renumber, review, status
from rahparvaz.register.core import ENTRY
from rahparvaz.register.reports import register as register_report
from rahparvaz.register.test_memorandum_vouchers import MemorandumCompany
from rahparvaz.register.test_register_guards import COMPANY, YEAR, RegisterCompany, trail
from rahparvaz.tafsili import correction

REVIEWER_ROLE = "_Test RP Reviewer"


def company_rules(company, **rules):
	"""The company's own row about the review; no other company has one."""
	settings = frappe.get_single("Voucher Register Settings")
	settings.set("companies", [{"company": company, **rules}])
	settings.save()


def user_with(*roles):
	email = "_test_rp_{}@example.com".format("_".join(role.split()[-1].lower() for role in roles))
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Review",
				"send_welcome_email": 0,
				"user_type": "System User",
			}
		).insert(ignore_permissions=True)
	frappe.get_doc("User", email).add_roles(*roles)
	return email


class ReviewCompany(RegisterCompany):
	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()

	def entry(self, voucher):
		return frappe.get_doc(ENTRY, core.entry_of(voucher.doctype, voucher.name).name)

	def reviewed(self, date=None, comment=None):
		voucher = self.journal(date)
		answer = review.review([self.entry(voucher).name], comment)
		self.assertEqual(answer, {"done": [self.entry(voucher).name], "problems": []})
		return voucher

	def refused(self, message, function, *args):
		frappe.db.savepoint("refused")
		with self.assertRaisesRegex((frappe.ValidationError, frappe.PermissionError), message):
			function(*args)
		frappe.db.rollback(save_point="refused")


class TestReview(ReviewCompany):
	def test_a_review_is_recorded_and_taken_back_with_a_reason(self):
		voucher = self.reviewed(comment="agrees with the contract")
		entry = self.entry(voucher)
		self.assertEqual((entry.status, entry.reviewed_by), ("Reviewed", "Administrator"))
		self.assertTrue(entry.reviewed_on)
		self.refused("reason", review.take_back, [entry.name], " ")
		self.assertEqual(review.take_back([entry.name], "wrong cost center")["done"], [entry.name])
		entry = self.entry(voucher)
		self.assertEqual((entry.status, entry.reviewed_by, entry.reviewed_on), ("Temporary", None, None))
		lines = entry.trail.split("\n")
		self.assertEqual(len(lines), 2)
		self.assertIn("agrees with the contract", lines[0])
		self.assertIn("wrong cost center", lines[1])

	def test_only_the_reviewer_role_reviews_and_takes_back(self):
		frappe.get_doc({"doctype": "Role", "role_name": REVIEWER_ROLE}).insert(ignore_if_duplicate=True)
		voucher = self.journal()
		names = [self.entry(voucher).name]
		frappe.set_user(user_with("Accounts User"))
		self.refused("Only", review.review, names)
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Voucher Register Settings", "reviewer_role", REVIEWER_ROLE)
		# The changer role is no longer enough once the reviewer has a role of their own.
		frappe.set_user(user_with("Accounts Manager"))
		self.refused(REVIEWER_ROLE, review.review, names)
		self.assertFalse(status.entry_info("Journal Entry", voucher.name).may_review)
		frappe.set_user("Administrator")
		reviewer = user_with("Accounts User", REVIEWER_ROLE)
		frappe.set_user(reviewer)
		self.assertTrue(status.entry_info("Journal Entry", voucher.name).may_review)
		self.assertEqual(review.review(names)["done"], names)
		self.assertEqual(self.entry(voucher).reviewed_by, reviewer)

	def test_a_reviewed_voucher_does_not_change_until_the_review_is_taken_back(self):
		voucher = self.reviewed()
		self.refused("taken back", frappe.get_doc("Journal Entry", voucher.name).cancel)
		# The changer's reason opens a permanent voucher, not a reviewed one.
		self.refused("taken back", status.cancel_with_reason, "Journal Entry", voucher.name, "a mistake")
		repost = frappe.get_doc(
			{
				"doctype": "Repost Accounting Ledger",
				"company": COMPANY,
				"vouchers": [{"voucher_type": "Journal Entry", "voucher_no": voucher.name}],
			}
		)
		self.refused("taken back", repost.insert)
		self.assertIn("taken back", status.correction_problem("Journal Entry", voucher.name))
		review.take_back([self.entry(voucher).name], "to be cancelled")
		self.assertIsNone(status.correction_problem("Journal Entry", voucher.name))
		frappe.get_doc("Journal Entry", voucher.name).cancel()
		self.assertEqual(self.entry(voucher).state, "Cancelled")

	def test_the_reversal_of_a_correction_asks_the_register_too(self):
		voucher = self.reviewed()
		line = frappe._dict(apply=1, voucher_type="Journal Entry", voucher_no=voucher.name)
		doc = frappe._dict(name="_Test Correction", lines=[line])
		self.refused("taken back", correction.refuse_locked_vouchers, doc)
		review.take_back([self.entry(voucher).name], "to be corrected")
		correction.refuse_locked_vouchers(doc)

	def test_an_edit_that_keeps_the_ledger_goes_to_the_trail(self):
		voucher = frappe.get_doc("Journal Entry", self.reviewed().name)
		voucher.title = "a clearer title"
		voucher.save()
		self.assertEqual(self.entry(voucher).status, "Reviewed")
		self.assertIn("updated after submit: title", trail("Journal Entry", voucher.name))

	def test_new_ledger_rows_end_the_review(self):
		voucher = frappe.get_doc("Journal Entry", self.reviewed().name)
		voucher.make_gl_entries()
		entry = self.entry(voucher)
		self.assertEqual((entry.status, entry.reviewed_by), ("Temporary", None))
		self.assertEqual(entry.trail.count("its ledger rows changed"), 1)

	def test_what_cannot_be_reviewed_is_named_and_the_rest_is_done(self):
		cancelled, already, waiting = self.journal(), self.reviewed(), self.journal()
		cancelled.cancel()
		answer = review.review([self.entry(voucher).name for voucher in (cancelled, already, waiting)])
		self.assertEqual(answer["done"], [self.entry(waiting).name])
		self.assertEqual(len(answer["problems"]), 2)
		self.assertIn("cancelled", answer["problems"][0])
		self.assertIn("Reviewed", answer["problems"][1])

	def test_the_register_switched_off_reviews_nothing(self):
		names = [self.entry(self.journal()).name]
		frappe.db.set_single_value("Voucher Register Settings", "enabled", 0)
		self.refused("switched off", review.review, names)


class TestCompanyRules(ReviewCompany):
	"""Whether the review comes first, and who reviews, is the company's own choice; without a row it is free."""

	def test_without_the_rule_both_kinds_become_permanent(self):
		reviewed, waiting = self.reviewed(), self.journal()
		status.make_permanent(COMPANY, YEAR, self.date)
		self.assertEqual({self.entry(v).status for v in (reviewed, waiting)}, {"Permanent"})
		self.assertEqual(self.entry(reviewed).reviewed_by, "Administrator")

	def test_with_the_rule_only_reviewed_documents_become_permanent(self):
		company_rules(COMPANY, review_required=1)
		reviewed, waiting, cancelled = self.reviewed(), self.journal(), self.journal()
		later = self.journal(add_days(self.date, 5))
		cancelled.cancel()
		self.assertEqual(status.preview_permanent(COMPANY, YEAR, self.date)["not_reviewed"], 1)
		self.refused("1 documents .* not reviewed", status.make_permanent, COMPANY, YEAR, self.date)
		review.review([self.entry(waiting).name])
		status.make_permanent(COMPANY, YEAR, self.date)
		self.assertEqual({self.entry(v).status for v in (reviewed, waiting, cancelled)}, {"Permanent"})
		self.assertEqual(self.entry(later).status, "Temporary")

	def test_someone_else_reviews(self):
		company_rules(COMPANY, separate_reviewer=1)
		mine = self.journal()
		frappe.set_user(user_with("Accounts Manager"))
		theirs = self.journal()
		frappe.set_user("Administrator")
		names = [self.entry(voucher).name for voucher in (mine, theirs)]
		answer = review.review(names)
		self.assertEqual(answer["done"], [names[1]])
		self.assertIn(mine.name, answer["problems"][0])
		self.assertTrue(review.document(names[0]).own)
		self.assertFalse(review.document(names[1]).own)

	def test_a_company_has_one_row(self):
		settings = frappe.get_single("Voucher Register Settings")
		settings.set("companies", [{"company": COMPANY}, {"company": COMPANY, "review_required": 1}])
		self.refused("more than one row", settings.save)


class TestOpenDocuments(ReviewCompany):
	"""A reviewed document is still open: it is renumbered, and the year is not closed and the books not made with it."""

	def test_renumbering_takes_reviewed_documents_along(self):
		late = self.reviewed(add_days(self.date, 10))
		early = self.journal(self.date)
		numbers = sorted(self.entry(voucher).register_number for voucher in (late, early))
		self.assertEqual(renumber.apply(COMPANY, YEAR, "by date"), 2)
		self.assertEqual([self.entry(v).register_number for v in (early, late)], numbers)
		self.assertEqual(self.entry(late).status, "Reviewed")

	def test_the_year_is_not_final_and_has_no_legal_books(self):
		self.reviewed()
		self.refused("not permanent yet", status.make_final, COMPANY, YEAR)
		books = frappe._dict(company=COMPANY, fiscal_year=YEAR, from_date=self.date, to_date=self.date)
		self.refused("not permanent yet", check_period, books)

	def test_reopening_gives_the_reviews_back(self):
		reviewed, waiting = self.reviewed(), self.journal()
		status.make_permanent(COMPANY, YEAR, self.date)
		self.assertEqual(status.reopen(COMPANY, YEAR, "Reviewed", "too early"), 2)
		self.assertEqual([self.entry(v).status for v in (reviewed, waiting)], ["Reviewed", "Temporary"])
		status.reopen(COMPANY, YEAR, "Temporary", "start again")
		self.assertEqual((self.entry(reviewed).status, self.entry(reviewed).reviewed_by), ("Temporary", None))

	def test_the_register_shows_the_reviewer(self):
		reviewed, _waiting = self.reviewed(), self.journal()
		columns, rows = register_report(
			frappe._dict(company=COMPANY, fiscal_year=YEAR, reviewed_by="Administrator")
		)
		self.assertIn("reviewed_by", [column["fieldname"] for column in columns])
		self.assertEqual(
			[(row.voucher_no, row.reviewed_by) for row in rows], [(reviewed.name, "Administrator")]
		)


class TestReviewScreen(ReviewCompany):
	def documents(self, **filters):
		answer = review.documents(COMPANY, fiscal_year=YEAR, **filters)
		return [row.voucher_no for row in answer["rows"]], answer

	def test_the_filters(self):
		first = self.reviewed()
		second = self.journal(add_days(self.date, 3))
		cancelled = self.journal()
		cancelled.cancel()
		frappe.set_user(user_with("Accounts Manager"))
		third = self.journal(add_days(self.date, 6))
		user = frappe.session.user
		frappe.set_user("Administrator")
		self.assertEqual(self.documents()[0], [first.name, second.name, third.name])
		self.assertEqual(self.documents(status="Temporary")[0], [second.name, third.name])
		self.assertEqual(self.documents(status="Reviewed")[0], [first.name])
		self.assertEqual(self.documents(from_date=add_days(self.date, 1))[0], [second.name, third.name])
		self.assertEqual(self.documents(to_date=self.date)[0], [first.name])
		self.assertEqual(self.documents(issued_by=user)[0], [third.name])
		number = self.entry(second).register_number
		self.assertEqual(self.documents(register_number=number)[0], [second.name])
		self.assertEqual(self.documents(voucher_type="Sales Invoice")[0], [])
		# The browser sends an empty text for a filter without a value.
		empty = dict.fromkeys(("status", "from_date", "to_date", "issued_by", "register_number", "after"), "")
		self.assertEqual(len(self.documents(**empty)[0]), 3)

	def test_pages_follow_the_numbers_whatever_was_reviewed_since(self):
		vouchers = [self.journal() for _count in range(5)]
		with patch.object(review, "PAGE_ROWS", 2):
			page, answer = self.documents(status="Temporary")
			self.assertEqual(page, [voucher.name for voucher in vouchers[:2]])
			self.assertEqual(answer["count"], 5)
			review.review([self.entry(voucher).name for voucher in vouchers[:2]])
			page, answer = self.documents(status="Temporary", after=frappe.as_json(answer["after"]))
			self.assertEqual(page, [voucher.name for voucher in vouchers[2:4]])
			page, answer = self.documents(status="Temporary", after=answer["after"])
		self.assertEqual((page, answer["after"]), ([vouchers[4].name], None))

	def test_a_document_shows_its_rows_and_its_files(self):
		voucher = self.reviewed(comment="fine")
		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "contract.txt",
				"content": "contract",
				"attached_to_doctype": "Journal Entry",
				"attached_to_name": voucher.name,
			}
		).insert()
		shown = review.document(self.entry(voucher).name)
		self.assertEqual(
			[(row.account, row.debit, row.credit) for row in shown.rows],
			[(self.cash, 100, 0), (self.equity, 0, 100)],
		)
		self.assertEqual((shown.debit, shown.credit, shown.memorandum_rows), (100, 100, []))
		self.assertEqual([file.file_name for file in shown.attachments], ["contract.txt"])
		self.assertIn("fine", shown.trail)
		self.assertEqual((shown.issued_by, shown.reviewed_by), ("Administrator", "Administrator"))

	def test_who_may_look(self):
		name = self.entry(self.journal()).name
		frappe.set_user(user_with("Stock User"))
		for function, argument in ((review.documents, COMPANY), (review.document, name)):
			with self.assertRaises(frappe.PermissionError):
				function(argument)


class TestMemorandumReview(MemorandumCompany):
	"""A voucher with memorandum rows only is reviewed like any other: its rows and its amount are shown."""

	def test_its_rows_and_amount(self):
		entry = self.memorandum_entry(from_jalali(1468, 5, 1))
		answer = review.documents(COMPANY, from_date=entry.posting_date, to_date=entry.posting_date)
		self.assertEqual([(row.voucher_no, row.total) for row in answer["rows"]], [(entry.name, 5)])
		shown = review.document(core.entry_of("Journal Entry", entry.name).name)
		self.assertEqual(shown.rows, [])
		self.assertEqual(
			[(row.account, row.debit, row.credit, row.tafsili) for row in shown.memorandum_rows],
			[(self.guarantees, 5, 0, []), (self.guarantors, 0, 5, [])],
		)
