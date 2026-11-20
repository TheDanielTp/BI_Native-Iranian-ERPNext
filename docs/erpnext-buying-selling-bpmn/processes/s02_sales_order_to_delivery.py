from bpmn_dsl import Diagram

from ._common import ERP, GL, L_AR, L_SAL, L_SMGR, L_SYS, L_WH, PERPETUAL, SLE


def build():
	d = Diagram(
		"S02",
		"Sales Order to Delivery",
		purpose="Confirm a customer order, protect the company with the credit-limit check and optional advance "
		"payment, and deliver the goods (in one or several deliveries) from stock.",
		trigger="The customer confirms an order (accepted Quotation, purchase order or Blanket Order call-off).",
		participants="Customer (external), Sales, Sales Manager / Credit Controller, Warehouse, Accounts "
		"Receivable, ERPNext.",
		completion="Sales Order fully delivered (billing continues in S03) or Closed.",
		scope="Commercial side of the Sales Order up to the Delivery Note. Picking, packing, batch / serial and "
		"stock reservation detail is in the Stock model (P08); invoicing and payment are S03.",
		explain="The credit-limit check is a validation on submit: an ordinary user is blocked, a user with the "
		"Credit Controller role can submit. The advance-payment branch is optional; deliveries loop until the "
		"order is fully delivered or closed.",
		assumptions=[
			"Order type 'Sales' (the 'Skip Delivery Note' option exists only for order type Maintenance).",
			"Stock is available; make-to-order supply is out of scope here (Stock model P02 / P13).",
		],
		config=[
			"Customer > Credit Limit per company (else Customer Group, else Company); Bypass Credit Limit Check at "
			"Sales Order; Accounts Settings > Role allowed to bypass credit limit.",
			"Selling Settings > Maintain Same Rate Throughout Sales Cycle (vs Quotation); Blanket Order Allowance.",
			"Stock Settings > Enable Stock Reservation (hard reservation on submit).",
			"Selling Settings > Sales Order Required (blocks a Delivery Note without an order).",
		],
		unverified=[
			"'To Pay' / advance payment status is driven by Payment Requests only; a Payment Entry without a "
			"Payment Request leaves the status 'Not Requested'.",
		],
		sources=[
			ERP + "selling/doctype/sales_order/sales_order.py:252, 472-652, 981-999, 1166-1331",
			ERP + "selling/doctype/customer/customer.py:614-728, 804-918 (credit limit)",
			ERP + "controllers/status_updater.py:42-65; controllers/accounts_controller.py:2404-2432",
			ERP + "stock/doctype/delivery_note/delivery_note.py:280-293, 447-479",
		],
	)
	d.blackbox("cust", "Customer")
	p = d.pool("co", "Company (ERPNext)", [L_SAL, L_SMGR, L_WH, L_AR, L_SYS])
	p.start("S0", "Customer confirms order", "sal", 0, trigger="message")
	p.gw("G_SRC", "Order based on?", "sal", 1)
	p.task(
		"T_SOQ",
		"Create Sales Order from Quotation",
		"sal",
		2,
		doctype="Sales Order",
		action="Quotation > Create > Sales Order (balance qty only)",
		status="-> Draft",
		desc="Customer auto-created if the Quotation was for a Lead / Prospect (S01).",
	)
	p.task(
		"T_SOD",
		"Create Sales Order directly or from a Blanket Order",
		"sal",
		2,
		row=1,
		doctype="Sales Order",
		action="New, or Blanket Order (Selling) > Create Sales Order",
		status="-> Draft",
		config="Blanket Order qty limit + Selling Settings blanket_order_allowance",
	)
	p.gw("G_SM", "", "sal", 3)
	p.task(
		"T_SOSUB",
		"Set delivery date and payment terms; submit Sales Order",
		"sal",
		4,
		doctype="Sales Order",
		action="Submit",
		status="Draft -> To Deliver and Bill",
		sle="No SLE; Bin.reserved_qty (soft reservation); optional Stock Reservation Entries",
		gl="None",
		desc="Rates checked against the Quotation when 'Maintain Same Rate' is on (Stop / Warn).",
	)
	p.task(
		"S_CL",
		"Credit limit check (outstanding + open orders vs limit)",
		"sys",
		5,
		type="rule",
		doctype="Sales Order",
		action="on_submit: check_credit_limit",
		desc="Outstanding = receivable GL balance + unbilled open Sales Orders + unbilled Delivery Notes without "
		"an order. Skipped when the customer's limit row has 'Bypass Credit Limit Check at Sales Order'.",
		source=ERP + "selling/doctype/customer/customer.py:614-672",
	)
	p.boundary("B_CL", "Credit limit exceeded", "S_CL", trigger="error", side="top", offset=0.85, exception=True)
	p.task(
		"T_CC",
		"Credit Controller approves and submits, or raises the limit",
		"smgr",
		6,
		exception=True,
		doctype="Sales Order / Customer",
		action="Submit with the Credit Controller role, or edit Customer > Credit Limit",
		config="Accounts Settings > Role allowed to bypass credit limit",
	)
	p.task(
		"S_SO",
		"Order confirmed: status To Deliver and Bill",
		"sys",
		7,
		type="service",
		doctype="Sales Order",
		status="-> To Deliver and Bill; Quotation -> Ordered; Opportunity -> Converted",
	)
	p.gw("G_ADV", "Advance payment required?", "sal", 8)
	p.task(
		"T_PR",
		"Send Payment Request (Inward) for the advance",
		"ar",
		9,
		doctype="Payment Request",
		action="Sales Order > Create > Payment Request, Submit (emails the request)",
		status="Payment Request -> Requested; Sales Order -> To Pay",
		optional="Only when an advance is agreed",
		module="Accounts",
	)
	p.catch("C_PAY", "Advance received", "ar", 10, trigger="message")
	p.task(
		"T_PE",
		"Submit Payment Entry (Receive) against the Sales Order",
		"ar",
		11,
		doctype="Payment Entry",
		action="Sales Order > Create > Payment, Submit",
		status="Payment Request -> Paid; advance waits to be allocated to the invoice",
		gl="Dr Bank / Cash, Cr Debtors (or Advance Received account if the Company books advances separately)",
		module="Accounts",
	)
	p.gw("G_AM", "", "sal", 12)
	p.gw("GM_DEL", "", "wh", 13)
	p.task(
		"T_DN",
		"Pick, pack and submit Delivery Note from the Sales Order",
		"wh",
		14,
		doctype="Delivery Note",
		action="Sales Order > Create > Delivery Note (pending qty), Submit",
		status="Delivery Note -> To Bill; Sales Order per_delivered",
		desc="Blocked while the Sales Order is On Hold or Closed. Detail in Stock model P08.",
		module="Stock",
	)
	p.task(
		"S_DN",
		"Post stock out and cost of goods sold",
		"sys",
		15,
		type="service",
		doctype="Delivery Note",
		sle="Outward SLE; Bin.actual_qty and reserved_qty down",
		gl="Dr Cost of Goods Sold, Cr Stock In Hand",
		config=PERPETUAL,
		module="Stock",
	)
	p.task(
		"CA_INV",
		"Invoice to Cash (S03)",
		"ar",
		16,
		type="call",
		calls="Process_S03_co",
		doctype="Sales Invoice, Payment Entry",
		desc="Billing can follow each delivery or several deliveries together.",
	)
	p.gw("G_REM", "Remaining qty to deliver?", "sal", 17)
	p.task(
		"T_CLOSE",
		"Close Sales Order",
		"sal",
		18,
		row=1,
		doctype="Sales Order",
		action="Status > Close",
		status="-> Closed",
		sle="Remaining Bin.reserved_qty released",
	)
	p.end("E_DONE", "Order fully delivered", "sal", 19)
	p.end("E_CL", "Order closed", "sal", 19, row=1)

	p.chain("S0", "G_SRC")
	p.seq("G_SRC", "T_SOQ", "Quotation", default=True)
	p.seq("G_SRC", "T_SOD", "Direct / Blanket Order")
	p.seq("T_SOQ", "G_SM")
	p.seq("T_SOD", "G_SM")
	p.gw("GM_OK", "", "sys", 6)
	p.chain("G_SM", "T_SOSUB", "S_CL", "GM_OK", "S_SO", "G_ADV")
	p.seq("B_CL", "T_CC")
	p.seq("T_CC", "GM_OK")
	p.seq("G_ADV", "T_PR", "Yes")
	p.seq("G_ADV", "G_AM", "No", default=True)
	p.chain("T_PR", "C_PAY", "T_PE")
	p.seq("T_PE", "G_AM")
	p.chain("G_AM", "GM_DEL", "T_DN", "S_DN", "CA_INV", "G_REM")
	p.seq("G_REM", "GM_DEL", "Yes, next delivery", default=True)
	p.seq("G_REM", "E_DONE", "No")
	p.seq("G_REM", "T_CLOSE", "Rest cancelled")
	p.seq("T_CLOSE", "E_CL")

	d.msg("cust", "S0", "Purchase order")
	d.msg("T_PR", "cust", "Payment request", dx=-20)
	d.msg("cust", "C_PAY", "Advance payment")
	d.msg("T_DN", "cust", "Goods + Delivery Note")

	p.store("DS_SLE", SLE, "sys", 14.4, 1.3)
	p.store("DS_GL", GL, "sys", 15.6, 1.3)
	p.writes("S_DN", "DS_SLE")
	p.writes("S_DN", "DS_GL")
	p.doc("D_SO", "Sales Order [To Deliver and Bill]", "sal", 4, 1)
	p.writes("T_SOSUB", "D_SO")
	p.note(
		"N_HOLD",
		"Hold / Close / Re-open are available while the order is not fully delivered or billed; On Hold and "
		"Closed block Delivery Notes and Sales Invoices.",
		"smgr",
		14,
		0.3,
		attach="G_REM",
		width=250,
	)
	return d
