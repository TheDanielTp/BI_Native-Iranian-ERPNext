import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, now_datetime, nowdate

from rahparvaz.cheque import (
	CANCELLED,
	CASHING_STEPS,
	ENDORSED,
	FIRST_STATUS,
	GUARANTEE,
	IN_COLLECTION,
	LONG_TERM,
	NORMAL,
	OPENING_STATUSES,
	RECEIVED,
	SHORT_TERM,
	STEPS,
	is_open,
	terms,
)
from rahparvaz.tafsili.text import normalize_digits

# The details a step can change that its history row spells out.
DESCRIBED_FIELDS = ("due_date", "agreement_date", "term", "nature", "legal_route")


class Cheque(Document):
	"""A cheque in the company's hands (received) or in the supplier's (issued).

	Submitting registers it and posts its first voucher (slice I2); every later step is an action on the submitted cheque
	that posts one voucher (or none, when only its details change) and appends to the history.
	"""

	def onload(self):
		if self.docstatus == 1:
			self.set_onload("steps", self.available_steps())

	def insert(self, *args, **kwargs):
		"""An amended cheque starts its life again. The form copies the history and what the steps wrote, and its links to
		the cancelled vouchers are refused before any hook of the insert runs, so they are removed here."""
		self.set("history", [])
		self.nature = NORMAL
		for fieldname in ("held_in", "endorsed_to", "legal_route", "opening_voucher_type", "opening_voucher"):
			self.set(fieldname, None)
		return super().insert(*args, **kwargs)

	def validate(self):
		self.cheque_number = normalize_digits(self.cheque_number or "").strip()
		self.sayad_id = normalize_digits(self.sayad_id or "").replace(" ", "")
		if self.sayad_id and not (self.sayad_id.isdigit() and len(self.sayad_id) == 16):
			frappe.throw(_("The Sayad ID must be exactly sixteen digits."))
		if flt(self.amount) <= 0:
			frappe.throw(_("The amount must be positive."))
		self.validate_dates(self.due_date, self.agreement_date)
		self.validate_party()
		self.validate_bank_account(self.own_bank_account)
		self.validate_invoices()
		self.validate_unique()
		self.title = f"{self.cheque_number} - {self.party_name or self.party}"
		self.validate_opening()
		if self.docstatus == 0 and not self.opening_balance:
			self.status = FIRST_STATUS[self.cheque_type]

	def before_submit(self):
		self.term = self.term or terms.term_for(self)

	def validate_dates(self, due_date, agreement_date):
		if not self.issue_date:
			return
		if due_date and getdate(due_date) < getdate(self.issue_date):
			frappe.throw(_("The due date cannot be before the issue date."))
		if agreement_date and getdate(agreement_date) < getdate(self.issue_date):
			frappe.throw(_("The agreement date cannot be before the issue date."))

	def validate_opening(self):
		"""An opening cheque starts in the status it had when the books opened; a normal one starts in its first status."""
		if not self.opening_balance:
			return
		if self.invoices:
			frappe.throw(_("An opening cheque settles no invoice: its balance comes with the opening entry."))
		if self.status not in OPENING_STATUSES[self.cheque_type]:
			frappe.throw(
				_("A {0} opening cheque can be {1}.").format(
					_(self.cheque_type), ", ".join(_(status) for status in OPENING_STATUSES[self.cheque_type])
				)
			)
		if self.status == IN_COLLECTION and not self.own_bank_account:
			frappe.throw(_("Choose the company bank account that is collecting this cheque."))

	def validate_party(self):
		if not frappe.db.exists(self.party_type, self.party):
			frappe.throw(_("{0} {1} does not exist.").format(_(self.party_type), self.party))
		title = {
			"Customer": "customer_name",
			"Supplier": "supplier_name",
			"Employee": "employee_name",
			"Shareholder": "title",
		}[self.party_type]
		self.party_name = frappe.db.get_value(self.party_type, self.party, title)
		allowed = (
			("Customer", "Employee", "Shareholder")
			if self.cheque_type == RECEIVED
			else ("Supplier", "Employee", "Shareholder", "Customer")
		)
		if self.party_type not in allowed:
			frappe.throw(
				_("A {0} cheque cannot be for a {1}.").format(_(self.cheque_type), _(self.party_type))
			)

	def validate_bank_account(self, bank_account):
		if not bank_account:
			return
		values = frappe.db.get_value(
			"Bank Account", bank_account, ["company", "is_company_account", "account"], as_dict=True
		)
		if not values or not values.is_company_account or values.company != self.company:
			frappe.throw(_("{0} is not a bank account of {1}.").format(bank_account, self.company))

	def validate_invoices(self):
		if not self.invoices:
			return
		if self.cheque_type != RECEIVED and self.party_type != "Supplier":
			frappe.throw(_("Settled invoices of an issued cheque are for a supplier."))
		total = 0.0
		for row in self.invoices:
			party_field = "customer" if row.reference_doctype == "Sales Invoice" else "supplier"
			values = frappe.db.get_value(
				row.reference_doctype, row.reference_name, [party_field, "company", "docstatus"], as_dict=True
			)
			if not values or values.docstatus != 1:
				frappe.throw(
					_("Row {0}: {1} {2} is not a submitted invoice.").format(
						row.idx, _(row.reference_doctype), row.reference_name
					)
				)
			if values.company != self.company or values[party_field] != self.party:
				frappe.throw(
					_("Row {0}: {1} is not an invoice of {2} in {3}.").format(
						row.idx, row.reference_name, self.party, self.company
					)
				)
			if self.docstatus == 0:
				outstanding = flt(
					frappe.db.get_value(row.reference_doctype, row.reference_name, "outstanding_amount")
				)
				if flt(row.allocated_amount) - outstanding > 0.005:
					frappe.throw(
						_("Row {0}: {1} has {2} outstanding, less than the {3} allocated.").format(
							row.idx, row.reference_name, outstanding, flt(row.allocated_amount)
						)
					)
			total += flt(row.allocated_amount)
		if total - flt(self.amount) > 0.005:
			frappe.throw(_("The invoices take {0}, more than the cheque's {1}.").format(total, self.amount))

	def validate_unique(self):
		"""The same Sayad ID or the same number on the same bank and drawer is the same cheque."""
		if self.sayad_id:
			other = frappe.db.exists(
				"Cheque",
				{
					"sayad_id": self.sayad_id,
					"company": self.company,
					"docstatus": ["<", 2],
					"name": ["!=", self.name],
				},
			)
			if other:
				frappe.throw(_("Sayad ID {0} is already on cheque {1}.").format(self.sayad_id, other))
		elif self.bank_name and self.drawer_account_number:
			other = frappe.db.exists(
				"Cheque",
				{
					"company": self.company,
					"cheque_number": self.cheque_number,
					"bank_name": self.bank_name,
					"drawer_account_number": self.drawer_account_number,
					"docstatus": ["<", 2],
					"name": ["!=", self.name],
				},
			)
			if other:
				frappe.throw(
					_("Cheque {0} of this bank and account is already registered as {1}.").format(
						self.cheque_number, other
					)
				)

	def log(
		self,
		from_status,
		to_status,
		voucher_type=None,
		voucher_no=None,
		note=None,
		step=None,
		previous=None,
	):
		"""One history row, written at once: the table is edited on a submitted cheque. ``previous`` is what the step changed,
		as it was before."""
		previous = previous or {}
		frappe.get_doc(
			{
				"doctype": "Cheque History",
				"parent": self.name,
				"parenttype": "Cheque",
				"parentfield": "history",
				"idx": frappe.db.count("Cheque History", {"parent": self.name}) + 1,
				"moved_on": now_datetime(),
				"step": STEPS[step].label if step else None,
				"from_status": from_status,
				"to_status": to_status,
				"voucher_type": voucher_type,
				"voucher_no": voucher_no,
				"note": note,
				"moved_by": frappe.session.user,
				"previous_bank_account": previous.get("own_bank_account"),
				"previous_values": json.dumps(previous, default=str) if previous else None,
			}
		).insert(ignore_permissions=True)

	def lock(self):
		"""Hold the cheque's row until the request ends and read it as it is now; refuse when another request moved it since
		this copy was read. The form sends its own copy of the cheque: only the stored one decides what is posted."""
		from rahparvaz.register.core import latest_committed

		seen = {field: self.get(field) or None for field in ("status", "term", "nature")}
		self.flags.for_update = True
		try:
			with latest_committed():
				self.load_from_db()
		finally:
			self.flags.for_update = False
		if any((self.get(field) or None) != value for field, value in seen.items()):
			now = self.status
			self.update(seen)
			frappe.throw(
				_("Cheque {0} is {1} now: someone moved it meanwhile. Reload it and try again.").format(
					self.name, _(now)
				)
			)

	# --- Life ---------------------------------------------------------------------------------------------------

	def on_submit(self):
		from rahparvaz.cheque import vouchers

		held_in = vouchers.account_for(self.company, self.status, self.term)
		self.db_set("held_in", held_in, update_modified=False)
		if self.opening_balance:
			self.log(None, self.status, None, None, _("Opening cheque"))
			return
		voucher = vouchers.open_voucher(self)
		self.db_set(
			{"opening_voucher_type": voucher.doctype, "opening_voucher": voucher.name}, update_modified=False
		)
		self.log(None, self.status, voucher.doctype, voucher.name)

	def before_cancel(self):
		if self.live_steps() or (self.status != FIRST_STATUS[self.cheque_type] and not self.opening_balance):
			frappe.throw(
				_(
					"Undo the later steps of this cheque first: it can be cancelled only while it is {0}."
				).format(_(FIRST_STATUS[self.cheque_type]))
			)

	def on_cancel(self):
		if (
			self.opening_voucher
			and frappe.db.get_value(self.opening_voucher_type, self.opening_voucher, "docstatus") == 1
		):
			voucher = frappe.get_doc(self.opening_voucher_type, self.opening_voucher)
			voucher.flags.from_cheque = True
			voucher.cancel()
		self.db_set({"status": CANCELLED, "held_in": None}, update_modified=False)
		if self.opening_balance:
			frappe.msgprint(
				_(
					"This was an opening cheque: its balance is still in the opening entry, which has to be corrected there."
				),
				alert=True,
			)

	def live_steps(self):
		"""The later steps that are not undone, oldest first. (A row from before steps were named is known by its voucher.)"""
		rows = frappe.get_all(
			"Cheque History",
			filters={"parent": self.name, "parenttype": "Cheque"},
			fields=[
				"name",
				"step",
				"from_status",
				"to_status",
				"voucher_type",
				"voucher_no",
				"undone",
				"previous_bank_account",
				"previous_values",
			],
			order_by="idx",
		)
		return [
			row
			for row in rows
			if not row.undone and (row.step or (row.voucher_no and row.voucher_no != self.opening_voucher))
		]

	def last_voucher_date(self):
		"""The date of the latest voucher of the cheque's life, or None for an opening cheque that has not moved."""
		vouchers = [(row.voucher_type, row.voucher_no) for row in self.live_steps() if row.voucher_no]
		if self.opening_voucher:
			vouchers.append((self.opening_voucher_type, self.opening_voucher))
		dates = [frappe.db.get_value(doctype, name, "posting_date") for doctype, name in vouchers]
		return max((getdate(day) for day in dates if day), default=None)

	def available_steps(self):
		"""What the form offers now: [{"step", "label", "posts"}]."""
		return [
			{"step": name, "label": step.label, "posts": step.posts}
			for name, step in STEPS.items()
			if step.cheque_type in (None, self.cheque_type)
			and self.status in step.starts
			and not (self.nature == GUARANTEE and name in CASHING_STEPS)
			and (
				name != "change_term"
				or self.term == LONG_TERM
				or terms.keeps_long_term(self.company, self.cheque_type)
			)
		]

	@frappe.whitelist()
	def run_step(
		self,
		step,
		posting_date=None,
		party=None,
		bank_account=None,
		note=None,
		due_date=None,
		agreement_date=None,
		legal_route=None,
	):
		"""Do one step of the cheque's life: it posts one Journal Entry (unless only details change) and moves the status."""
		from rahparvaz.cheque import vouchers

		if step not in STEPS:
			frappe.throw(_("Unknown step {0}.").format(step))
		rule = STEPS[step]
		self.lock()
		self.check_permission("write")
		if self.docstatus != 1:
			frappe.throw(_("Submit the cheque first."))
		if rule.cheque_type not in (None, self.cheque_type):
			frappe.throw(_("A {0} cheque cannot be given that step.").format(_(self.cheque_type)))
		if self.status not in rule.starts:
			frappe.throw(_("A cheque that is {0} cannot be given this step.").format(_(self.status)))
		if self.nature == GUARANTEE and step in CASHING_STEPS:
			frappe.throw(
				_("This cheque is held as a guarantee. Change its nature to Normal before cashing it.")
			)
		if rule.posts:
			self.validate_step_date(posting_date)
		changes = self.step_changes(
			step,
			party=party,
			bank_account=bank_account,
			due_date=due_date,
			agreement_date=agreement_date,
			legal_route=legal_route,
		)
		journal = None
		if rule.posts:
			after = frappe._dict({**self.as_dict(no_child_table_fields=True), **changes})
			journal = vouchers.step_voucher(self, step, after, posting_date, note)
		before = self.status
		# An empty choice may be stored as an empty text: it is no change.
		previous = {
			field: self.get(field)
			for field, value in changes.items()
			if (self.get(field) or None) != (value or None)
		}
		self.db_set(changes, update_modified=True)
		self.log(
			before,
			self.status,
			journal and journal.doctype,
			journal and journal.name,
			". ".join(filter(None, [self.describe(previous), note])),
			step,
			previous,
		)
		return {"status": self.status, "voucher": journal and journal.name}

	def validate_step_date(self, posting_date):
		"""A cheque's vouchers are in date order: its accounts are then right on every date."""
		last = self.last_voucher_date()
		if last and getdate(posting_date or nowdate()) < last:
			from rahparvaz.localization.export_dates import date_for_display

			frappe.throw(
				_("This step cannot be dated before the cheque's last voucher, {0}.").format(
					date_for_display(last)
				)
			)

	def step_changes(
		self, step, party=None, bank_account=None, due_date=None, agreement_date=None, legal_route=None
	):
		"""{fieldname: value} the step writes on the cheque, its status and the account that holds it among them."""
		from rahparvaz.cheque import vouchers

		rule = STEPS[step]
		if step == "change_dates":
			return self.changed_dates(due_date, agreement_date)
		if step == "change_nature":
			return {"nature": NORMAL if self.nature == GUARANTEE else GUARANTEE}
		changes = {"status": rule.goes_to or self.status}
		if bank_account and bank_account != self.own_bank_account:
			self.validate_bank_account(bank_account)
			changes["own_bank_account"] = bank_account
		if step == "endorse":
			if not party:
				frappe.throw(_("Choose the supplier the cheque is endorsed to."))
			changes["endorsed_to"] = party
		elif step == "return_endorsed":
			changes["endorsed_to"] = None
		elif step == "legal_action":
			if legal_route and legal_route not in self.meta.get_field("legal_route").options.split("\n"):
				frappe.throw(_("{0} is not a legal route.").format(legal_route))
			changes["legal_route"] = legal_route or None
		elif step == "change_term":
			changes["term"] = SHORT_TERM if self.term == LONG_TERM else LONG_TERM
		status = changes["status"]
		if not is_open(self.cheque_type, status):
			changes["held_in"] = None
			return changes
		if self.term == LONG_TERM and status not in STEPS["change_term"].starts:
			# Presented and refused: its day has come.
			changes["term"] = SHORT_TERM
		changes["held_in"] = vouchers.account_for(self.company, status, changes.get("term", self.term))
		return changes

	def changed_dates(self, due_date, agreement_date):
		"""None leaves a date as it is; an empty text removes the agreement date."""
		dates = {
			"due_date": getdate(due_date or self.due_date),
			"agreement_date": self.agreement_date if agreement_date is None else (agreement_date or None),
		}
		dates["agreement_date"] = dates["agreement_date"] and getdate(dates["agreement_date"])
		self.validate_dates(dates["due_date"], dates["agreement_date"])
		changes = {field: day for field, day in dates.items() if day != self.get(field)}
		if not changes:
			frappe.throw(_("Both dates are the same as before."))
		return changes

	def describe(self, previous):
		"""What the step changed, in words, for the history."""
		from rahparvaz.localization.export_dates import date_for_display

		def shown(field, value):
			return date_for_display(value) if field.endswith("_date") else _(value)

		parts = []
		for field in DESCRIBED_FIELDS:
			if field not in previous:
				continue
			label, old, new = _(self.meta.get_label(field)), previous[field], self.get(field)
			if old and new:
				parts.append(_("{0}: from {1} to {2}").format(label, shown(field, old), shown(field, new)))
			elif new:
				parts.append(f"{label}: {shown(field, new)}")
			else:
				parts.append(_("{0} removed: {1}").format(label, shown(field, old)))
		return ". ".join(parts)

	@frappe.whitelist()
	def undo_last_step(self):
		"""Undo the latest step: cancel its voucher, if it has one, and put back what it changed."""
		self.lock()
		self.check_permission("write")
		steps = self.live_steps()
		if not steps:
			frappe.throw(_("There is no later step to undo; cancel the cheque instead."))
		last = steps[-1]
		if last.voucher_no:
			voucher = frappe.get_doc(last.voucher_type, last.voucher_no)
			if voucher.docstatus == 1:
				voucher.flags.from_cheque = True
				voucher.cancel()
		frappe.db.set_value("Cheque History", last.name, "undone", 1)
		self.db_set(self.values_before(last), update_modified=True)
		self.reload()
		undone = last.voucher_no or _(last.step)
		self.log(last.to_status, last.from_status, None, None, _("Undone: {0}").format(undone))
		return {"status": self.status}

	@staticmethod
	def values_before(row):
		"""{fieldname: value} of the cheque before the step of a history row."""
		if row.previous_values:
			return {**json.loads(row.previous_values), "status": row.from_status}
		# A step from before the values were kept: the account that holds the cheque follows its status.
		values = {"status": row.from_status, "held_in": None}
		if row.previous_bank_account:
			values["own_bank_account"] = row.previous_bank_account
		if row.to_status == ENDORSED:
			values["endorsed_to"] = None
		return values


def refuse_linked_cancel(doc, method=None):
	"""Journal and Payment Entry ``before_cancel``: a voucher of a cheque's life is undone on the cheque.

	Cancelling it on its own form would leave the cheque in the later status, pointing at a cancelled voucher.
	"""
	if doc.flags.get("from_cheque"):
		return
	names = {doc.get("cheque")} | {row.get("cheque") for row in doc.get("accounts") or []}
	for name in sorted(filter(None, names)):
		if frappe.db.get_value("Cheque", name, "docstatus") == 1 and frappe.db.exists(
			"Cheque History", {"parent": name, "parenttype": "Cheque", "voucher_no": doc.name, "undone": 0}
		):
			frappe.throw(
				_("{0} {1} is a step of cheque {2}: undo the step on the cheque instead.").format(
					_(doc.doctype), doc.name, name
				)
			)
