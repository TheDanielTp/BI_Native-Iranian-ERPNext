from bpmn_dsl import Diagram

from ._common import ERP, GL, L_AP, L_PMGR, L_PUR, L_SYS, L_WH, PERPETUAL, SLE


def build():
	d = Diagram(
		"B02",
		"Purchase Order to Receipt",
		purpose="Place a binding order with the chosen supplier, pay an agreed advance if needed, and receive the goods "
		"(in one or several deliveries) into stock.",
		trigger="A supplier and price are chosen (Supplier Quotation, Material Request, Blanket Order or direct).",
		participants="Supplier (external), Purchasing, Purchase Manager (approver), Warehouse, Accounts Payable, ERPNext.",
		completion="Purchase Order fully received (billing continues in B03) or Closed.",
		scope="Commercial side of the Purchase Order and the receipt. Quality inspection, rejected quantities, putaway "
		"and valuation are in the Stock model (P02, P03); invoicing and payment are B03.",
		explain="Submission validations act as the approval gate: an Authorization Rule blocks submit for users "
		"without the approving role (there is no 'pending approval' status). The advance branch is optional; "
		"receipts loop until the order is complete or closed.",
		assumptions=["Perpetual inventory is enabled for the receipt's GL."],
		config=[
			"Authorization Rule (Grand Total based for buying documents).",
			"Supplier > On Hold (Hold Type All / Invoices) and Supplier Scorecard 'Prevent / Warn POs'.",
			"Buying Settings > Maintain Same Rate Throughout the Purchase Cycle (Stop / Warn), Over Order Allowance, "
			"Blanket Order Allowance, Allow Multiple Items.",
			"Buying Settings > Purchase Order Required (blocks receipts / invoices without an order).",
		],
		unverified=[
			"PO status 'To Pay' is written by the status updater but missing from the field's options.",
			"Sending the PO uses the generic Frappe e-mail / portal; no ERPNext-specific send step exists.",
		],
		sources=[
			ERP + "buying/doctype/purchase_order/purchase_order.py:175-303, 430-466, 732-860, 947-951",
			ERP + "controllers/accounts_controller.py:184-201, 2404-2432 (supplier hold, advance status)",
			ERP + "setup/doctype/authorization_control/authorization_control.py:59-60, 153-155",
			ERP + "accounts/doctype/payment_request/payment_request.py:226-227, 968-1035",
			ERP + "accounts/doctype/payment_order/payment_order.py:38-125",
		],
	)
	d.blackbox("sup", "Supplier")
	p = d.pool("co", "Company (ERPNext)", [L_PUR, L_PMGR, L_WH, L_AP, L_SYS])
	p.start("S0", "Supplier and price chosen", "pur", 0)
	p.gw("G_SRC", "Order created from?", "pur", 1)
	p.task(
		"T_POSQ",
		"Create Purchase Order from Supplier Quotation",
		"pur",
		2,
		doctype="Purchase Order",
		action="Supplier Quotation > Create > Purchase Order",
		status="-> Draft",
	)
	p.task(
		"T_POD",
		"Create PO from Material Request, Blanket Order or blank",
		"pur",
		2,
		row=1,
		doctype="Purchase Order",
		action="Material Request / Blanket Order (Purchasing) > Create > Purchase Order, or new",
		status="-> Draft",
	)
	p.gw("G_SM", "", "pur", 3)
	p.task("T_POSUB", "Submit Purchase Order", "pur", 4, doctype="Purchase Order", action="Submit", status="Draft -> To Receive and Bill")
	p.task(
		"S_VAL",
		"Validate supplier, quantities, rates and authorization",
		"sys",
		5,
		type="rule",
		doctype="Purchase Order",
		desc="Supplier on hold / frozen / disabled; scorecard Prevent POs; MR over-order and Blanket Order limits; "
		"same rate as the Supplier Quotation (Stop / Warn); Authorization Rule on submit.",
	)
	p.boundary("B_VAL", "Not allowed", "S_VAL", trigger="error", side="top", offset=0.85, exception=True)
	p.task(
		"T_APP",
		"Approver submits, or the issue is resolved",
		"pmgr",
		6,
		exception=True,
		doctype="Purchase Order",
		action="Submit by a user with the role / user named in the Authorization Rule",
		config="Authorization Rule",
	)
	p.task(
		"S_PO",
		"Order open: Bin ordered qty, Material Request ordered",
		"sys",
		7,
		type="service",
		doctype="Purchase Order",
		status="-> To Receive and Bill; Material Request -> Ordered / Partially Ordered",
		sle="No SLE; Bin.ordered_qty up",
		gl="None",
	)
	p.task(
		"T_SEND",
		"Send Purchase Order to supplier (e-mail / portal)",
		"pur",
		8,
		doctype="Purchase Order",
		action="Email from the form; supplier portal shows Purchase Orders",
	)
	p.gw("G_ADV", "Advance payment agreed?", "pur", 9)
	p.task(
		"T_PRQ",
		"Raise Payment Request (Outward); optional Payment Order",
		"ap",
		10,
		doctype="Payment Request, Payment Order",
		action="Purchase Order > Create > Payment Request, Submit; group requests in a Payment Order for the bank",
		status="Payment Request -> Initiated (-> Payment Ordered); PO advance status Initiated (-> To Pay)",
		optional="Payment Request is optional; a Payment Entry can be made directly",
		module="Accounts",
	)
	p.task(
		"T_PEA",
		"Submit Payment Entry (Pay) against the Purchase Order",
		"ap",
		11,
		doctype="Payment Entry",
		action="Purchase Order > Create > Payment (or Payment Request > Create Payment Entry), Submit",
		gl="Dr Creditors (or Advance Paid account if the Company books advances separately), Cr Bank",
		status="Payment Request -> Paid; advance later allocated on the Purchase Invoice",
		module="Accounts",
	)
	p.gw("G_AM", "", "pur", 12)
	p.gw("GM_RCV", "", "wh", 13)
	p.catch("C_GOODS", "Goods arrive", "wh", 14, trigger="message")
	p.task(
		"T_PR",
		"Inspect and submit Purchase Receipt from the PO",
		"wh",
		15,
		doctype="Purchase Receipt",
		action="Purchase Order > Create > Purchase Receipt (pending qty), Submit",
		status="-> To Bill; PO per_received",
		desc="Quality inspection, rejected qty and putaway: Stock model P02 / P03. Blocked while the PO is On Hold "
		"or Closed.",
		module="Stock",
	)
	p.task(
		"S_PR",
		"Post stock in: Dr Stock, Cr Stock Received But Not Billed",
		"sys",
		16,
		type="service",
		doctype="Purchase Receipt",
		sle="Inward SLE; Bin.actual_qty up, Bin.ordered_qty down",
		gl="Dr Stock In Hand, Cr Stock Received But Not Billed",
		config=PERPETUAL,
		module="Stock",
	)
	p.gw("G_REM", "Remaining qty expected?", "pur", 17)
	p.task(
		"T_CLOSE",
		"Close Purchase Order",
		"pur",
		18,
		row=1,
		doctype="Purchase Order",
		action="Status > Close",
		status="-> Closed",
		sle="Remaining Bin.ordered_qty released",
	)
	p.end("E_DONE", "Order fully received (billing in B03)", "pur", 19)
	p.end("E_CL", "Order closed", "pur", 19, row=1)

	p.chain("S0", "G_SRC")
	p.seq("G_SRC", "T_POSQ", "Supplier Quotation", default=True)
	p.seq("G_SRC", "T_POD", "Other source")
	p.seq("T_POSQ", "G_SM")
	p.seq("T_POD", "G_SM")
	p.gw("GM_OK", "", "sys", 6)
	p.chain("G_SM", "T_POSUB", "S_VAL", "GM_OK", "S_PO", "T_SEND", "G_ADV")
	p.seq("B_VAL", "T_APP")
	p.seq("T_APP", "GM_OK")
	p.seq("G_ADV", "T_PRQ", "Yes")
	p.seq("G_ADV", "G_AM", "No", default=True)
	p.seq("T_PRQ", "T_PEA")
	p.seq("T_PEA", "G_AM")
	p.chain("G_AM", "GM_RCV", "C_GOODS", "T_PR", "S_PR", "G_REM")
	p.seq("G_REM", "GM_RCV", "Yes, next delivery", default=True)
	p.seq("G_REM", "E_DONE", "No")
	p.seq("G_REM", "T_CLOSE", "Short-close")
	p.seq("T_CLOSE", "E_CL")

	d.msg("T_SEND", "sup", "Purchase Order")
	d.msg("T_PEA", "sup", "Advance payment")
	d.msg("sup", "C_GOODS", "Goods + delivery note")

	p.store("DS_SLE", SLE, "sys", 15.4, 1.3)
	p.store("DS_GL", GL, "sys", 16.6, 1.3)
	p.writes("S_PR", "DS_SLE")
	p.writes("S_PR", "DS_GL")
	p.note(
		"N_HOLD",
		"Hold / Resume / Close / Re-open are available after submit; On Hold and Closed block receipts and invoices.",
		"pmgr",
		14,
		0.3,
		attach="G_REM",
		width=240,
	)
	return d
