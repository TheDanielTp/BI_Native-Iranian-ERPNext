from bpmn_dsl import Diagram

from ._common import ERP, L_SYS, L_WH


def build():
	d = Diagram(
		"P03",
		"Incoming Quality Inspection and Rejected Materials",
		purpose="Inspect received goods for items flagged 'Inspection Required before Purchase', record the result in "
		"a Quality Inspection and decide how accepted and rejected quantities are booked before the receipt is "
		"submitted.",
		trigger="A draft Purchase Receipt (or Purchase Invoice with Update Stock, or Subcontracting Receipt) contains "
		"an item that requires inspection before purchase.",
		participants="Warehouse (receiving), Quality Control, Purchasing, Supplier (external), ERPNext.",
		completion="Receipt rows carry a submitted Quality Inspection and correct accepted / rejected quantities, so "
		"the receipt can be submitted (back in P02 / P14); or the rejected goods are refused and not received.",
		scope="Incoming inspection only. The same Quality Inspection mechanism is used for Outgoing inspection "
		"(Delivery Note, Sales Invoice with Update Stock; P08) and In Process inspection (Stock Entry with "
		"'Inspection Required', Job Card; P13). Returning rejected stock to the supplier is P04.",
		explain="A rejected Quality Inspection never moves stock by itself. What happens depends on the Stock "
		"Settings action: with 'Stop' (default) a row linked to a rejected inspection cannot be submitted, so the "
		"goods are not received; with 'Warn' the receipt can be submitted and the rejected part is booked into "
		"the Rejected Warehouse.",
		assumptions=[
			"Partial rejection can be recorded on an accepted inspection simply by entering Rejected Qty and a "
			"Rejected Warehouse on the receipt row; the inspection status itself is per inspection, not per unit.",
		],
		config=[
			"Item > Inspection Required before Purchase; Item > Quality Inspection Template.",
			"Stock Settings > Action if Quality Inspection Is Not Submitted (Stop / Warn, default Stop).",
			"Stock Settings > Action if Quality Inspection Is Rejected (Stop / Warn, default Stop).",
			"Stock Settings > Allow to Make Quality Inspection after Purchase / Delivery (skips the check entirely).",
			"Buying Settings > Set Valuation Rate for Rejected Materials / Bill for Rejected Quantity.",
		],
		unverified=[
			"Returns (is_return) skip inspection validation; inspection of customer returns is therefore manual.",
		],
		sources=[
			ERP + "controllers/stock_controller.py:1602-1688 (validate_inspection, Stop/Warn)",
			ERP + "stock/doctype/quality_inspection/quality_inspection.py:160-370 (readings, status, linking)",
			ERP + "public/js/controllers/transaction.js:420-439 (create inspections from a transaction)",
			ERP + "controllers/buying_controller.py:929-947 (rejected warehouse SLE)",
		],
	)
	d.blackbox("sup", "Supplier")
	p = d.pool(
		"co",
		"Company (ERPNext)",
		[L_WH, ("qc", "Quality Control (Quality Manager)"), ("pur", "Purchasing (Purchase User)"), L_SYS],
	)
	p.start("S0", "Draft receipt contains item requiring inspection", "wh", 0)
	p.task(
		"T_CREATE",
		"Create Quality Inspection(s) from the draft receipt",
		"wh",
		1,
		doctype="Quality Inspection",
		action="'Quality Inspection(s)' button on the draft receipt",
		status="-> Draft (inspection type Incoming, reference = receipt row)",
		desc="Can also be created from the Quality Inspection list; allowed after submission only if the 'after "
		"purchase' setting is on.",
	)
	p.task("T_SAMPLE", "Take sample and inspect goods", "qc", 2, type="manual")
	p.task(
		"T_READ",
		"Record readings against template parameters",
		"qc",
		3,
		doctype="Quality Inspection",
		action="Edit readings",
		desc="Template from Item (or BOM); numeric min/max, value or formula acceptance criteria.",
	)
	p.task(
		"S_EVAL",
		"Evaluate each reading and set inspection status",
		"sys",
		4,
		type="rule",
		doctype="Quality Inspection",
		action="validate (automatic unless Manual Inspection is ticked)",
		status="Status Accepted / Rejected (any rejected reading rejects the inspection)",
		source=ERP + "stock/doctype/quality_inspection/quality_inspection.py:271-370",
	)
	p.task(
		"T_SUBQI",
		"Submit Quality Inspection",
		"qc",
		5,
		doctype="Quality Inspection",
		action="Submit",
		status="Draft -> Submitted (Accepted or Rejected)",
		sle="None",
		gl="None",
	)
	p.task(
		"S_LINK",
		"Link inspection to the receipt row",
		"sys",
		6,
		type="service",
		doctype="Quality Inspection",
		action="update_qc_reference",
		desc="Writes quality_inspection on the receipt row (on save when the action is Warn, on submit when Stop).",
		source=ERP + "stock/doctype/quality_inspection/quality_inspection.py:191-269",
	)
	p.gw("G_RES", "Inspection status?", "sys", 7)
	p.gw("G_ACT", "Action if inspection rejected (Stock Settings)?", "pur", 8, row=1)
	p.task(
		"T_DISPO",
		"Decide disposition: refuse delivery or relax setting",
		"pur",
		9,
		row=1,
		doctype="-",
		action="Business decision",
		desc="With 'Stop', ERPNext will not submit a row linked to a rejected inspection.",
	)
	p.task(
		"T_REMOVE",
		"Remove or reduce the rejected row on the draft receipt",
		"wh",
		10,
		row=1,
		doctype="Purchase Receipt",
		action="Edit draft",
		desc="Goods that are not received create no stock ledger entries.",
		exception=True,
	)
	p.task("T_REFUSE", "Hand rejected goods back to the carrier / supplier", "wh", 11, row=1, type="manual", exception=True)
	p.gw("G_PART", "", "wh", 12)
	p.gw("G_M", "", "wh", 9)
	p.task(
		"T_QTY",
		"Enter accepted qty, rejected qty and Rejected Warehouse",
		"wh",
		10,
		doctype="Purchase Receipt",
		action="Edit draft (received qty = accepted + rejected)",
		desc="Rejected Warehouse must differ from the accepted warehouse.",
		source=ERP + "controllers/subcontracting_controller.py:112-127; controllers/buying_controller.py:784-797",
	)
	p.gw("G_ANY", "Anything left to receive?", "wh", 13)
	p.end("E_READY", "Receipt ready to submit (continue in P02)", "wh", 14)
	p.end("E_NONE", "Nothing received", "wh", 14, row=1, exception=True)
	p.task(
		"S_AFTER",
		"On submit: rejected qty posted to Rejected Warehouse",
		"sys",
		14,
		type="service",
		doctype="Purchase Receipt",
		action="on_submit (performed in P02)",
		sle="Separate inward SLE into the Rejected Warehouse; rate 0 unless 'Set Valuation Rate for Rejected "
		"Materials' (then GL is posted for it too)",
		desc="Shown for reference only; rejected stock is later returned with P04 ('Return Qty from Rejected "
		"Warehouse').",
		optional="Reference step",
	)
	p.end("E_REF", "Rejected stock awaits return (P04)", "sys", 15)

	p.chain("S0", "T_CREATE", "T_SAMPLE", "T_READ", "S_EVAL", "T_SUBQI", "S_LINK", "G_RES")
	p.seq("G_RES", "G_M", "Accepted", default=True)
	p.seq("G_RES", "G_ACT", "Rejected")
	p.seq("G_ACT", "T_DISPO", "Stop (default)", default=True)
	p.seq("G_ACT", "G_M", "Warn", route="hfirst")
	p.seq("T_DISPO", "T_REMOVE")
	p.seq("T_REMOVE", "T_REFUSE")
	p.seq("T_REFUSE", "G_PART")
	p.seq("G_M", "T_QTY")
	p.seq("T_QTY", "G_PART")
	p.seq("G_PART", "G_ANY")
	p.seq("G_ANY", "E_READY", "Yes", default=True)
	p.seq("G_ANY", "E_NONE", "No")
	p.start("S_REF", "Receipt with rejected qty submitted", "sys", 13, trigger="conditional")
	p.seq("S_REF", "S_AFTER")
	p.seq("S_AFTER", "E_REF")

	d.msg("T_REFUSE", "sup", "Rejected goods")

	p.doc("D_QI", "Quality Inspection [Accepted / Rejected]", "qc", 5, 1)
	p.writes("T_SUBQI", "D_QI")
	p.note(
		"N_STOP",
		"A rejected inspection never moves stock. 'Stop' blocks submission of the linked row; 'Warn' allows it.",
		"qc",
		8.6,
		0.3,
		attach="G_ACT",
		width=240,
	)
	return d
