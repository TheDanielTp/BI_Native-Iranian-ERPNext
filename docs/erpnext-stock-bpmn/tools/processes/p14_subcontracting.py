from bpmn_dsl import Diagram

from ._common import BIN, ERP, GL, L_ACC, L_PUR, L_SYS, L_WH, PERPETUAL, SLE


def build():
	d = Diagram(
		"P14",
		"Subcontracting (Outsourced Manufacturing)",
		purpose="Have a supplier convert company-owned raw materials into a finished or semi-finished item: order the "
		"service, send materials to the subcontractor's (supplier) warehouse, receive the finished goods while "
		"consuming the supplied materials, return excess materials and pay for the service.",
		trigger="Need for an item that is made by a subcontractor (Material Request type Subcontracting, Production "
		"Plan sub-assembly of type Subcontract, or a buyer decision).",
		participants="Subcontractor (external), Purchasing, Warehouse, Accounting, ERPNext.",
		completion="Subcontracting Order Completed (or Closed), excess materials returned, service invoice booked.",
		scope="v14+ subcontracting with Subcontracting Order and Subcontracting Receipt. The legacy flow on Purchase "
		"Receipt (is_old_subcontracting_flow) only exists for migrated POs and is not modelled.",
		explain="The supplier warehouse is a company warehouse that represents stock held at the subcontractor; "
		"materials stay on the company's books until the Subcontracting Receipt consumes them.",
		assumptions=["Perpetual inventory is enabled."],
		config=[
			"Buying Settings > Auto Create Subcontracting Order / Auto Create Purchase Receipt.",
			"Subcontracting BOM (service item to finished good mapping) and the item BOM.",
			"Subcontracting Order > Reserve Stock; Item > Inspection Required before Purchase.",
		],
		unverified=[
			"GL of the service Purchase Invoice / auto-created Purchase Receipt for the service item was not traced "
			"in detail.",
		],
		sources=[
			ERP + "subcontracting/doctype/subcontracting_order/subcontracting_order.py:125-405",
			ERP + "controllers/subcontracting_controller.py:1181-1239, 1384-1572",
			ERP + "subcontracting/doctype/subcontracting_receipt/subcontracting_receipt.py:171-188, 683-1103",
			ERP + "buying/doctype/purchase_order/purchase_order.py:697-700, 962",
		],
	)
	d.blackbox("sub", "Subcontractor (Supplier)")
	p = d.pool("co", "Company (ERPNext)", [L_PUR, L_WH, L_ACC, L_SYS])
	p.start("S0", "Subcontracted item needed", "pur", 0)
	p.task(
		"T_PO",
		"Create and submit subcontracted Purchase Order",
		"pur",
		1,
		doctype="Purchase Order (Is Subcontracted)",
		action="Create (service item + finished good + qty), Submit",
		status="-> To Receive and Bill",
		module="Buying",
	)
	p.gw("G_AUTO", "Auto-create Subcontracting Order?", "pur", 2)
	p.task(
		"S_SCOAUTO",
		"Create draft Subcontracting Order",
		"sys",
		3,
		type="service",
		doctype="Subcontracting Order",
		action="On Purchase Order submit",
		config="Buying Settings > Auto Create Subcontracting Order",
	)
	p.task(
		"T_SCOM",
		"Create Subcontracting Order from the Purchase Order",
		"pur",
		3,
		row=1,
		doctype="Subcontracting Order",
		action="Purchase Order > Create > Subcontracting Order",
	)
	p.gw("G_AM", "", "pur", 4)
	p.task(
		"T_SCO",
		"Check supplied materials and warehouses; submit order",
		"pur",
		5,
		doctype="Subcontracting Order",
		action="Submit",
		status="Draft -> Open",
		desc="Supplied items exploded from the BOM; reserve warehouse and supplier warehouse set.",
	)
	p.task(
		"S_SCO",
		"Update Bin ordered / reserved-for-subcontract qty",
		"sys",
		6,
		type="service",
		doctype="Subcontracting Order",
		sle="No SLE; Bin.ordered_qty (finished good), Bin.reserved_qty_for_sub_contract (materials); optional "
		"Stock Reservation Entries",
	)
	p.task(
		"T_SEND",
		"Submit Stock Entry 'Send to Subcontractor'",
		"wh",
		7,
		doctype="Stock Entry",
		action="Subcontracting Order > Transfer Material; Submit",
		desc="From reserve / source warehouse to the supplier warehouse.",
	)
	p.task(
		"S_SEND",
		"Post SLE to supplier warehouse and GL; update supplied qty",
		"sys",
		8,
		type="service",
		doctype="Stock Entry",
		sle="Out of source, into supplier warehouse; reserved-for-subcontract qty reduced",
		gl="Dr supplier warehouse account, Cr source warehouse account",
		status="Subcontracting Order -> Partial Material Transferred / Material Transferred",
		config=PERPETUAL + " (GL leg)",
	)
	p.gw("GM_RCV", "", "wh", 9)
	p.catch("C_FG", "Finished goods arrive", "wh", 10, trigger="message")
	p.task(
		"T_SCR",
		"Create Subcontracting Receipt (accepted, rejected, consumed)",
		"wh",
		11,
		doctype="Subcontracting Receipt",
		action="Subcontracting Order > Create > Subcontracting Receipt, Save",
		desc="Consumed materials proposed per BOM / transferred materials; rejected qty needs a Rejected Warehouse.",
	)
	p.gw("G_QI", "Inspection required?", "wh", 12)
	p.task("CA_QI", "Incoming Quality Inspection (P03)", "wh", 13, row=1, type="call", calls="Process_P03_co", doctype="Quality Inspection")
	p.gw("G_QM", "", "wh", 14)
	p.task("T_SCRSUB", "Submit Subcontracting Receipt", "wh", 15, doctype="Subcontracting Receipt", action="Submit", status="-> Completed")
	p.task(
		"S_SCR",
		"Post SLE: FG in, rejected in, materials consumed",
		"sys",
		16,
		type="service",
		doctype="Subcontracting Receipt",
		sle="FG into accepted warehouse at material + service cost; rejected qty into Rejected Warehouse at zero rate; "
		"materials out of supplier warehouse (consumed qty)",
		status="Subcontracting Order -> Partially Received / Completed; PO received qty",
	)
	p.task(
		"S_GLSCR",
		"Post GL: Dr FG stock, Cr consumed stock and service cost",
		"sys",
		17,
		type="service",
		doctype="GL Entry",
		gl="Dr FG warehouse account; Cr item expense by material value and service expense by service cost; "
		"materials: Cr supplier warehouse account, Dr expense; additional costs; rounding to Stock Adjustment",
		config=PERPETUAL,
	)
	p.task(
		"S_PR",
		"Auto-create draft Purchase Receipt for the service PO",
		"sys",
		18,
		type="service",
		doctype="Purchase Receipt",
		config="Buying Settings > Auto Create Purchase Receipt",
		optional="Only when the setting is on",
	)
	p.task(
		"T_PI",
		"Book Purchase Invoice for the subcontracting service",
		"acc",
		19,
		doctype="Purchase Invoice",
		action="Create from the subcontracted Purchase Order (or receipt), Submit",
		module="Accounts",
	)
	p.gw("G_PART", "All finished goods received?", "pur", 20)
	p.gw("G_EX", "Excess materials at subcontractor?", "wh", 21)
	p.task(
		"T_RET",
		"Return of Components (Material Transfer, Is Return)",
		"wh",
		22,
		row=1,
		doctype="Stock Entry (Material Transfer, Is Return)",
		action="Subcontracting Order > Return of Components, Submit",
		sle="Out of supplier warehouse, back to source",
		gl="Between warehouse accounts",
		optional="Only when materials remain at the subcontractor",
	)
	p.gw("G_EM", "", "wh", 23)
	p.end("E_DONE", "Subcontracting completed", "wh", 24)

	p.chain("S0", "T_PO", "G_AUTO")
	p.seq("G_AUTO", "S_SCOAUTO", "Yes")
	p.seq("G_AUTO", "T_SCOM", "No", default=True)
	p.seq("S_SCOAUTO", "G_AM")
	p.seq("T_SCOM", "G_AM")
	p.chain("G_AM", "T_SCO", "S_SCO", "T_SEND", "S_SEND", "GM_RCV", "C_FG", "T_SCR", "G_QI")
	p.seq("G_QI", "CA_QI", "Yes")
	p.seq("G_QI", "G_QM", "No", default=True)
	p.seq("CA_QI", "G_QM")
	p.chain("G_QM", "T_SCRSUB", "S_SCR", "S_GLSCR", "S_PR", "T_PI", "G_PART")
	p.seq("G_PART", "GM_RCV", "No, next delivery", default=True)
	p.seq("G_PART", "G_EX", "Yes")
	p.seq("G_EX", "T_RET", "Yes")
	p.seq("G_EX", "G_EM", "No", default=True)
	p.seq("T_RET", "G_EM")
	p.seq("G_EM", "E_DONE")

	d.msg("T_PO", "sub", "Purchase Order")
	d.msg("T_SEND", "sub", "Raw materials")
	d.msg("sub", "C_FG", "Finished goods")
	d.msg("sub", "T_PI", "Service invoice")
	d.msg("sub", "T_RET", "Excess materials")

	p.store("DS_BIN", BIN, "sys", 6, 1.3)
	p.store("DS_SLE", SLE, "sys", 8, 1.3)
	p.store("DS_SLE2", SLE, "sys", 16, 1.3)
	p.store("DS_GL", GL, "sys", 17.3, 1.3)
	p.writes("S_SCO", "DS_BIN")
	p.writes("S_SEND", "DS_SLE")
	p.writes("S_SCR", "DS_SLE2")
	p.writes("S_GLSCR", "DS_GL")
	p.note(
		"N_SW",
		"The supplier warehouse is a company warehouse: materials at the subcontractor remain company stock until "
		"consumed by the receipt.",
		"acc",
		8,
		0.2,
		attach="S_SEND",
		width=240,
	)
	return d
