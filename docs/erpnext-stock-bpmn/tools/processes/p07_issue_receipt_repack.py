from bpmn_dsl import Diagram

from ._common import BIN, ERP, GL, L_SYS, L_WH, PERPETUAL, SLE


def build():
	d = Diagram(
		"P07",
		"Material Issue, Material Receipt and Repack",
		purpose="Record stock movements that are not tied to a supplier, customer or work order: consumption or "
		"write-off (Material Issue), stock found or received without a purchase (Material Receipt, including "
		"customer-provided material), and conversion of items into other items (Repack).",
		trigger="A department consumes material, stock must be written off (damage, expiry), unrecorded stock is "
		"found, customer-provided material arrives, or goods are repacked.",
		participants="Requesting department, Warehouse, ERPNext.",
		completion="Stock Entry submitted, Stock Ledger and GL updated, linked Material Request Issued / Received.",
		scope="Stock Entry purposes Material Issue, Material Receipt and Repack. Transfers are P06, production "
		"purposes P13, subcontracting purposes P14 / P15, sample retention P11.",
		explain="One Stock Entry task covers the three purposes; the purpose decides which warehouse is mandatory "
		"and which side of the GL the Difference Account takes.",
		assumptions=["Perpetual inventory is enabled."],
		config=[
			"Stock Entry Type (custom types such as 'Scrap Issue' can map to any purpose).",
			"Difference Account defaults: Item Default expense account > Item Group > Company Stock Adjustment Account.",
			"Stock Entry > Inspection Required (incoming rows for Receipt/Repack, outgoing rows for Issue).",
			"Item > Is Customer Provided Item (forces zero valuation).",
		],
		unverified=[],
		sources=[
			ERP + "stock/doctype/stock_entry/stock_entry.py:877-1003 (warehouses, difference account), 1480-1598 (repack rates)",
			ERP + "stock/doctype/material_request/material_request.py:903-943 (Customer Provided -> Material Receipt)",
			ERP + "controllers/stock_controller.py:352-384 (expired batch check skipped for Issue/Transfer)",
		],
	)
	p = d.pool(
		"co",
		"Company (ERPNext)",
		[("req", "Requesting department (any Material Request user)"), L_WH, L_SYS],
	)
	p.start("S0", "Stock must be issued, received or repacked", "req", 0)
	p.gw("G_MR", "Material Request used?", "req", 1)
	p.task(
		"T_MR",
		"Submit Material Request (Material Issue or Customer Provided)",
		"req",
		2,
		row=1,
		doctype="Material Request",
		action="Create, Submit",
		status="-> Pending",
		optional="Requests are optional for these purposes",
		sle="Bin.indented_qty (Issue: decreases; Customer Provided: increases)",
	)
	p.gw("G_MRM", "", "req", 3)
	p.gw("G_PURP", "Stock Entry purpose?", "wh", 4)
	p.task(
		"T_ISS",
		"Material Issue: source warehouse, Difference (expense) account",
		"wh",
		5,
		doctype="Stock Entry",
		action="Create (from MR or blank), Save",
		desc="'Expired Batches' helper lists expired batches for write-off.",
	)
	p.task(
		"T_REC",
		"Material Receipt: target warehouse, rate, Difference account",
		"wh",
		5,
		row=1,
		doctype="Stock Entry",
		action="Create, Save",
		desc="Customer-provided items: valuation forced to 0 (Allow Zero Valuation Rate). Opening balances use "
		"Stock Reconciliation (P10) or 'Is Opening' with a Temporary Opening account.",
	)
	p.task(
		"T_REP",
		"Repack: consumed rows from source, produced rows to target",
		"wh",
		5,
		row=2,
		doctype="Stock Entry",
		action="Create, Save",
		desc="Produced rows get the rolled-up cost of consumed rows; several finished items need 'Set Basic Rate "
		"Manually'.",
	)
	p.gw("G_PM", "", "wh", 6)
	p.task("T_SUB", "Submit Stock Entry", "wh", 7, doctype="Stock Entry", action="Submit", status="docstatus 0 -> 1")
	p.task(
		"S_VAL",
		"Validate warehouses, account, batch expiry, inspection, stock",
		"sys",
		8,
		type="rule",
		doctype="Stock Entry",
		action="validate / on_submit",
		desc="Difference account may not be a stock account; expired batches are allowed for Material Issue; "
		"negative stock blocked unless allowed.",
	)
	p.boundary("B_VAL", "Validation error", "S_VAL", trigger="error", side="top", offset=0.85, exception=True)
	p.task("T_FIX", "Correct the draft entry", "wh", 9, row=1, exception=True, doctype="Stock Entry", action="Edit draft")
	p.task(
		"S_SLE",
		"Post SLE (Issue out, Receipt in, Repack out and in)",
		"sys",
		9,
		type="service",
		doctype="Stock Entry",
		sle="Bin.actual_qty and stock value updated per warehouse",
	)
	p.task(
		"S_GL",
		"Post GL against the Difference account",
		"sys",
		10,
		type="service",
		doctype="GL Entry",
		gl="Issue: Dr Difference (expense) account, Cr Stock. Receipt: Dr Stock, Cr Difference account. Repack: "
		"stock to stock; additional costs Cr their accounts.",
		config=PERPETUAL,
		source=ERP + "controllers/stock_controller.py:754-824",
	)
	p.task(
		"S_MR",
		"Update Material Request issued / received qty and status",
		"sys",
		11,
		type="service",
		doctype="Material Request",
		status="-> Issued (Material Issue) / Received (Customer Provided) when 100%",
		optional="Only when the entry is linked to a Material Request",
	)
	p.end("E_DONE", "Movement recorded in stock and accounts", "sys", 12)

	p.chain("S0", "G_MR")
	p.seq("G_MR", "T_MR", "Yes")
	p.seq("G_MR", "G_MRM", "No", default=True)
	p.seq("T_MR", "G_MRM")
	p.seq("G_MRM", "G_PURP")
	p.seq("G_PURP", "T_ISS", "Material Issue", default=True)
	p.seq("G_PURP", "T_REC", "Material Receipt")
	p.seq("G_PURP", "T_REP", "Repack")
	for t in ("T_ISS", "T_REC", "T_REP"):
		p.seq(t, "G_PM")
	p.chain("G_PM", "T_SUB", "S_VAL", "S_SLE", "S_GL", "S_MR", "E_DONE")
	p.seq("B_VAL", "T_FIX")
	p.seq("T_FIX", "G_PM", route="up")

	p.store("DS_SLE", SLE, "sys", 9, 1.2)
	p.store("DS_BIN", BIN, "sys", 8, 1.2)
	p.store("DS_GL", GL, "sys", 10.3, 1.2)
	p.writes("S_SLE", "DS_SLE")
	p.writes("S_SLE", "DS_BIN")
	p.writes("S_GL", "DS_GL")
	p.doc("D_SE", "Stock Entry [Submitted]", "wh", 7, 1)
	p.writes("T_SUB", "D_SE")
	return d
