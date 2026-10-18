from bpmn_dsl import Diagram

from ._common import BIN, ERP, GL, L_ACC, L_PUR, L_SYS, L_WH, PERPETUAL, SLE


def build():
	d = Diagram(
		"P04",
		"Purchase Return to Supplier and Debit Note",
		purpose="Send received goods (accepted stock or stock in the Rejected Warehouse) back to the supplier, reverse "
		"their stock value and settle the supplier account.",
		trigger="Rejected quantity is waiting in the Rejected Warehouse, a defect is found after receipt, or the "
		"supplier agrees to take goods back.",
		participants="Purchasing, Warehouse, Accounting, Supplier (external), ERPNext.",
		completion="Return document submitted, goods dispatched, and (if the receipt was already invoiced) a Debit "
		"Note submitted.",
		scope="Returns against a submitted Purchase Receipt or a Purchase Invoice with Update Stock. Replacement "
		"deliveries are new receipts (P02).",
		explain="The return route mirrors the original receiving route: a return Purchase Receipt for goods that "
		"came in on a receipt (optionally only from the Rejected Warehouse), or a Debit Note with Update Stock for "
		"goods that came in on an invoice.",
		assumptions=["Perpetual inventory is enabled."],
		config=[
			"Buying Settings > Set Valuation Rate for Rejected Materials (rejected stock otherwise leaves at zero value).",
			"Purchase Invoice (return) > Update Billed Amount in Purchase Order / Purchase Receipt.",
		],
		unverified=[],
		sources=[
			ERP + "controllers/sales_and_purchase_return.py:441-585, 752-877 (make_return_doc, return rates)",
			ERP + "stock/doctype/purchase_receipt/purchase_receipt.py:215-242, 513-521, 706-707, 1661-1665",
			ERP + "accounts/doctype/purchase_invoice/purchase_invoice.py:787-789, 1382-1423",
		],
	)
	d.blackbox("sup", "Supplier")
	p = d.pool("co", "Company (ERPNext)", [L_PUR, L_WH, L_ACC, L_SYS])
	p.start("S0", "Decision to return goods to supplier", "pur", 0)
	p.task("T_AGREE", "Agree return with supplier (RMA, replacement or credit)", "pur", 1, type="manual")
	p.gw("G_ORIG", "Goods were received on?", "pur", 2)
	p.gw("G_REJ", "Return from Rejected Warehouse?", "wh", 3)
	p.task(
		"T_RRW",
		"Create return: 'Return Qty from Rejected Warehouse'",
		"wh",
		4,
		row=1,
		doctype="Purchase Receipt (Is Return)",
		action="make_purchase_return_against_rejected_warehouse",
		status="-> Draft (rows: warehouse = rejected warehouse, negative qty)",
		source=ERP + "stock/doctype/purchase_receipt/purchase_receipt.py:1661-1665",
	)
	p.task(
		"T_RET",
		"Create Purchase Return from the Purchase Receipt",
		"wh",
		4,
		doctype="Purchase Receipt (Is Return)",
		action="'Create > Purchase Return' (make_return_doc), Save",
		status="-> Draft (Is Return, Return Against = original receipt, negative qty)",
	)
	p.gw("G_RM", "", "wh", 5)
	p.task("T_SUB", "Submit return receipt", "wh", 6, doctype="Purchase Receipt (Is Return)", action="Submit", status="-> Return")
	p.task(
		"S_SLE",
		"Post outward SLE at original rate; update receipt and PO",
		"sys",
		7,
		type="service",
		doctype="Purchase Receipt (Is Return)",
		sle="Outward SLE at the incoming rate of the original receipt row; Bin.actual_qty down",
		status="Original receipt per_returned; at 100% -> Return Issued; PO returned qty",
		source=ERP + "controllers/buying_controller.py:876-887",
	)
	p.task(
		"S_GL",
		"Post GL: Dr Stock Received But Not Billed, Cr Stock In Hand",
		"sys",
		8,
		type="service",
		doctype="GL Entry",
		gl="Dr SRBNB, Cr warehouse inventory account (no SRBNB leg when rejected stock was valued at zero)",
		config=PERPETUAL,
	)
	p.gw("G_BILLED", "Original receipt already invoiced?", "acc", 9)
	p.task(
		"T_DN",
		"Create and submit Debit Note from the return receipt",
		"acc",
		10,
		row=1,
		doctype="Purchase Invoice (Is Return)",
		action="'Debit Note' button on the return receipt, Submit",
		status="-> Debit Note Issued on the original invoice",
		gl="Dr Creditors, Cr SRBNB",
		module="Accounts",
	)
	p.gw("G_BM", "", "acc", 11)
	# invoice route
	p.task(
		"T_DNUS",
		"Create Debit Note with Update Stock from the Purchase Invoice",
		"acc",
		4,
		row=1,
		doctype="Purchase Invoice (Is Return, Update Stock)",
		action="'Create > Return / Debit Note', Submit",
		status="Original invoice -> Debit Note Issued",
	)
	p.task(
		"S_DNUS",
		"Post outward SLE and GL: Dr Creditors, Cr Stock In Hand",
		"sys",
		5,
		row=1,
		type="service",
		doctype="Purchase Invoice (Is Return)",
		sle="Outward SLE at the original rate; Bin.actual_qty down",
		gl="Dr Creditors, Cr warehouse inventory account (stock adjustment line for standalone returns)",
		config=PERPETUAL,
	)
	p.gw("G_JM", "", "wh", 12)
	p.task("T_SHIP", "Pack and dispatch goods to supplier", "wh", 13, type="manual")
	p.end("E_DONE", "Goods returned and supplier balance settled", "wh", 14)

	p.chain("S0", "T_AGREE", "G_ORIG")
	p.seq("G_ORIG", "G_REJ", "Purchase Receipt", default=True)
	p.seq("G_ORIG", "T_DNUS", "Purchase Invoice with Update Stock")
	p.seq("G_REJ", "T_RRW", "Yes")
	p.seq("G_REJ", "T_RET", "No", default=True)
	p.seq("T_RET", "G_RM")
	p.seq("T_RRW", "G_RM")
	p.chain("G_RM", "T_SUB", "S_SLE", "S_GL", "G_BILLED")
	p.seq("G_BILLED", "T_DN", "Yes")
	p.seq("G_BILLED", "G_BM", "No (receipt billing % is reduced)", default=True)
	p.seq("T_DN", "G_BM")
	p.seq("G_BM", "G_JM")
	p.seq("T_DNUS", "S_DNUS")
	p.seq("S_DNUS", "G_JM", route="hfirst")
	p.chain("G_JM", "T_SHIP", "E_DONE")

	d.msg("T_AGREE", "sup", "Return request")
	d.msg("T_SHIP", "sup", "Returned goods")
	d.msg("T_DN", "sup", "Debit Note", dx=-20)

	p.store("DS_SLE", SLE, "sys", 7, 2)
	p.store("DS_BIN", BIN, "sys", 6, 2)
	p.store("DS_GL", GL, "sys", 8.5, 2)
	p.writes("S_SLE", "DS_SLE")
	p.writes("S_SLE", "DS_BIN")
	p.writes("S_GL", "DS_GL")
	p.writes("S_DNUS", "DS_SLE")
	p.doc("D_RET", "Purchase Receipt (return) [Return]", "wh", 6, 1)
	p.writes("T_SUB", "D_RET")
	return d
