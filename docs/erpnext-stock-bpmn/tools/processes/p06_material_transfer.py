from bpmn_dsl import Diagram

from ._common import BIN, ERP, GL, L_SYS, L_WH, PERPETUAL, SLE


def build():
	d = Diagram(
		"P06",
		"Internal Material Transfer between Warehouses",
		purpose="Move stock from one warehouse of the same company to another, either directly or through a Transit "
		"warehouse (goods in transit), optionally driven by a Material Request and picked with a Pick List.",
		trigger="A warehouse or department needs stock that is held in another warehouse of the same company.",
		participants="Requesting department, source warehouse, destination warehouse, ERPNext.",
		completion="Stock Ledger shows the quantity in the target warehouse; the Material Request (if any) is "
		"Transferred and its transfer status is Completed.",
		scope="Same-company transfers by Stock Entry (purpose Material Transfer). Transfers to an internal customer "
		"through Delivery Note / Purchase Receipt are modelled in P16; transfers to WIP for a Work Order in P13; "
		"transfers to a subcontractor in P14.",
		explain="The upper path is the optional request and picking. Both direct and in-transit transfers share the "
		"same Stock Entry task; the gateway after posting splits off the 'End Transit' receipt loop, which can be "
		"repeated for partial arrivals.",
		assumptions=[
			"Perpetual inventory is enabled (otherwise the GL step is skipped).",
			"The transit warehouse has Warehouse Type = Transit; the form filters on it but the server does not "
			"enforce it (not verified on the server side).",
		],
		config=[
			"Stock Entry Type > Add to Transit (only for purpose Material Transfer).",
			"Company / Warehouse > Default In-Transit Warehouse.",
			"Stock Settings > Material Request qty allowance (mr_qty_allowance), Allow Negative Stock, "
			"Validate Material Transfer Warehouses.",
			"Stock Entry > Inspection Required (outgoing rows need a Quality Inspection, see P03).",
			"Stock Entry > Apply Putaway Rule (Material Transfer and Material Receipt only).",
		],
		unverified=[
			"Whether the server refuses a non-Transit target warehouse when Add to Transit is ticked.",
			"Stock Entry has no status field; 'In Transit' is a list-view indicator (per_transferred < 100).",
		],
		sources=[
			ERP + "stock/doctype/stock_entry/stock_entry.py (validate_warehouse, make_stock_in_entry, update_transferred_qty)",
			ERP + "stock/doctype/material_request/material_request.py (make_stock_entry, make_in_transit_stock_entry, create_pick_list)",
			ERP + "stock/doctype/pick_list/pick_list.py (create_stock_entry)",
			ERP + "controllers/stock_controller.py (get_gl_entries)",
		],
	)
	p = d.pool(
		"co",
		"Company (single ERPNext company)",
		[
			("req", "Requesting department (Stock User / Purchase User)"),
			("wh", "Source warehouse (Stock User)"),
			("whd", "Destination warehouse (Stock User)"),
			L_SYS,
		],
	)
	p.start("S0", "Stock needed in another warehouse", "req", 0)
	p.gw("G1", "Formal request needed?", "req", 1)
	p.task(
		"T_MR",
		"Create and submit Material Request (type Material Transfer)",
		"req",
		2,
		doctype="Material Request",
		action="Create, Save, Submit",
		status="Draft -> Pending",
		sle="No SLE; Bin.indented_qty increases at the target warehouse",
		gl="None",
		optional="A transfer can be made without a Material Request",
		source=ERP + "stock/doctype/material_request/material_request.py:281-287, stock/stock_balance.py:153-183",
	)
	p.doc("D_MR", "Material Request [Pending -> Transferred]", "req", 2, 1)
	p.writes("T_MR", "D_MR")
	p.gw("G2", "", "wh", 3)
	p.gw("G3", "Pick with a Pick List?", "wh", 4)
	p.task(
		"T_PL",
		"Create and submit Pick List (purpose Material Transfer)",
		"wh",
		5,
		row=1,
		doctype="Pick List",
		action="Create from Material Request (or blank), Save, Submit",
		status="Draft -> Open -> Partially Transferred / Completed",
		sle="None (Pick List posts no Stock Ledger Entry and reserves nothing by itself)",
		gl="None",
		optional="Pick List is optional; locations are suggested from bins, batches (FIFO/LIFO/Expiry) and serials",
		source=ERP + "stock/doctype/pick_list/pick_list.py:279-286, 1583-1612",
	)
	p.doc("D_PL", "Pick List [Open]", "wh", 5, 2)
	p.writes("T_PL", "D_PL")
	p.gw("G4", "", "wh", 6)
	p.task(
		"T_PICK",
		"Pick goods from storage locations and stage for dispatch",
		"wh",
		7,
		type="manual",
		desc="Physical activity, no system effect.",
	)
	p.task(
		"T_SE",
		"Create and submit Stock Entry (Material Transfer)",
		"wh",
		9,
		doctype="Stock Entry",
		action="Create (from Material Request, Pick List or blank), Save, Submit",
		status="docstatus 0 -> 1 (Stock Entry has no status field)",
		sle="Through the system posting step",
		gl="Through the system posting step",
		config="Stock Entry Type (purpose Material Transfer); Add to Transit; Apply Putaway Rule; Inspection Required",
		source=ERP + "stock/doctype/stock_entry/stock_entry.py:925-1003",
	)
	p.doc("D_SE", "Stock Entry [Submitted]", "wh", 9, 2)
	p.writes("T_SE", "D_SE")
	p.task(
		"S_POST",
		"Validate and post SLE: out of source, into target / transit",
		"sys",
		10,
		type="service",
		doctype="Stock Entry",
		action="on_submit (automatic)",
		sle="2 SLE per row (outward source, inward target); Bin.actual_qty updated; valuation carried at the outgoing rate",
		gl="-",
		desc="Also updates the Material Request ordered qty / status and the Pick List transferred qty.",
		source=ERP + "stock/doctype/stock_entry/stock_entry.py:2140-2283; stock/doctype/material_request/material_request.py:345-448",
	)
	p.boundary("B_ERR", "Validation fails", "S_POST", trigger="error", side="top", offset=0.85, exception=True)
	p.task(
		"T_FIX",
		"Correct the Stock Entry (qty, batch / serial, warehouse, date)",
		"wh",
		11,
		row=1,
		exception=True,
		doctype="Stock Entry",
		action="Edit draft",
		desc="Typical errors: insufficient stock (negative stock not allowed), reserved stock, stock frozen up to a date, "
		"MR qty allowance exceeded, missing Quality Inspection.",
	)
	p.task(
		"S_GL",
		"Post GL: Dr target warehouse, Cr source warehouse account",
		"sys",
		11,
		type="service",
		doctype="GL Entry",
		action="make_gl_entries (automatic)",
		gl="Dr inventory account of target (or transit) warehouse, Cr inventory account of source warehouse",
		config=PERPETUAL,
		optional="Skipped without perpetual inventory; nets to zero when both warehouses use the same account",
		source=ERP + "controllers/stock_controller.py:754-824",
	)
	p.gw("G5", "Sent to a transit warehouse?", "sys", 12)
	p.gw("GM2", "", "whd", 13)
	p.catch("C_ARR", "Goods physically arrive", "whd", 14, trigger="conditional")
	p.task(
		"T_END",
		"End Transit: submit Stock Entry from transit to target",
		"whd",
		15,
		doctype="Stock Entry",
		action="'End Transit' button (make_stock_in_entry), Save, Submit",
		status="Original entry per_transferred increases; MR transfer_status In Transit -> Completed",
		sle="Through the system posting step",
		source=ERP + "stock/doctype/stock_entry/stock_entry.py:4273-4321, 4008-4116",
	)
	p.task(
		"S_POST2",
		"Post SLE and GL (transit to target); update transferred qty",
		"sys",
		16,
		type="service",
		doctype="Stock Entry",
		action="on_submit (automatic)",
		sle="Outward transit, inward target; Bin.actual_qty updated",
		gl="Dr target warehouse account, Cr transit warehouse account (perpetual inventory)",
		desc="Receiving more than was sent is blocked.",
	)
	p.gw("G6", "Everything received?", "sys", 17)
	p.gw("G7", "", "sys", 18, row=1)
	p.end("E_DONE", "Stock available in target warehouse", "sys", 19, row=1)

	p.chain("S0", "G1")
	p.seq("G1", "T_MR", "Yes")
	p.seq("G1", "G2", "No", default=True)
	p.seq("T_MR", "G2")
	p.seq("G2", "G3")
	p.seq("G3", "T_PL", "Yes")
	p.seq("G3", "G4", "No", default=True)
	p.seq("T_PL", "G4")
	p.gw("GM1", "", "wh", 8)
	p.chain("G4", "T_PICK", "GM1", "T_SE", "S_POST", "S_GL", "G5")
	p.seq("B_ERR", "T_FIX")
	p.seq("T_FIX", "GM1")
	p.seq("G5", "GM2", "Yes (Add to Transit)")
	p.seq("GM2", "C_ARR")
	p.seq("G5", "G7", "No (direct)", default=True)
	p.chain("C_ARR", "T_END", "S_POST2", "G6")
	p.seq("G6", "G7", "Yes")
	p.seq("G6", "GM2", "No (partial)", default=True, route="up")
	p.seq("G7", "E_DONE")

	p.store("DS_SLE", SLE, "sys", 10, 2)
	p.store("DS_BIN", BIN, "sys", 12, 2)
	p.store("DS_GL", GL, "sys", 14, 2)
	p.writes("S_POST", "DS_SLE")
	p.writes("S_POST", "DS_BIN")
	p.writes("S_GL", "DS_GL")
	p.writes("S_POST2", "DS_SLE")
	p.writes("S_POST2", "DS_GL")

	p.note(
		"N_TYPE",
		"Stock Entry Type sets the purpose. 'Add to Transit' sends goods to a Transit warehouse; the list shows "
		"the entry 'In Transit' until it is fully received.",
		"req",
		9,
		0.2,
		attach="T_SE",
		width=230,
	)
	p.note(
		"N_END",
		"End Transit can be repeated for partial arrivals; over-receipt is blocked.",
		"req",
		15,
		0.2,
		attach="T_END",
		width=200,
	)
	return d
