from bpmn_dsl import Diagram

from ._common import BIN, ERP, GL, L_ACC, L_PUR, L_SYS, L_WH, PERPETUAL, SLE, SRE


def build():
	d = Diagram(
		"P02",
		"Procure to Receive",
		purpose="Order stock items from a supplier, receive them (fully or in several partial deliveries) into a "
		"warehouse, value them, and match the supplier invoice.",
		trigger="An approved purchase requirement (Material Request of type Purchase, Production Plan or a direct "
		"buyer decision).",
		participants="Supplier (external), Purchasing, Warehouse, Quality Control, Accounting, ERPNext.",
		completion="Purchase Order status Completed (fully received and billed) or Closed (short-closed).",
		scope="Covers PO creation, every receipt, the standard Purchase Receipt route and the alternative Purchase "
		"Invoice with Update Stock route, and invoicing. Inspection detail is in P03, returns in P04, landed costs "
		"in P05, subcontracted POs in P14, drop-ship POs (no stock movement) in P08, inter-company POs in P16.",
		explain="The loop back to 'Goods arrive' represents partial deliveries; the PO stays 'To Receive and Bill' "
		"until the last receipt. The lower branch (Purchase Invoice with Update Stock) bypasses the Purchase "
		"Receipt and is only possible when Buying Settings > Purchase Receipt Required = No or the supplier is "
		"exempted.",
		assumptions=[
			"Perpetual inventory is enabled.",
			"Purchase Invoice is made after the receipt; ERPNext also allows invoicing before receipt (not drawn).",
		],
		config=[
			"Buying Settings > Purchase Order Required / Purchase Receipt Required (Supplier-level exemptions).",
			"Stock Settings / Item > Over Delivery/Receipt Allowance (%) and Role Allowed to Over Deliver/Receive.",
			"Item > Inspection Required before Purchase (triggers P03).",
			"Purchase Receipt > Apply Putaway Rule.",
			"Stock Settings > Enable Stock Reservation + Auto Reserve Stock for Sales Order on Purchase.",
			"Buying Settings > Set Landed Cost Based on Purchase Invoice Rate (rate difference re-values the receipt).",
			"Buying Settings > Bill for Rejected Quantity / Set Valuation Rate for Rejected Materials.",
		],
		unverified=[
			"Without 'Set Landed Cost Based on Purchase Invoice Rate', a PI/PR price difference was not traced to a "
			"specific variance posting; it is assumed to remain in Stock Received But Not Billed.",
			"PO status 'Delivered' exists but no v16 code path sets it.",
		],
		sources=[
			ERP + "buying/doctype/purchase_order/purchase_order.py:405-466 (on_submit, Bin ordered qty)",
			ERP + "stock/doctype/purchase_receipt/purchase_receipt.py:246-400, 468-829 (validate, on_submit, GL)",
			ERP + "controllers/buying_controller.py:784-1008 (rejected qty, SLE)",
			ERP + "accounts/doctype/purchase_invoice/purchase_invoice.py:625-666, 807-819, 1174-1287",
			ERP + "controllers/status_updater.py:68-114, 418-466 (statuses, over-receipt)",
		],
	)
	d.blackbox("sup", "Supplier")
	p = d.pool("co", "Company (ERPNext)", [L_PUR, L_WH, ("qc", "Quality Control (Quality Manager)"), L_ACC, L_SYS])

	p.start("S0", "Purchase requirement approved", "pur", 0)
	p.gw("G_SRC", "Quotation needed?", "pur", 1)
	p.task(
		"T_RFQ",
		"Request for Quotation / Supplier Quotation",
		"pur",
		2,
		row=1,
		doctype="Request for Quotation, Supplier Quotation",
		action="Create, Submit",
		optional="Sourcing documents are optional",
		module="Buying",
	)
	p.gw("G_SRCM", "", "pur", 3)
	p.task(
		"T_PO",
		"Create and submit Purchase Order",
		"pur",
		4,
		doctype="Purchase Order",
		action="Create (from Material Request / Supplier Quotation / blank), Save, Submit",
		status="Draft -> To Receive and Bill",
		sle="No SLE; Bin.ordered_qty increases (stock items, not drop-ship)",
		gl="None",
		module="Buying",
		source=ERP + "buying/doctype/purchase_order/purchase_order.py:405-466",
	)
	p.doc("D_PO", "Purchase Order [To Receive and Bill]", "pur", 4, 1)
	p.writes("T_PO", "D_PO")
	p.gw("GM_RCV", "", "wh", 5)
	p.catch("C_GOODS", "Goods and supplier delivery note arrive", "wh", 6, trigger="message")
	p.task("T_UNLOAD", "Unload, count and check goods against the order", "wh", 7, type="manual")
	p.gw("G_DOC", "Receiving document?", "wh", 8)
	p.task(
		"T_PR",
		"Create Purchase Receipt from PO (qty, warehouse, batch/serial)",
		"wh",
		9,
		doctype="Purchase Receipt",
		action="Create from Purchase Order, Save",
		status="-> Draft",
		config="Apply Putaway Rule (splits rows by rule priority / capacity on save)",
		desc="Received qty = accepted qty + rejected qty; rejected qty needs a Rejected Warehouse.",
	)
	p.gw("G_QI", "Inspection required before purchase?", "wh", 10)
	p.task(
		"CA_QI",
		"Incoming Quality Inspection (P03)",
		"qc",
		11,
		type="call",
		calls="Process_P03_co",
		doctype="Quality Inspection",
		config="Item > Inspection Required before Purchase",
	)
	p.gw("G_QIM", "", "wh", 12)
	p.task(
		"T_SUB",
		"Submit Purchase Receipt",
		"wh",
		13,
		doctype="Purchase Receipt",
		action="Submit",
		status="Draft -> To Bill (or Completed if zero value)",
	)
	p.doc("D_PR", "Purchase Receipt [To Bill]", "wh", 13, 1)
	p.writes("T_SUB", "D_PR")
	p.task(
		"S_VAL",
		"Validate receipt (PO open, over-receipt, QI, PO required)",
		"sys",
		14,
		type="rule",
		doctype="Purchase Receipt",
		action="validate / before_submit",
		desc="Rejects On Hold or Closed POs; over-receipt above the allowance needs the allowed role; QI checks "
		"per Stock Settings (P03); Purchase Order Required (internal transfers exempt); putaway capacity.",
		source=ERP + "stock/doctype/purchase_receipt/purchase_receipt.py:252-339; controllers/stock_controller.py:2128-2163",
	)
	p.boundary("B_VAL", "Validation error", "S_VAL", trigger="error", side="top", offset=0.85, exception=True)
	p.task(
		"T_FIX",
		"Correct receipt or get approval from the over-receipt role",
		"wh",
		15,
		row=1,
		exception=True,
		doctype="Purchase Receipt",
		action="Edit draft",
	)
	p.task(
		"S_SLE",
		"Post SLE (accepted + rejected warehouse); update Bin and PO",
		"sys",
		15,
		type="service",
		doctype="Purchase Receipt",
		action="update_stock_ledger (on_submit)",
		sle="Inward SLE per row; rejected qty at zero rate unless 'Set Valuation Rate for Rejected Materials'; "
		"Bin.actual_qty up, Bin.ordered_qty down",
		status="PO To Receive and Bill -> To Bill when fully received; Material Request per_received",
		source=ERP + "controllers/buying_controller.py:814-956",
	)
	p.task(
		"S_GL",
		"Post GL: Dr Stock In Hand, Cr Stock Received But Not Billed",
		"sys",
		16,
		type="service",
		doctype="GL Entry",
		action="make_gl_entries",
		gl="Dr warehouse inventory account; Cr Stock Received But Not Billed (net amount); Cr valuation tax "
		"accounts; Cr landed-cost accounts of submitted LCVs",
		config=PERPETUAL,
		source=ERP + "stock/doctype/purchase_receipt/purchase_receipt.py:468-829",
	)
	p.task(
		"S_SRE",
		"Reserve received stock for linked Sales Order / Plan",
		"sys",
		17,
		type="service",
		doctype="Stock Reservation Entry",
		action="reserve_stock (on_submit)",
		sle="No SLE; Bin.reserved_stock",
		optional="Only with Enable Stock Reservation + Auto Reserve Stock for Sales Order on Purchase",
		source=ERP + "stock/doctype/purchase_receipt/purchase_receipt.py:984-1071",
	)
	p.task(
		"T_PI",
		"Create and submit Purchase Invoice from receipt",
		"acc",
		18,
		doctype="Purchase Invoice",
		action="Create from Purchase Receipt / Purchase Order, Submit",
		status="PR To Bill -> Completed; PO -> Completed when also fully received",
		module="Accounts",
	)
	p.task(
		"S_GLPI",
		"Post GL: Dr Stock Received But Not Billed, Cr Creditors",
		"sys",
		19,
		type="service",
		doctype="GL Entry",
		gl="Dr SRBNB (PI net amount), Cr Creditors (supplier); exchange difference to Exchange Gain/Loss; "
		"if 'Set Landed Cost Based on PI Rate' the PR is re-valued and reposted (P12)",
		sle="No SLE (unless a rate-difference repost is triggered)",
		source=ERP + "accounts/doctype/purchase_invoice/purchase_invoice.py:1174-1287; "
		"stock/doctype/purchase_receipt/purchase_receipt.py:1324-1484",
	)
	# alternative route: Purchase Invoice with Update Stock
	p.task(
		"T_PIUS",
		"Create and submit Purchase Invoice with Update Stock",
		"acc",
		9,
		doctype="Purchase Invoice",
		action="Create from PO, tick Update Stock, Submit",
		status="PO received % and billed % updated",
		config="Allowed for stock items only when Purchase Receipt Required = No or supplier exemption",
		optional="Alternative to Purchase Receipt",
		source=ERP + "accounts/doctype/purchase_invoice/purchase_invoice.py:646-666, 760-819",
	)
	p.task(
		"S_PIUS",
		"Post SLE (inward) and GL: Dr Stock In Hand, Cr Creditors",
		"sys",
		10,
		row=1,
		type="service",
		doctype="Purchase Invoice",
		sle="Inward SLE (incl. rejected warehouse); Bin.actual_qty up; PO received qty",
		gl="Dr warehouse inventory account, Cr Creditors, Cr valuation taxes",
		config=PERPETUAL + " (GL for the stock leg)",
	)
	p.gw("G_J", "", "sys", 20)
	p.gw("G_FULL", "Remaining qty on the Purchase Order?", "pur", 21)
	p.end("E_DONE", "Purchase Order Completed", "pur", 23)
	p.task(
		"T_CLOSE",
		"Close Purchase Order (remaining qty not expected)",
		"pur",
		22,
		row=1,
		doctype="Purchase Order",
		action="Status > Close",
		status="-> Closed",
		sle="Bin.ordered_qty released for the open quantity",
	)
	p.end("E_CLOSED", "Purchase Order Closed", "pur", 23, row=1)

	p.chain("S0", "G_SRC")
	p.seq("G_SRC", "T_RFQ", "Yes")
	p.seq("G_SRC", "G_SRCM", "No", default=True)
	p.seq("T_RFQ", "G_SRCM")
	p.chain("G_SRCM", "T_PO", "GM_RCV", "C_GOODS", "T_UNLOAD", "G_DOC")
	p.seq("G_DOC", "T_PR", "Purchase Receipt", default=True)
	p.seq("G_DOC", "T_PIUS", "Purchase Invoice with Update Stock")
	p.seq("T_PR", "G_QI")
	p.seq("G_QI", "CA_QI", "Yes")
	p.seq("G_QI", "G_QIM", "No", default=True)
	p.seq("CA_QI", "G_QIM")
	p.chain("G_QIM", "T_SUB", "S_VAL", "S_SLE", "S_GL", "S_SRE", "T_PI", "S_GLPI", "G_J")
	p.seq("B_VAL", "T_FIX")
	p.seq("T_FIX", "G_QIM", route="up")
	p.seq("T_PIUS", "S_PIUS")
	p.seq("S_PIUS", "G_J", route="hfirst")
	p.seq("G_J", "G_FULL")
	p.seq("G_FULL", "GM_RCV", "Yes, next delivery", default=True, route="up", gap=30)
	p.seq("G_FULL", "E_DONE", "No, fully received")
	p.seq("G_FULL", "T_CLOSE", "Short-close")
	p.seq("T_CLOSE", "E_CLOSED")

	d.msg("T_RFQ", "sup", "RFQ", dx=-20)
	d.msg("sup", "T_RFQ", "Quotation", dx=20)
	d.msg("T_PO", "sup", "Purchase Order")
	d.msg("sup", "C_GOODS", "Goods + delivery note")
	d.msg("sup", "T_PI", "Supplier invoice")
	d.msg("sup", "T_PIUS", "Goods + invoice", dx=25)

	p.store("DS_BIN", BIN, "sys", 13, 2)
	p.store("DS_SLE", SLE, "sys", 15, 2)
	p.store("DS_GL", GL, "sys", 17, 2)
	p.store("DS_SRE", SRE, "sys", 18.2, 1)
	p.writes("S_SLE", "DS_SLE")
	p.writes("S_SLE", "DS_BIN")
	p.writes("S_GL", "DS_GL")
	p.writes("S_SRE", "DS_SRE")
	p.writes("S_GLPI", "DS_GL")
	p.writes("S_PIUS", "DS_SLE")

	p.note(
		"N_PRREQ",
		"Purchase Receipt Required = Yes blocks a Purchase Invoice for stock items without a receipt link, "
		"even with Update Stock (unless the supplier is exempted).",
		"pur",
		8.5,
		0.4,
		attach="G_DOC",
		width=250,
	)
	p.note(
		"N_LCV",
		"A Landed Cost Voucher (P05) can later add freight, duty or other charges to this receipt's valuation.",
		"acc",
		13,
		0.2,
		attach="S_GL",
		width=230,
	)
	return d
