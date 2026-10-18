from bpmn_dsl import Diagram

from ._common import BIN, ERP, GL, L_ACC, L_SAL, L_SYS, L_WH, PERPETUAL, SLE, SRE


def build():
	d = Diagram(
		"P08",
		"Order to Delivery",
		purpose="Fulfil customer orders from stock: optionally reserve and pick, deliver (fully or partially), "
		"move the cost to Cost of Goods Sold and invoice the customer.",
		trigger="A customer order is received.",
		participants="Customer (external), Sales, Warehouse, Logistics, Accounting, Carrier (external), ERPNext.",
		completion="Sales Order Completed (fully delivered and billed) or Closed.",
		scope="Stock-relevant fulfilment of a Sales Order. Make-to-order supply is delegated to P02 / P13; drop-ship "
		"lines are shown only to make clear they create no stock movement; returns are P09; internal customers "
		"are P16; job-work customers are P15.",
		explain="The loop back to 'Prepare next delivery' represents partial deliveries. Two delivery documents are "
		"possible: the standard Delivery Note (stock) followed by a Sales Invoice (billing), or a Sales Invoice "
		"with Update Stock that does both at once.",
		assumptions=[
			"Perpetual inventory is enabled.",
			"Invoicing after delivery is drawn; ERPNext also allows invoicing first and delivering against the "
			"invoice (Sales Invoice > Create Delivery Note).",
		],
		config=[
			"Selling Settings > Sales Order Required / Delivery Note Required (customer-level exemptions).",
			"Stock Settings > Enable Stock Reservation, Allow Partial Reservation, Auto Reserve Stock.",
			"Stock Settings > Pick Serial / Batch Based On (FIFO / LIFO / Expiry); Pick List > Pick Manually / Scan Mode.",
			"Stock Settings / Item > Over Delivery/Receipt Allowance; Role Allowed to Over Deliver/Receive.",
			"Item > Inspection Required before Delivery (Outgoing Quality Inspection).",
			"Product Bundle: stock is posted for the packed (component) items.",
		],
		unverified=[
			"Shipment statuses Booked / Completed are not set by ERPNext core (carrier integration apps may do so).",
			"PO status 'Delivered' for drop-ship is not set by v16 code; delivery is recorded via 'Deliver (Dropship)'.",
		],
		sources=[
			ERP + "selling/doctype/sales_order/sales_order.py:501-652, 1166-1300, 1929-1940",
			ERP + "stock/doctype/stock_reservation_entry/stock_reservation_entry.py:93-115, 530-553",
			ERP + "stock/doctype/pick_list/pick_list.py:246-286, 1319-1459",
			ERP + "stock/doctype/delivery_note/delivery_note.py:280-300, 447-479, 585-635",
			ERP + "stock/doctype/packing_slip/packing_slip.py:79-85; stock/doctype/delivery_trip/delivery_trip.py",
			ERP + "controllers/selling_controller.py:350-406, 661-691, 915-1000; controllers/stock_controller.py:754-825",
			ERP + "accounts/doctype/sales_invoice/sales_invoice.py:494-503, 1167-1185, 1632-1801",
		],
	)
	d.blackbox("cust", "Customer")
	p = d.pool(
		"co",
		"Company (ERPNext)",
		[L_SAL, L_WH, ("log", "Logistics / Dispatch (Stock User, Delivery User)"), L_ACC, L_SYS],
	)
	p.start("S0", "Customer order received", "sal", 0, trigger="message")
	p.task(
		"T_SO",
		"Create and submit Sales Order",
		"sal",
		1,
		doctype="Sales Order",
		action="Create (from Quotation or blank), Save, Submit",
		status="Draft -> To Deliver and Bill",
		sle="No SLE; Bin.reserved_qty increases (soft reservation, not for drop-ship lines)",
		gl="None",
		module="Selling",
		desc="With 'Reserve Stock' ticked and reservation enabled, hard reservations are created on submit.",
	)
	p.doc("D_SO", "Sales Order [To Deliver and Bill]", "sal", 1, 1)
	p.writes("T_SO", "D_SO")
	p.gw("G_FUL", "Fulfilment route?", "sal", 2)
	p.task(
		"T_DS",
		"Create Purchase Order for drop-ship lines",
		"sal",
		3,
		row=1,
		doctype="Purchase Order",
		action="Sales Order > Create > Purchase Order (Delivered By Supplier)",
		sle="None (drop-ship lines excluded from reserved / ordered qty)",
		optional="Only for lines marked Delivered By Supplier",
		module="Buying",
	)
	p.task(
		"T_DSD",
		"Record supplier delivery: 'Deliver (Dropship)'",
		"sal",
		4,
		row=1,
		doctype="Purchase Order",
		action="Status > Deliver (Dropship)",
		status="PO received %, Sales Order delivered % updated",
		sle="No SLE and no GL: the company never holds the stock",
	)
	p.task(
		"CA_MTO",
		"Procure (P02) or manufacture (P13) to order",
		"sal",
		3,
		row=2,
		type="call",
		calls="Process_P02_co",
		doctype="Purchase Order / Work Order",
		optional="Only when stock is insufficient",
	)
	p.gw("GM_LOOP", "", "wh", 4)
	p.gw("G_PREP", "Reservation / picking approach?", "wh", 5)
	p.task(
		"S_SRE",
		"Create Stock Reservation Entries for the order",
		"sys",
		6,
		type="service",
		doctype="Stock Reservation Entry",
		action="On Sales Order submit (Reserve Stock) or 'Reserve' action",
		status="-> Reserved / Partially Reserved",
		sle="No SLE; Bin.reserved_stock up; other documents cannot consume this stock",
		config="Stock Settings > Enable Stock Reservation",
		optional="Requires stock reservation to be enabled",
		source=ERP + "stock/doctype/stock_reservation_entry/stock_reservation_entry.py:93-115",
	)
	p.task(
		"T_PL",
		"Create and submit Pick List (purpose Delivery)",
		"wh",
		6,
		row=1,
		doctype="Pick List",
		action="Sales Order > Create > Pick List; locations proposed; Submit",
		status="Draft -> Open",
		sle="None",
		optional="Pick List is optional",
		desc="Not allowed when the Sales Order already has reserved stock. A submitted Pick List can reserve its "
		"picked stock ('Reserve').",
	)
	p.doc("D_PL", "Pick List [Open -> Completed]", "wh", 6, 2)
	p.writes("T_PL", "D_PL")
	p.gw("GM_PREP", "", "wh", 8)
	p.task("T_PICK", "Pick and stage goods", "wh", 9, type="manual")
	p.gw("G_ROUTE", "Delivery document?", "wh", 10)
	p.task(
		"T_DN",
		"Create Delivery Note, select batches / serials, Save",
		"wh",
		11,
		doctype="Delivery Note",
		action="Create from Sales Order / Pick List / reserved stock, Save",
		status="-> Draft",
		desc="Product Bundles expand into Packed Items. Reserved stock fixes the warehouse and batches.",
	)
	p.task(
		"T_SIUS",
		"Create and submit Sales Invoice with Update Stock",
		"acc",
		11,
		doctype="Sales Invoice",
		action="Create from Sales Order / Pick List, tick Update Stock, Submit",
		status="Sales Order delivered % and billed % updated",
		optional="Alternative to Delivery Note (not allowed with drop-ship lines)",
		module="Accounts",
	)
	p.task(
		"S_SIUS",
		"Post outward SLE and GL (COGS / Stock, Debtors / Income)",
		"sys",
		12,
		row=1,
		type="service",
		doctype="Sales Invoice",
		sle="Outward SLE; reservations consumed; Bin.actual_qty down",
		gl="Dr Debtors, Cr Income and Taxes; Dr Cost of Goods Sold, Cr Stock In Hand",
		config=PERPETUAL + " (stock leg)",
	)
	p.gw("G_QI", "Inspection before delivery required?", "wh", 12)
	p.task(
		"CA_QI",
		"Outgoing Quality Inspection",
		"wh",
		13,
		row=1,
		type="call",
		calls="Process_P03_co",
		doctype="Quality Inspection (Outgoing)",
		config="Item > Inspection Required before Delivery; Stop / Warn per Stock Settings",
	)
	p.gw("GM_QI", "", "wh", 14)
	p.gw("G_PACK", "Packing Slips used?", "wh", 15)
	p.task(
		"T_PS",
		"Pack goods and submit Packing Slip(s)",
		"log",
		16,
		doctype="Packing Slip",
		action="Create from draft Delivery Note, Submit",
		optional="Packing Slip is optional",
		desc="Only allowed against a draft Delivery Note; cancelled automatically with the Delivery Note.",
	)
	p.gw("GM_PACK", "", "wh", 17)
	p.task(
		"T_DNSUB",
		"Submit Delivery Note",
		"wh",
		18,
		doctype="Delivery Note",
		action="Submit",
		status="Draft -> To Bill",
	)
	p.doc("D_DN", "Delivery Note [To Bill]", "wh", 18, 1)
	p.writes("T_DNSUB", "D_DN")
	p.task(
		"S_VAL",
		"Validate order, over-delivery, reservation, packing, QI, stock",
		"sys",
		19,
		type="rule",
		doctype="Delivery Note",
		action="validate / on_submit",
		desc="Sales Order On Hold or Closed blocks delivery; packed qty must equal qty when Packing Slips exist; "
		"credit limit check; negative stock blocked unless allowed.",
	)
	p.boundary("B_VAL", "Validation error", "S_VAL", trigger="error", side="top", offset=0.85, exception=True)
	p.task("T_FIX", "Correct the draft Delivery Note", "wh", 20, row=1, exception=True, doctype="Delivery Note", action="Edit draft")
	p.task(
		"S_SLE",
		"Post outward SLE; consume reservations; update order",
		"sys",
		20,
		type="service",
		doctype="Delivery Note",
		sle="Outward SLE per item (packed items for bundles); Bin.actual_qty and reserved qty down",
		status="Sales Order per_delivered; Pick List -> Completed; Stock Reservation Entry -> Delivered",
	)
	p.task(
		"S_GL",
		"Post GL: Dr Cost of Goods Sold, Cr Stock In Hand",
		"sys",
		21,
		type="service",
		doctype="GL Entry",
		gl="Dr item expense account (default Cost of Goods Sold), Cr warehouse inventory account",
		config=PERPETUAL,
	)
	p.gw("GJ1", "", "log", 22)
	p.gw("G_TRP", "Transport documents needed?", "log", 23)
	p.task(
		"T_TRIP",
		"Plan Delivery Trip and / or book Shipment",
		"log",
		24,
		row=1,
		doctype="Delivery Trip, Shipment",
		action="Create from submitted Delivery Note, Submit",
		status="Delivery Trip Draft -> Scheduled -> In Transit -> Completed; Shipment Draft -> Submitted",
		sle="None",
		optional="Logistics documents are optional",
	)
	p.gw("GM_TRP", "", "log", 25)
	p.task("T_DISP", "Hand over goods to customer or carrier", "log", 26, type="manual")
	p.gw("G_INV", "Invoiced with Update Stock?", "acc", 27)
	p.task(
		"T_SI",
		"Create and submit Sales Invoice from Delivery Note(s)",
		"acc",
		28,
		doctype="Sales Invoice",
		action="Delivery Note > Create > Sales Invoice, Submit",
		status="Delivery Note To Bill -> Completed; Sales Order billed %",
		module="Accounts",
	)
	p.task(
		"S_GLSI",
		"Post GL: Dr Debtors, Cr Income and Taxes",
		"sys",
		29,
		type="service",
		doctype="GL Entry",
		gl="Dr Debtors, Cr Income, Cr Taxes (no stock effect)",
		sle="None",
	)
	p.gw("G_BJ", "", "acc", 30)
	p.gw("G_REM", "Remaining qty on the Sales Order?", "sal", 31)
	p.task(
		"T_CLOSE",
		"Close Sales Order",
		"sal",
		32,
		row=1,
		doctype="Sales Order",
		action="Status > Close",
		status="-> Closed",
		sle="Bin.reserved_qty released; reservations cancelled",
	)
	p.end("E_DONE", "Sales Order Completed", "sal", 33)
	p.end("E_CLOSED", "Sales Order Closed", "sal", 33, row=1)

	p.chain("S0", "T_SO", "G_FUL")
	p.seq("G_FUL", "GM_LOOP", "From stock", default=True)
	p.seq("G_FUL", "T_DS", "Drop ship")
	p.seq("G_FUL", "CA_MTO", "Make / buy to order")
	p.seq("T_DS", "T_DSD")
	p.seq("T_DSD", "G_BJ", route="hfirst")
	p.seq("CA_MTO", "GM_LOOP", route="hfirst")
	p.seq("GM_LOOP", "G_PREP")
	p.seq("G_PREP", "S_SRE", "Reserve stock")
	p.seq("G_PREP", "T_PL", "Pick List")
	p.seq("G_PREP", "GM_PREP", "Pick directly", default=True)
	p.seq("S_SRE", "GM_PREP")
	p.seq("T_PL", "GM_PREP")
	p.chain("GM_PREP", "T_PICK", "G_ROUTE")
	p.seq("G_ROUTE", "T_DN", "Delivery Note", default=True)
	p.seq("G_ROUTE", "T_SIUS", "Sales Invoice with Update Stock")
	p.seq("T_SIUS", "S_SIUS")
	p.seq("S_SIUS", "GJ1", route="hfirst")
	p.seq("T_DN", "G_QI")
	p.seq("G_QI", "CA_QI", "Yes")
	p.seq("G_QI", "GM_QI", "No", default=True)
	p.seq("CA_QI", "GM_QI")
	p.seq("GM_QI", "G_PACK")
	p.seq("G_PACK", "T_PS", "Yes")
	p.seq("G_PACK", "GM_PACK", "No", default=True)
	p.seq("T_PS", "GM_PACK")
	p.chain("GM_PACK", "T_DNSUB", "S_VAL", "S_SLE", "S_GL", "GJ1", "G_TRP")
	p.seq("B_VAL", "T_FIX")
	p.seq("T_FIX", "GM_PACK", route="up")
	p.seq("G_TRP", "T_TRIP", "Yes")
	p.seq("G_TRP", "GM_TRP", "No", default=True)
	p.seq("T_TRIP", "GM_TRP")
	p.chain("GM_TRP", "T_DISP", "G_INV")
	p.seq("G_INV", "T_SI", "No", default=True)
	p.seq("G_INV", "G_BJ", "Yes", route="hfirst")
	p.chain("T_SI", "S_GLSI", "G_BJ", "G_REM")
	p.seq("G_REM", "GM_LOOP", "Yes, next delivery", default=True)
	p.seq("G_REM", "E_DONE", "No, fully delivered")
	p.seq("G_REM", "T_CLOSE", "Not deliverable")
	p.seq("T_CLOSE", "E_CLOSED")

	d.msg("cust", "S0", "Order")
	d.msg("T_SO", "cust", "Order confirmation")
	d.msg("T_DISP", "cust", "Goods + Delivery Note")
	d.msg("T_SI", "cust", "Sales Invoice")
	d.blackbox("carrier", "Carrier")
	d.msg("T_TRIP", "carrier", "Shipment booking")

	p.store("DS_SRE", SRE, "sys", 6, 2)
	p.store("DS_BIN", BIN, "sys", 19, 2)
	p.store("DS_SLE", SLE, "sys", 20, 2)
	p.store("DS_GL", GL, "sys", 22, 2)
	p.writes("S_SRE", "DS_SRE")
	p.writes("S_SLE", "DS_SLE")
	p.writes("S_SLE", "DS_BIN")
	p.writes("S_GL", "DS_GL")
	p.writes("S_GLSI", "DS_GL")

	p.note(
		"N_SRE",
		"A Pick List cannot be created for an order that already has reserved stock; a submitted Pick List can "
		"reserve the picked stock instead. Neither posts stock ledger entries.",
		"sal",
		6.5,
		0.3,
		attach="G_PREP",
		width=260,
	)
	p.note(
		"N_GL",
		"There is no 'delivered but not billed' account: Cost of Goods Sold is booked on the Delivery Note.",
		"acc",
		20,
		0.2,
		attach="S_GL",
		width=230,
	)
	p.note(
		"N_DS",
		"Drop-ship lines: no stock ledger and no inventory GL entries.",
		"sal",
		5.5,
		1.7,
		attach="T_DSD",
		width=180,
	)
	return d
