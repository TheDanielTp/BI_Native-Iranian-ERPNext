from bpmn_dsl import Diagram

from ._common import ERP, L_SYS, L_WH, SBB, SLE


def build():
	d = Diagram(
		"P11",
		"Batch, Serial Number and Expiry Management",
		purpose="Track batch- and serial-controlled items from receipt to consumption: capture numbers, create Batch "
		"and Serial No records with expiry, keep retention samples, select and validate batches / serials on "
		"outward movements, and handle expired stock.",
		trigger="Any inward or outward stock transaction for an item with Has Batch No or Has Serial No; periodic "
		"expiry review.",
		participants="Warehouse, Inventory control, ERPNext.",
		completion="Inward: bundle submitted and batches / serials active in stock. Outward: bundle submitted, serials "
		"Delivered / Consumed. Expiry: expired stock written off or quarantined.",
		scope="Cross-cutting lifecycle that runs inside P02, P06-P10, P13-P15. Shown once here instead of in every "
		"diagram. Warranty / maintenance status of serial numbers is out of scope.",
		explain="Three independent sub-flows share one pool: inward capture (left), outward selection and validation "
		"(middle) and periodic expiry review (right). Expiry is only enforced at transaction time; nothing expires "
		"automatically in the background.",
		assumptions=["Stock Settings > Enable Serial and Batch No for Item is on (required for bundles)."],
		config=[
			"Item > Has Batch No, Create New Batch, Batch Number Series, Has Expiry Date, Shelf Life in Days, "
			"Retain Sample / Max Sample Quantity, Has Serial No, Serial Number Series.",
			"Stock Settings > Use Serial / Batch Fields (default on), Auto Create Serial and Batch Bundle for Outward, "
			"Pick Serial / Batch Based On (FIFO / LIFO / Expiry), Sample Retention Warehouse, Do Not Use Batch-wise "
			"Valuation, Allow Negative Stock for Batch.",
		],
		unverified=[
			"Expiry is validated on the legacy batch_no field; whether a batch chosen only inside a bundle is "
			"expiry-checked was not confirmed.",
			"Serial No status 'Expired' exists but is never set by v16 code.",
		],
		sources=[
			ERP + "stock/serial_batch_bundle.py:18-209, 304-513",
			ERP + "stock/doctype/serial_and_batch_bundle/serial_and_batch_bundle.py:147-173, 1012-1102, 3051-3244",
			ERP + "stock/doctype/batch/batch.py:116-215",
			ERP + "stock/doctype/stock_entry/stock_entry.py:3944-3966, 4192-4270, 4468-4507",
			ERP + "controllers/stock_controller.py:352-467",
		],
	)
	p = d.pool("co", "Company (ERPNext)", [L_WH, ("whm", "Inventory control (Stock Manager)"), L_SYS])
	# ---- inward
	p.start("S_IN", "Inward transaction for batch / serial item", "wh", 0)
	p.gw("G_CAP", "How are numbers captured?", "wh", 1)
	p.task(
		"T_SBB",
		"Enter or scan batches / serials in the bundle selector",
		"wh",
		2,
		doctype="Serial and Batch Bundle",
		action="Create from the row (type Inward), Save",
		status="-> Draft, linked to the voucher row",
	)
	p.task(
		"T_LEG",
		"Enter Serial No / Batch No fields on the row",
		"wh",
		2,
		row=1,
		doctype="(transaction row)",
		action="Legacy fields; bundle is created on submit",
		config="Stock Settings > Use Serial / Batch Fields",
	)
	p.task(
		"S_AUTONUM",
		"Generate batch / serial numbers from Item naming series",
		"sys",
		2,
		type="service",
		doctype="Batch, Serial No",
		action="On submit when no numbers were entered",
		config="Item > Create New Batch + Batch Number Series; Item > Serial Number Series",
	)
	p.gw("G_CM", "", "wh", 3)
	p.task("T_SUBMIT", "Submit the inward document", "wh", 4, doctype="Purchase Receipt / Stock Entry / Stock Reconciliation / ...", action="Submit")
	p.task(
		"S_BUNDLE",
		"Submit Serial and Batch Bundle (Inward) for the row",
		"sys",
		5,
		type="service",
		doctype="Serial and Batch Bundle",
		status="Draft -> Submitted",
		sle="SLE row references the bundle; transfers clone the outward bundle into an inward one",
	)
	p.task(
		"S_BATCH",
		"Create Batch: expiry = manufacturing date + shelf life",
		"sys",
		6,
		type="service",
		doctype="Batch",
		desc="Expiry date mandatory when Has Expiry Date; batch-wise valuation set at creation (not for Moving "
		"Average with 'Do Not Use Batch-wise Valuation').",
	)
	p.task(
		"S_SER",
		"Set Serial No status Active in the receiving warehouse",
		"sys",
		7,
		type="service",
		doctype="Serial No",
		status="-> Active",
	)
	p.gw("G_RET", "Retain sample? (Item > Retain Sample)", "whm", 8)
	p.task(
		"T_SAMPLE",
		"Submit Sample Retention Stock Entry",
		"wh",
		9,
		doctype="Stock Entry (Material Transfer)",
		action="'Sample Retention Stock Entry' button (after Material Receipt / Manufacture)",
		sle="Transfer of sample qty to the Sample Retention Warehouse",
		optional="Only for items with Retain Sample",
	)
	p.gw("G_RM", "", "whm", 10)
	p.end("E_IN", "Batches / serials in stock", "whm", 11)
	# ---- outward
	p.start("S_OUT", "Outward demand for batch / serial item", "wh", 12, trigger="conditional")
	p.gw("G_SEL", "Selection?", "wh", 13)
	p.task(
		"S_PICK",
		"Auto-select batches / serials (FIFO / LIFO / Expiry)",
		"sys",
		14,
		type="service",
		doctype="Serial and Batch Bundle (Outward)",
		config="Stock Settings > Auto Create Serial and Batch Bundle for Outward; Pick Serial / Batch Based On",
		desc="Batches with an expiry date before today are excluded.",
	)
	p.task(
		"T_SEL",
		"Select batches / serials manually in the bundle",
		"wh",
		14,
		row=1,
		doctype="Serial and Batch Bundle (Outward)",
		action="Create from the row, Save",
	)
	p.gw("G_SM", "", "wh", 15)
	p.task("T_OSUB", "Submit the outward document", "wh", 16, doctype="Delivery Note / Stock Entry / ...", action="Submit")
	p.task(
		"S_OVAL",
		"Validate expiry, serial status and warehouse, reservations",
		"sys",
		17,
		type="rule",
		desc="Expired batch rejected except for Material Issue / Material Transfer; serial must be Active and in "
		"the source warehouse; reserved serials blocked.",
	)
	p.boundary("B_OVAL", "Validation error", "S_OVAL", trigger="error", side="top", offset=0.85, exception=True)
	p.task("T_OFIX", "Choose other batch / serial", "wh", 18, row=1, exception=True, action="Edit draft bundle")
	p.task(
		"S_OUTB",
		"Post outward bundle; update serial status",
		"sys",
		18,
		type="service",
		doctype="Serial and Batch Bundle, Serial No",
		status="Serial No -> Delivered (sales) / Consumed (issue, manufacture, repack) / Inactive",
		sle="Outward SLE with bundle reference",
	)
	p.end("E_OUT", "Batches / serials issued", "sys", 19)
	# ---- expiry review
	p.start("S_REV", "Periodic expiry review", "whm", 20, trigger="timer")
	p.task(
		"T_RPT",
		"Review batch expiry and batch-wise balances",
		"whm",
		21,
		doctype="Reports: Batch-Wise Balance History, Batch Item Expiry Status",
		action="Run reports",
	)
	p.gw("G_EXP", "Expired or near-expiry stock?", "whm", 22)
	p.end("E_OK", "No action", "whm", 23, row=1)
	p.task(
		"CA_DISP",
		"Write off (Material Issue) or quarantine (transfer)",
		"wh",
		23,
		type="call",
		calls="Process_P07_co",
		doctype="Stock Entry (Material Issue with 'Expired Batches' / Material Transfer)",
	)
	p.end("E_DISP", "Expired stock removed from available stock", "wh", 24)

	p.chain("S_IN", "G_CAP")
	p.seq("G_CAP", "T_SBB", "Bundle selector", default=True)
	p.seq("G_CAP", "T_LEG", "Legacy fields")
	p.seq("G_CAP", "S_AUTONUM", "Automatic numbering")
	p.seq("T_SBB", "G_CM")
	p.seq("T_LEG", "G_CM")
	p.seq("S_AUTONUM", "G_CM")
	p.chain("G_CM", "T_SUBMIT", "S_BUNDLE", "S_BATCH", "S_SER", "G_RET")
	p.seq("G_RET", "T_SAMPLE", "Yes")
	p.seq("G_RET", "G_RM", "No", default=True)
	p.seq("T_SAMPLE", "G_RM")
	p.seq("G_RM", "E_IN")
	p.chain("S_OUT", "G_SEL")
	p.seq("G_SEL", "S_PICK", "Automatic", default=True)
	p.seq("G_SEL", "T_SEL", "Manual")
	p.seq("S_PICK", "G_SM")
	p.seq("T_SEL", "G_SM")
	p.chain("G_SM", "T_OSUB", "S_OVAL", "S_OUTB", "E_OUT")
	p.seq("B_OVAL", "T_OFIX")
	p.seq("T_OFIX", "G_SM", route="up")
	p.chain("S_REV", "T_RPT", "G_EXP")
	p.seq("G_EXP", "CA_DISP", "Yes")
	p.seq("G_EXP", "E_OK", "No", default=True)
	p.seq("CA_DISP", "E_DISP")

	p.store("DS_SBB", SBB, "sys", 5, 1.3)
	p.store("DS_SBB2", SBB, "sys", 18, 1.3)
	p.store("DS_SLE", SLE, "sys", 19, 1.3)
	p.writes("S_BUNDLE", "DS_SBB")
	p.writes("S_OUTB", "DS_SBB2")
	p.writes("S_OUTB", "DS_SLE")
	p.doc("D_BATCH", "Batch / Serial No [Active]", "sys", 6.5, 1.3)
	p.writes("S_BATCH", "D_BATCH")
	p.writes("S_SER", "D_BATCH")
	p.note(
		"N_EXP",
		"No background job marks batches expired; expiry is enforced only when a transaction is validated.",
		"whm",
		20.5,
		0.9,
		attach="S_REV",
		width=230,
	)
	return d
