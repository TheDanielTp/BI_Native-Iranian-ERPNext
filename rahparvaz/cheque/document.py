import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, now_datetime

from rahparvaz.cheque import CANCELLED, FIRST_STATUS, IN_COLLECTION, OPENING_STATUSES, RECEIVED, STEPS
from rahparvaz.tafsili.text import normalize_digits


class Cheque(Document):
	"""A cheque in the company's hands (received) or in the supplier's (issued).

	Submitting registers it and posts its first voucher (slice I2); every later step is an action on the submitted cheque
	that posts one voucher and appends to the history.
	"""

	def validate(self):
		self.cheque_number = normalize_digits(self.cheque_number or "").strip()
		self.sayad_id = normalize_digits(self.sayad_id or "").replace(" ", "")
		if self.sayad_id and not (self.sayad_id.isdigit() and len(self.sayad_id) == 16):
			frappe.throw(_("The Sayad ID must be exactly sixteen digits."))
		if flt(self.amount) <= 0:
			frappe.throw(_("The amount must be positive."))
		if self.issue_date and self.due_date and getdate(self.due_date) < getdate(self.issue_date):
			frappe.throw(_("The due date cannot be before the issue date."))
		self.validate_party()
		self.validate_bank_account()
		self.validate_invoices()
		self.validate_unique()
		self.title = f"{self.cheque_number} - {self.party_name or self.party}"
		self.validate_opening()
		if self.docstatus == 0 and not self.opening_balance:
			self.status = FIRST_STATUS[self.cheque_type]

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

	def validate_bank_account(self):
		if not self.own_bank_account:
			return
		values = frappe.db.get_value(
			"Bank Account", self.own_bank_account, ["company", "is_company_account", "account"], as_dict=True
		)
		if not values or not values.is_company_account or values.company != self.company:
			frappe.throw(_("{0} is not a bank account of {1}.").format(self.own_bank_account, self.company))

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

	def log(self, from_status, to_status, voucher_type=None, voucher_no=None, note=None):
		"""One history row, written at once: the table is edited on a submitted cheque."""
		frappe.get_doc(
			{
				"doctype": "Cheque History",
				"parent": self.name,
				"parenttype": "Cheque",
				"parentfield": "history",
				"idx": frappe.db.count("Cheque History", {"parent": self.name}) + 1,
				"moved_on": now_datetime(),
				"from_status": from_status,
				"to_status": to_status,
				"voucher_type": voucher_type,
				"voucher_no": voucher_no,
				"note": note,
				"moved_by": frappe.session.user,
			}
		).insert(ignore_permissions=True)

	# --- Life ---------------------------------------------------------------------------------------------------

	def on_submit(self):
		from rahparvaz.cheque import vouchers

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
			frappe.get_doc(self.opening_voucher_type, self.opening_voucher).cancel()
		self.db_set("status", CANCELLED, update_modified=False)
		if self.opening_balance:
			frappe.msgprint(
				_(
					"This was an opening cheque: its balance is still in the opening entry, which has to be corrected there."
				),
				alert=True,
			)

	def live_steps(self):
		rows = frappe.get_all(
			"Cheque History",
			filters={"parent": self.name, "parenttype": "Cheque"},
			fields=["name", "from_status", "to_status", "voucher_type", "voucher_no", "undone"],
			order_by="idx",
		)
		return [
			row
			for row in rows
			if row.voucher_no and row.voucher_no != self.opening_voucher and not row.undone
		]

	@frappe.whitelist()
	def run_step(self, step, posting_date=None, party=None, bank_account=None, note=None):
		"""Do one step of the cheque's life: it posts one Journal Entry and moves the status."""
		from rahparvaz.cheque import vouchers

		self.check_permission("write")
		if self.docstatus != 1:
			frappe.throw(_("Submit the cheque first."))
		if step not in STEPS:
			frappe.throw(_("Unknown step {0}.").format(step))
		kind, starts, goes_to = STEPS[step]
		if kind != self.cheque_type:
			frappe.throw(_("A {0} cheque cannot be given that step.").format(_(self.cheque_type)))
		if self.status not in starts:
			frappe.throw(_("A cheque that is {0} cannot be given this step.").format(_(self.status)))
		if bank_account and bank_account != self.own_bank_account:
			self.own_bank_account = bank_account
			self.validate_bank_account()
			self.db_set("own_bank_account", bank_account, update_modified=False)
		journal = vouchers.step_voucher(self, step, posting_date, party, note)
		before = self.status
		self.db_set("status", goes_to, update_modified=True)
		self.log(before, goes_to, "Journal Entry", journal.name, note)
		return {"status": goes_to, "voucher": journal.name}

	@frappe.whitelist()
	def undo_last_step(self):
		"""Cancel the voucher of the latest step and put the cheque back where it was."""
		self.check_permission("write")
		steps = self.live_steps()
		if not steps:
			frappe.throw(_("There is no later step to undo; cancel the cheque instead."))
		last = steps[-1]
		voucher = frappe.get_doc(last.voucher_type, last.voucher_no)
		if voucher.docstatus == 1:
			voucher.cancel()
		frappe.db.set_value("Cheque History", last.name, "undone", 1)
		self.db_set("status", last.from_status, update_modified=True)
		self.reload()
		self.log(last.to_status, last.from_status, None, None, _("Undone: {0}").format(last.voucher_no))
		return {"status": self.status}
