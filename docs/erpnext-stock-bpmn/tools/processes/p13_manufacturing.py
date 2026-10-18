from bpmn_dsl import Diagram

from ._common import BIN, ERP, GL, L_SYS, L_WH, PERPETUAL, SLE


def build():
	d = Diagram(
		"P13",
		"Manufacturing Material Flow (Work Order to Finished Goods)",
		purpose="Plan production, reserve and transfer raw materials to work-in-progress, consume them, receive "
		"finished goods (and scrap / secondary items) at rolled-up cost, and close the Work Order.",
		trigger="Production demand: Sales Order, Material Request of type Manufacture, or a planning decision.",
		participants="Planning, Warehouse, Production, Quality Control, ERPNext.",
		completion="Work Order Completed (produced qty + process loss = qty) or Stopped / Closed; optionally finished "
		"goods disassembled.",
		scope="Inventory side of manufacturing: Production Plan, Work Order, Job Card and the Stock Entry purposes "
		"Material Transfer for Manufacture, Material Consumption for Manufacture, Manufacture and Disassemble. "
		"Capacity planning, routing design and BOM maintenance are out of scope. Subcontracted sub-assemblies "
		"are P14.",
		explain="The loop back to 'next batch' represents several partial Manufacture entries against one Work Order. "
		"Transfer to WIP and Job Cards are skipped when the Work Order uses 'Skip Material Transfer' or has no "
		"operations.",
		assumptions=[
			"Perpetual inventory is enabled.",
			"Work Orders made by Production Plan or Material Request are created as Draft and must be submitted.",
			"Master Production Schedule (v16) is not modelled: its MRP job references a function not found in "
			"the code base.",
		],
		config=[
			"Work Order > Skip Material Transfer to WIP, Reserve Stock, Transfer Material Against (Work Order / Job Card).",
			"Manufacturing Settings > Backflush Raw Materials Based On (BOM / Material Transferred for Manufacture); "
			"v16: BOM-level override.",
			"Manufacturing Settings > Allow Continuous Material Consumption, Overproduction Percentage for Work "
			"Order / Sales Order, Transfer Extra Materials Percentage, Add Corrective Operation Cost.",
			"BOM > Inspection Required, Process Loss %, Secondary Items (Scrap / Co-Product / By-Product).",
			"Company > Default WIP / Finished Goods Warehouse; Default Operating Cost Account.",
		],
		unverified=[
			"Target warehouse of non-scrap secondary items (Co-Product, By-Product) on the Manufacture entry.",
			"Production Plan status 'Not Started' is listed but no code sets it.",
		],
		sources=[
			ERP + "manufacturing/doctype/production_plan/production_plan.py:591-711, 777-1030",
			ERP + "manufacturing/doctype/work_order/work_order.py:572-720, 932-974, 1166-1301, 2675-2865",
			ERP + "manufacturing/doctype/job_card/job_card.py:778-871, 1859-1926",
			ERP + "stock/doctype/stock_entry/stock_entry.py:1005-1179, 1480-1499, 2285-2368, 2916-3214",
			ERP + "manufacturing/doctype/bom/bom.py:1607-1830 (additional / operating costs)",
		],
	)
	p = d.pool(
		"co",
		"Company (ERPNext)",
		[("plan", "Planning (Manufacturing Manager)"), L_WH, ("mfg", "Production (Manufacturing User)"), L_SYS],
	)
	p.start("S0", "Production demand", "plan", 0)
	p.gw("G_PP", "Plan with a Production Plan?", "plan", 1)
	p.task(
		"T_PP",
		"Create and submit Production Plan",
		"plan",
		2,
		row=1,
		doctype="Production Plan",
		action="Get items from Sales Orders / Material Requests, sub-assemblies, materials; Submit",
		status="Draft -> Submitted",
		sle="No SLE; Bin.reserved_qty_for_production_plan; optional Stock Reservation Entries",
		optional="Production Plan is optional",
	)
	p.task(
		"T_PPMR",
		"Make Material Requests for shortages (P01)",
		"plan",
		3,
		row=1,
		doctype="Material Request",
		action="Production Plan > Make Material Request",
		status="Production Plan -> Material Requested",
		optional="Only when materials are short",
	)
	p.task(
		"T_PPWO",
		"Make Work Orders (draft) and subcontract POs (P14)",
		"plan",
		4,
		row=1,
		doctype="Work Order, Purchase Order (Is Subcontracted)",
		action="Production Plan > Make Work Order / Subcontracting PO (inserted as Draft)",
	)
	p.task(
		"T_WO",
		"Create Work Order (from Sales Order, MR or blank)",
		"plan",
		3,
		doctype="Work Order",
		action="Create, Save",
		status="-> Draft",
		desc="Material Request type Manufacture > 'Work Order' raises draft Work Orders (raise_work_orders).",
	)
	p.gw("G_PM", "", "plan", 5)
	p.task(
		"T_WOSUB",
		"Review and submit Work Order (BOM, qty, warehouses)",
		"plan",
		6,
		doctype="Work Order",
		action="Submit",
		status="Draft -> Not Started (or Stock Reserved / Stock Partially Reserved)",
		config="WIP and FG warehouses default from Company; Reserve Stock",
	)
	p.task(
		"S_WO",
		"Update Bin planned / reserved qty; create Job Cards",
		"sys",
		7,
		type="service",
		doctype="Work Order, Job Card, Stock Reservation Entry",
		sle="No SLE; Bin.planned_qty (FG warehouse), Bin.reserved_qty_for_production (source warehouses)",
		desc="One Job Card per operation (split by batch size); Stock Reservation Entries if Reserve Stock.",
	)
	p.gw("G_LOOP", "", "wh", 8)
	p.gw("G_SKIP", "Transfer materials to WIP?", "wh", 9)
	p.task(
		"T_TRF",
		"Submit Stock Entry 'Material Transfer for Manufacture'",
		"wh",
		10,
		doctype="Stock Entry",
		action="Work Order > Start, or Pick List / Job Card > Material Transfer; Submit",
		desc="Material can be picked with a Pick List (purpose Material Transfer for Manufacture) first.",
	)
	p.task(
		"S_TRF",
		"Post SLE source -> WIP and GL; update transferred qty",
		"sys",
		11,
		type="service",
		doctype="Stock Entry",
		sle="Out of source warehouse, into WIP warehouse; Bin reserved for production reduced",
		gl="Dr WIP warehouse account, Cr source warehouse account",
		status="Work Order -> In Process",
		config=PERPETUAL + " (GL leg)",
	)
	p.gw("G_SKM", "", "wh", 12, row=1)
	p.gw("G_OPS", "Work Order has operations?", "mfg", 13)
	p.task(
		"T_JC",
		"Execute Job Cards: time logs, completed qty",
		"mfg",
		14,
		doctype="Job Card",
		action="Start / log time / complete",
		status="Open -> Work In Progress -> Completed",
		desc="Optional In Process Quality Inspection on the Job Card (BOM + operation flags).",
	)
	p.task(
		"T_JCSUB",
		"Submit Job Card",
		"mfg",
		15,
		doctype="Job Card",
		action="Submit",
		status="-> Completed (operation completed qty updated)",
		sle="None",
	)
	p.gw("G_OM", "", "mfg", 16, row=1)
	p.gw("G_CONS", "Consume continuously?", "mfg", 17, row=1)
	p.task(
		"T_CONS",
		"Submit 'Material Consumption for Manufacture'",
		"mfg",
		18,
		row=2,
		doctype="Stock Entry",
		action="Work Order > Consume Material, Submit",
		sle="Raw materials out of WIP",
		gl="Cr WIP account, Dr Difference account",
		optional="Only with Allow Continuous Material Consumption",
	)
	p.gw("G_CM", "", "mfg", 19, row=1)
	p.task(
		"T_MFG",
		"Create Manufacture entry (FG qty, backflushed materials)",
		"mfg",
		20,
		doctype="Stock Entry",
		action="Work Order > Finish, Save",
		desc="Raw-material rows per backflush rule; process loss from BOM or Job Card; scrap / secondary items "
		"added from BOM; additional costs from operating cost.",
	)
	p.gw("G_QI", "Inspection required (BOM)?", "mfg", 21)
	p.task(
		"CA_QI",
		"In Process Quality Inspection for finished goods",
		"mfg",
		22,
		row=1,
		type="call",
		calls="Process_P03_co",
		doctype="Quality Inspection (In Process)",
	)
	p.gw("G_QM", "", "mfg", 23)
	p.task("T_MSUB", "Submit Manufacture entry", "mfg", 24, doctype="Stock Entry", action="Submit")
	p.task(
		"S_VAL",
		"Validate qty vs operations, over-production, stock",
		"sys",
		25,
		type="rule",
		doctype="Stock Entry",
		desc="Qty may not exceed completed operation qty (Job Cards) or the over-production allowance; batch "
		"expiry; raw-material availability in WIP.",
	)
	p.boundary("B_VAL", "Validation error", "S_VAL", trigger="error", side="top", offset=0.85, exception=True)
	p.task("T_FIX", "Correct entry or complete operations", "mfg", 26, row=1, exception=True, action="Edit draft")
	p.task(
		"S_MFG",
		"Post SLE: materials out, FG and scrap in at rolled-up cost",
		"sys",
		26,
		type="service",
		doctype="Stock Entry",
		sle="Raw materials out of WIP (or source if transfer skipped); FG into FG warehouse; scrap into scrap warehouse",
		desc="FG rate = consumed material value + additional / operating costs, net of secondary item value.",
	)
	p.task(
		"S_GL",
		"Post GL: Cr WIP, Dr finished goods, Cr operating cost",
		"sys",
		27,
		type="service",
		doctype="GL Entry",
		gl="Cr WIP / source warehouse account, Dr FG warehouse account; additional costs Cr Default Operating Cost "
		"Account",
		config=PERPETUAL,
	)
	p.task(
		"S_WOST",
		"Update produced qty and Work Order status",
		"sys",
		28,
		type="service",
		doctype="Work Order",
		status="In Process -> Completed when produced + process loss >= qty",
		sle="Bin.planned_qty and reserved_qty_for_production released accordingly",
	)
	p.gw("G_DONE", "Work Order fully produced?", "plan", 29)
	p.task(
		"T_CLOSE",
		"Stop or close Work Order",
		"plan",
		30,
		row=1,
		doctype="Work Order",
		action="Stop / Close",
		status="-> Stopped / Closed",
		sle="Planned and reserved qty released; reservations cancelled",
	)
	p.end("E_DONE", "Work Order Completed", "plan", 31)
	p.end("E_CLOSED", "Work Order Stopped / Closed", "plan", 31, row=1)
	# disassembly
	p.start("S_DIS", "Finished goods must be dismantled", "wh", 32, trigger="conditional")
	p.task(
		"T_DIS",
		"Submit Stock Entry 'Disassemble'",
		"wh",
		33,
		doctype="Stock Entry",
		action="From Work Order, Manufacture entry or BOM; Submit",
		desc="Qty limited to produced qty not yet disassembled.",
	)
	p.task(
		"S_DIS2",
		"Post SLE: finished goods out, components back in",
		"sys",
		34,
		type="service",
		doctype="Stock Entry",
		sle="FG out of source; components into target warehouse",
		gl="Between warehouse accounts",
	)
	p.end("E_DIS", "Components back in stock", "sys", 35)

	p.chain("S0", "G_PP")
	p.seq("G_PP", "T_PP", "Yes")
	p.seq("G_PP", "T_WO", "No", default=True)
	p.chain("T_PP", "T_PPMR", "T_PPWO")
	p.seq("T_PPWO", "G_PM")
	p.seq("T_WO", "G_PM")
	p.chain("G_PM", "T_WOSUB", "S_WO", "G_LOOP", "G_SKIP")
	p.seq("G_SKIP", "T_TRF", "Yes", default=True)
	p.seq("G_SKIP", "G_SKM", "Skip Material Transfer")
	p.seq("T_TRF", "S_TRF")
	p.seq("S_TRF", "G_SKM")
	p.seq("G_SKM", "G_OPS")
	p.seq("G_OPS", "T_JC", "Yes", default=True)
	p.seq("G_OPS", "G_OM", "No")
	p.seq("T_JC", "T_JCSUB")
	p.seq("T_JCSUB", "G_OM")
	p.seq("G_OM", "G_CONS")
	p.seq("G_CONS", "T_CONS", "Yes")
	p.seq("G_CONS", "G_CM", "No", default=True)
	p.seq("T_CONS", "G_CM")
	p.seq("G_CM", "T_MFG")
	p.seq("T_MFG", "G_QI")
	p.seq("G_QI", "CA_QI", "Yes")
	p.seq("G_QI", "G_QM", "No", default=True)
	p.seq("CA_QI", "G_QM")
	p.chain("G_QM", "T_MSUB", "S_VAL", "S_MFG", "S_GL", "S_WOST", "G_DONE")
	p.seq("B_VAL", "T_FIX")
	p.seq("T_FIX", "G_QM", route="up")
	p.seq("G_DONE", "G_LOOP", "No, next batch", default=True)
	p.seq("G_DONE", "E_DONE", "Yes")
	p.seq("G_DONE", "T_CLOSE", "Stop / short-close")
	p.seq("T_CLOSE", "E_CLOSED")
	p.chain("S_DIS", "T_DIS", "S_DIS2", "E_DIS")

	p.store("DS_BIN", BIN, "sys", 7, 1.3)
	p.store("DS_SLE", SLE, "sys", 11, 1.3)
	p.store("DS_SLE2", SLE, "sys", 26, 1.4)
	p.store("DS_GL", GL, "sys", 27.3, 1.4)
	p.writes("S_WO", "DS_BIN")
	p.writes("S_TRF", "DS_SLE")
	p.writes("S_MFG", "DS_SLE2")
	p.writes("S_GL", "DS_GL")
	p.doc("D_WO", "Work Order [Not Started -> Completed]", "plan", 6, 1)
	p.writes("T_WOSUB", "D_WO")
	p.note(
		"N_BF",
		"Materials consumed by the Manufacture entry follow the backflush rule: BOM qty or 'Material Transferred "
		"for Manufacture' (Manufacturing Settings, overridable per BOM in v16).",
		"plan",
		20,
		0.3,
		attach="T_MFG",
		width=270,
	)
	p.note(
		"N_WIP",
		"No separate WIP GL account: WIP is the inventory account of the WIP warehouse. Job Cards post no GL.",
		"plan",
		26,
		0.3,
		attach="S_GL",
		width=240,
	)
	return d
