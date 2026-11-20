from bpmn_dsl import Diagram

from ._common import ERP, GL, L_AR, L_SYS, PLE


def build():
	d = Diagram(
		"S03",
		"Sales Invoice to Cash Collection",
		purpose="Bill the customer, record what is owed according to the payment terms, collect payment, and follow "
		"up overdue amounts with Payment Requests or Dunning.",
		trigger="Goods have been delivered (or an order is ready to bill).",
		participants="Customer (external), Accounts Receivable, ERPNext.",
		completion="Sales Invoice Paid (outstanding zero), or settled by a credit note (S04).",
		scope="Sales Invoice without stock update (stock left on the Delivery Note) and the receivables cycle. A "
		"Sales Invoice with Update Stock is shown as an option; POS and Invoice Discounting are out of scope.",
		explain="After submission an event-based gateway waits for the first of: a payment, the due date passing, or "
		"a dispute. Partial payments and reminders loop back to the wait state until the invoice is paid.",
		assumptions=["Online payment gateways need the separate 'payments' app (not installed in this bench)."],
		config=[
			"Selling Settings > Sales Order Required / Delivery Note Required (customer exemptions; Update Stock "
			"waives the Delivery Note requirement).",
			"Accounts Settings > Automatically Fetch Payment Terms; Allocate Advances Automatically.",
			"Accounts Settings > Enable Overdue Billing Threshold (customer overdue limit, v16).",
			"Company > Book Advance Payments in Separate Party Account.",
			"Dunning Type (fee, interest rate, letter) per company.",
		],
		unverified=[],
		sources=[
			ERP + "accounts/doctype/sales_invoice/sales_invoice.py:311-321, 516-548, 1167-1185, 1632-1802, 2271-2366",
			ERP + "controllers/accounts_controller.py:335-336, 708-739, 1576-1609, 2592-2690, 3585",
			ERP + "accounts/doctype/payment_request/payment_request.py:91-170, 228-283, 1022-1034",
			ERP + "accounts/doctype/payment_entry/payment_entry.py:202-270, 2990-3012, 3280-3290",
			ERP + "accounts/doctype/dunning/dunning.py:99-148, 207-266",
		],
	)
	d.blackbox("cust", "Customer")
	p = d.pool("co", "Company (ERPNext)", [L_AR, L_SYS])
	p.start("S0", "Goods delivered / order ready to bill", "ar", 0)
	p.gw("G_SRC", "Invoice created from?", "ar", 1)
	p.task(
		"T_SIDN",
		"Create Sales Invoice from Delivery Note(s)",
		"ar",
		2,
		doctype="Sales Invoice",
		action="Delivery Note > Create > Sales Invoice (unbilled qty)",
		status="-> Draft",
	)
	p.task(
		"T_SISO",
		"Create Sales Invoice from Sales Order (optional Update Stock)",
		"ar",
		2,
		row=1,
		doctype="Sales Invoice",
		action="Sales Order > Create > Sales Invoice; tick Update Stock to deliver with the invoice",
		status="-> Draft",
		sle="With Update Stock: outward SLE (Stock model P08)",
		desc="A Quotation can also be invoiced directly (Quotation > Create > Sales Invoice).",
	)
	p.gw("G_SM", "", "ar", 3)
	p.task(
		"S_PREP",
		"Fetch payment schedule; allocate advances",
		"sys",
		4,
		type="service",
		doctype="Sales Invoice",
		action="validate: set_payment_schedule, set_advances",
		desc="Schedule from the Sales Order (auto-fetch), else Payment Terms Template, else one 100% row. "
		"Advances allocated only if 'Allocate Advances Automatically' is on.",
		config="Accounts Settings > Automatically Fetch Payment Terms / Allocate Advances Automatically",
	)
	p.task("T_SUB", "Review and submit Sales Invoice", "ar", 5, doctype="Sales Invoice", action="Submit", status="Draft -> Unpaid")
	p.task(
		"S_VAL",
		"Validate order / delivery requirement, rates, credit limits",
		"sys",
		6,
		type="rule",
		doctype="Sales Invoice",
		desc="Sales Order / Delivery Note Required; Maintain Same Rate; order not On Hold / Closed; credit limit "
		"and (v16, optional) overdue limit.",
	)
	p.boundary("B_VAL", "Validation error", "S_VAL", trigger="error", side="top", offset=0.85, exception=True)
	p.task("T_FIX", "Correct invoice or obtain credit approval", "ar", 7, row=1, exception=True, doctype="Sales Invoice", action="Edit draft")
	p.task(
		"S_GL",
		"Post GL: Dr Debtors, Cr Income and Taxes; link advances",
		"sys",
		7,
		type="service",
		doctype="GL Entry, Payment Ledger Entry",
		gl="Dr Debtors (receivable, party = customer), Cr Income per item (or deferred revenue), Cr taxes",
		sle="None (unless Update Stock)",
		status="-> Unpaid (or Paid / Partly Paid when advances cover it)",
	)
	p.gw("GM_W", "", "ar", 8)
	p.gw("G_EV", "What happens next?", "ar", 9, type="event")
	p.catch("C_PAY", "Customer payment received", "ar", 10, trigger="message")
	p.task(
		"T_PE",
		"Submit Payment Entry (Receive) allocated to the invoice(s)",
		"ar",
		11,
		doctype="Payment Entry",
		action="Sales Invoice > Create > Payment (or Payment Request > Create Payment Entry), Submit",
		gl="Dr Bank / Cash, Cr Debtors; exchange gain / loss Journal Entry created automatically",
		module="Accounts",
	)
	p.task(
		"S_PE",
		"Reduce invoice outstanding; update status",
		"sys",
		12,
		type="service",
		doctype="Sales Invoice, Payment Request",
		status="Sales Invoice -> Partly Paid / Paid; Payment Request -> Partially Paid / Paid",
	)
	p.gw("GM_O", "", "ar", 15)
	p.gw("G_OUT", "Outstanding remaining?", "ar", 16)
	p.end("E_PAID", "Invoice paid", "ar", 17)
	p.catch("C_DUE", "Due date passed (daily job sets Overdue)", "ar", 10, row=1, trigger="timer")
	p.gw("G_REM", "Follow-up action?", "ar", 11, row=1)
	p.task(
		"T_PREQ",
		"Send Payment Request for the amount due",
		"ar",
		12,
		row=2,
		doctype="Payment Request",
		action="Sales Invoice > Create > Payment Request (select schedule rows), Submit",
		status="-> Requested (email with print attached)",
		optional="Reminder option",
	)
	p.task(
		"T_DUN",
		"Create and submit Dunning (fee, interest, letter)",
		"ar",
		13,
		row=3,
		doctype="Dunning",
		action="Sales Invoice > Create > Dunning, Submit",
		status="-> Unresolved (Resolved automatically when the invoice is paid)",
		gl="None on the Dunning; fee and interest are booked as a deduction when paid",
		optional="Reminder option",
	)
	p.gw("GM_R", "", "ar", 14, row=1)
	p.catch("C_DISP", "Customer disputes or returns goods", "ar", 10, row=4, trigger="message")
	p.task(
		"CA_RET",
		"Sales Return and Credit Note (S04)",
		"ar",
		11,
		row=4,
		type="call",
		calls="Process_S04_co",
		doctype="Sales Invoice (Is Return)",
	)

	p.chain("S0", "G_SRC")
	p.seq("G_SRC", "T_SIDN", "Delivery Note", default=True)
	p.seq("G_SRC", "T_SISO", "Sales Order")
	p.seq("T_SIDN", "G_SM")
	p.seq("T_SISO", "G_SM")
	p.chain("G_SM", "S_PREP", "T_SUB", "S_VAL", "S_GL", "GM_W", "G_EV")
	p.seq("B_VAL", "T_FIX")
	p.seq("T_FIX", "G_SM", route="up")
	for c in ("C_PAY", "C_DUE", "C_DISP"):
		p.seq("G_EV", c)
	p.chain("C_PAY", "T_PE", "S_PE", "GM_O", "G_OUT")
	p.seq("G_OUT", "E_PAID", "No", default=True)
	p.seq("G_OUT", "GM_W", "Yes", route="up", gap=30)
	p.seq("C_DUE", "G_REM")
	p.seq("G_REM", "T_PREQ", "Payment Request")
	p.seq("G_REM", "T_DUN", "Dunning")
	p.seq("G_REM", "GM_R", "Wait", default=True)
	p.seq("T_PREQ", "GM_R")
	p.seq("T_DUN", "GM_R")
	p.seq("GM_R", "GM_W", route="up")
	p.seq("C_DISP", "CA_RET")
	p.seq("CA_RET", "GM_O")

	d.msg("T_SUB", "cust", "Sales Invoice")
	d.msg("cust", "C_PAY", "Payment")
	d.msg("T_PREQ", "cust", "Payment Request")
	d.msg("T_DUN", "cust", "Dunning letter")

	p.store("DS_GL", GL, "sys", 7.4, 1.3)
	p.store("DS_PLE", PLE, "sys", 8.6, 1.3)
	p.store("DS_GL2", GL, "sys", 12, 1.3)
	p.writes("S_GL", "DS_GL")
	p.writes("S_GL", "DS_PLE")
	p.writes("S_PE", "DS_GL2")
	p.note(
		"N_REC",
		"Advances and credit notes not allocated on the invoice are matched later with Payment Reconciliation.",
		"ar",
		18,
		0.3,
		attach="E_PAID",
		width=220,
	)
	return d
