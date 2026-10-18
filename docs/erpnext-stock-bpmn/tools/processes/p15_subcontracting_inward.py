from bpmn_dsl import Diagram

from ._common import ERP, GL, L_ACC, L_SAL, L_SYS, L_WH, PERPETUAL, SLE


def build():
	d = Diagram(
		"P15",
		"Subcontracting Inward (Job Work for Customers)",
		purpose="Process customer-owned materials into finished goods for a customer (the company acts as the "
		"subcontractor): receive the materials at zero value, manufacture, deliver, return unused materials and "
		"invoice the job work.",
		trigger="A customer orders job work and supplies (some of) the raw materials.",
		participants="Customer (external), Sales, Warehouse, Production, Accounting, ERPNext.",
		completion="Subcontracting Inward Order Delivered / Closed and the job work invoiced.",
		scope="New in v16: Subcontracting Inward Order and the Stock Entry purposes Receive from Customer, Return Raw "
		"Material to Customer, Subcontracting Delivery and Subcontracting Return. Manufacturing itself is P13.",
		explain="Customer materials are held in a customer warehouse at zero valuation; their cost is tracked "
		"separately so that it is not capitalised into the company's inventory value.",
		assumptions=["Perpetual inventory is enabled.", "Feature is v16-specific; earlier versions lack these doctypes."],
		config=[
			"Sales Order > Is Subcontracted; customer warehouse must belong to the customer.",
			"Company > Default Expense Account (forced on Subcontracting Delivery).",
		],
		unverified=[
			"Exact status transitions of the Subcontracting Inward Order per step (statuses: Draft, Open, Ongoing, "
			"Produced, Delivered, Returned, Cancelled, Closed).",
			"Billing detail: the Sales Invoice made from a subcontracted Sales Order adds the company's own "
			"raw-material rows (add_self_rm); its GL was not traced.",
		],
		sources=[
			ERP + "subcontracting/doctype/subcontracting_inward_order/subcontracting_inward_order.py:80-561",
			ERP + "controllers/subcontracting_inward_controller.py:37, 556-561",
			ERP + "selling/doctype/sales_order/sales_order.py:1515, 2097",
			ERP + "stock/doctype/stock_entry/stock_entry.py:684-698, 840-841",
		],
	)
	d.blackbox("cust", "Customer")
	p = d.pool("co", "Company (ERPNext)", [L_SAL, L_WH, ("mfg", "Production (Manufacturing User)"), L_ACC, L_SYS])
	p.start("S0", "Customer orders job work", "sal", 0, trigger="message")
	p.task(
		"T_SO",
		"Create and submit Sales Order (Is Subcontracted)",
		"sal",
		1,
		doctype="Sales Order",
		action="Create, tick Is Subcontracted, Submit",
		version="v16",
	)
	p.task(
		"T_SIO",
		"Create and submit Subcontracting Inward Order",
		"sal",
		2,
		doctype="Subcontracting Inward Order",
		action="Sales Order > Create > Subcontracting Inward Order, Submit",
		status="Draft -> Open",
		version="v16",
	)
	p.catch("C_RM", "Customer materials arrive", "wh", 3, trigger="message")
	p.task(
		"T_RCV",
		"Submit Stock Entry 'Receive from Customer'",
		"wh",
		4,
		doctype="Stock Entry (Receive from Customer)",
		action="From Subcontracting Inward Order (make_rm_stock_entry_inward), Submit",
		version="v16",
	)
	p.task(
		"S_RCV",
		"Post SLE into customer warehouse at zero value",
		"sys",
		5,
		type="service",
		doctype="Stock Entry",
		sle="Inward SLE at valuation 0; customer_provided_item_cost tracked separately; inward order received qty",
		gl="No inventory value, so no stock GL amount",
	)
	p.task(
		"CA_MFG",
		"Make Work Order from the inward order and manufacture (P13)",
		"mfg",
		6,
		type="call",
		calls="Process_P13_co",
		doctype="Work Order, Stock Entry (Manufacture)",
		action="Subcontracting Inward Order make_work_order",
	)
	p.task(
		"T_DEL",
		"Submit Stock Entry 'Subcontracting Delivery'",
		"wh",
		7,
		doctype="Stock Entry (Subcontracting Delivery)",
		action="From Subcontracting Inward Order (make_subcontracting_delivery), Submit",
		version="v16",
	)
	p.task(
		"S_DEL",
		"Post SLE (finished goods out) and GL",
		"sys",
		8,
		type="service",
		doctype="Stock Entry",
		sle="Finished goods out of the warehouse; inward order delivered qty",
		gl="Dr Company Default Expense Account, Cr warehouse inventory account",
		config=PERPETUAL,
	)
	p.task(
		"T_SI",
		"Invoice the job work (Sales Invoice from Sales Order)",
		"acc",
		9,
		doctype="Sales Invoice",
		action="Sales Order > Create > Sales Invoice, Submit",
		gl="Dr Debtors, Cr Income",
		module="Accounts",
	)
	p.gw("G_EXC", "Unused customer materials?", "wh", 10)
	p.task(
		"T_RRM",
		"Submit 'Return Raw Material to Customer'",
		"wh",
		11,
		row=1,
		doctype="Stock Entry (Return Raw Material to Customer)",
		action="From Subcontracting Inward Order (make_rm_return), Submit",
		sle="Out of customer warehouse (zero value)",
		version="v16",
	)
	p.gw("G_EXM", "", "wh", 12)
	p.gw("G_CRET", "Customer returns finished goods?", "wh", 13)
	p.task(
		"T_SRET",
		"Submit Stock Entry 'Subcontracting Return'",
		"wh",
		14,
		row=1,
		doctype="Stock Entry (Subcontracting Return)",
		action="From Subcontracting Inward Order (make_subcontracting_return), Submit",
		sle="Inward into target warehouse",
		version="v16",
		exception=True,
	)
	p.gw("G_CRM", "", "wh", 15)
	p.end("E_DONE", "Inward order Delivered / Closed", "wh", 16)

	p.chain("S0", "T_SO", "T_SIO", "C_RM", "T_RCV", "S_RCV", "CA_MFG", "T_DEL", "S_DEL", "T_SI", "G_EXC")
	p.seq("G_EXC", "T_RRM", "Yes")
	p.seq("G_EXC", "G_EXM", "No", default=True)
	p.seq("T_RRM", "G_EXM")
	p.seq("G_EXM", "G_CRET")
	p.seq("G_CRET", "T_SRET", "Yes")
	p.seq("G_CRET", "G_CRM", "No", default=True)
	p.seq("T_SRET", "G_CRM")
	p.seq("G_CRM", "E_DONE")

	d.msg("cust", "S0", "Job-work order")
	d.msg("cust", "C_RM", "Customer materials")
	d.msg("T_DEL", "cust", "Finished goods")
	d.msg("T_SI", "cust", "Invoice")
	d.msg("T_RRM", "cust", "Unused materials")
	d.msg("cust", "T_SRET", "Returned goods")

	p.store("DS_SLE", SLE, "sys", 5, 1.3)
	p.store("DS_GL", GL, "sys", 8, 1.3)
	p.writes("S_RCV", "DS_SLE")
	p.writes("S_DEL", "DS_SLE")
	p.writes("S_DEL", "DS_GL")
	return d
