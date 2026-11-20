from bpmn_dsl import Diagram

from ._common import ERP, GL, L_AP, L_PUR, L_SYS, L_WH, PERPETUAL


def build():
	d = Diagram(
		"B04",
		"Purchase Return and Debit Note",
		purpose="Send goods back to a supplier or claim a price / quality allowance, record the Debit Note, and either "
		"offset it against open invoices or collect a refund.",
		trigger="Goods are defective, wrong or over-delivered, or the invoiced price is disputed.",
		participants="Supplier (external), Purchasing, Warehouse, Accounts Payable, ERPNext.",
		completion="Return recorded and the supplier balance corrected (offset or refunded).",
		scope="Commercial and accounting side of purchase returns. Valuation of returned stock and returns from the "
		"Rejected Warehouse are detailed in the Stock model (P04).",
		explain="The route follows how the goods came in: a return Purchase Receipt (then a Debit Note if already "
		"invoiced), or a Debit Note with Update Stock when the original invoice updated stock. A price-only claim "
		"needs no stock document. 'Update Outstanding for Self' (default on) decides whether the Debit Note keeps "
		"its own balance.",
		assumptions=["Perpetual inventory is enabled for the stock legs."],
		config=[
			"Purchase Invoice (return) > Update Outstanding for Self (default 1); Update Billed Amount in Purchase "
			"Order (default 0) / in Purchase Receipt (default 1).",
		],
		unverified=[],
		sources=[
			ERP + "controllers/sales_and_purchase_return.py:116, 191, 441-585",
			ERP + "accounts/doctype/purchase_invoice/purchase_invoice.py:787-789, 958-960, 1617, 1968-1974, 2046-2049",
			ERP + "stock/doctype/purchase_receipt/purchase_receipt.py:215-242, 513-521, 706-707",
			ERP + "accounts/doctype/payment_entry/payment_entry.py:3280-3289 (refund = Receive)",
		],
	)
	d.blackbox("sup", "Supplier")
	p = d.pool("co", "Company (ERPNext)", [L_PUR, L_WH, L_AP, L_SYS])
	p.start("S0", "Problem with delivered goods or price", "pur", 0)
	p.task("T_AGREE", "Agree return or credit with the supplier", "pur", 1, type="manual")
	p.gw("G_GOODS", "Goods sent back?", "pur", 2)
	p.task(
		"T_PRR",
		"Dispatch goods; submit Purchase Return (Purchase Receipt)",
		"wh",
		3,
		doctype="Purchase Receipt (Is Return)",
		action="Purchase Receipt > Create > Purchase Return (or Return Qty from Rejected Warehouse), Submit",
		status="-> Return; original -> Return Issued at 100%",
		sle="Outward SLE at the original receipt rate",
		gl="Dr Stock Received But Not Billed, Cr Stock In Hand",
		config=PERPETUAL,
		module="Stock",
	)
	p.gw("G_INV", "Receipt already invoiced?", "ap", 4)
	p.end("E_NOINV", "Return recorded; receipt billing reduced", "ap", 5, row=3)
	p.task(
		"T_DN",
		"Create Debit Note from the Purchase Invoice",
		"ap",
		5,
		doctype="Purchase Invoice (Is Return)",
		action="Return Purchase Receipt > Debit Note, or Purchase Invoice > Create > Return / Debit Note; Submit",
	)
	p.task(
		"T_DNUS",
		"Dispatch goods; submit Debit Note with Update Stock",
		"ap",
		5,
		row=1,
		doctype="Purchase Invoice (Is Return, Update Stock)",
		action="Purchase Invoice > Create > Return / Debit Note (keep Update Stock), Submit",
		sle="Outward SLE at the original rate",
	)
	p.task(
		"T_DNP",
		"Submit Debit Note without stock (price / quality claim)",
		"ap",
		5,
		row=2,
		doctype="Purchase Invoice (Is Return)",
		action="Return / Debit Note with adjusted qty or rate, Submit",
		sle="None",
	)
	p.gw("G_DM", "", "ap", 6)
	p.task(
		"S_GL",
		"Post GL: Dr Creditors, Cr SRBNB / expense / stock",
		"sys",
		7,
		type="service",
		doctype="GL Entry, Payment Ledger Entry",
		gl="Dr Creditors, Cr Stock Received But Not Billed or expense (and stock with Update Stock), reverse taxes",
		status="Debit Note -> Return; original -> Debit Note Issued only when its outstanding reaches zero",
	)
	p.gw("G_SELF", "Update Outstanding for Self?", "ap", 8)
	p.task(
		"S_RED",
		"Debit applied to the original invoice; its outstanding reduced",
		"sys",
		9,
		row=1,
		type="service",
		doctype="Purchase Invoice",
		gl="Entry posted against the original invoice",
		desc="Forced back to 'self' if the debit exceeds the original's outstanding.",
	)
	p.gw("G_SET", "Refund or offset?", "ap", 9)
	p.task(
		"T_RCV",
		"Record refund: Payment Entry (Receive) from supplier",
		"ap",
		10,
		doctype="Payment Entry",
		action="Debit Note > Create > Payment (payment type Receive), Submit",
		gl="Dr Bank, Cr Creditors",
		module="Accounts",
	)
	p.task(
		"T_REC",
		"Offset against open invoices with Payment Reconciliation",
		"ap",
		10,
		row=1,
		doctype="Payment Reconciliation",
		action="Get unreconciled entries, allocate debit note, Reconcile",
		module="Accounts",
	)
	p.gw("G_J", "", "ap", 11)
	p.end("E_DONE", "Supplier balance corrected", "ap", 12)

	p.chain("S0", "T_AGREE", "G_GOODS")
	p.seq("G_GOODS", "T_PRR", "Yes, received on Purchase Receipt", default=True)
	p.seq("G_GOODS", "T_DNUS", "Yes, received on invoice with Update Stock")
	p.seq("G_GOODS", "T_DNP", "No (price / quality claim)")
	p.seq("T_PRR", "G_INV")
	p.seq("G_INV", "T_DN", "Yes", default=True)
	p.seq("G_INV", "E_NOINV", "No")
	for t in ("T_DN", "T_DNUS", "T_DNP"):
		p.seq(t, "G_DM")
	p.chain("G_DM", "S_GL", "G_SELF")
	p.seq("G_SELF", "G_SET", "Yes (default)", default=True)
	p.seq("G_SELF", "S_RED", "No")
	p.seq("S_RED", "G_J", route="hfirst")
	p.seq("G_SET", "T_RCV", "Refund")
	p.seq("G_SET", "T_REC", "Offset", default=True)
	p.seq("T_RCV", "G_J")
	p.seq("T_REC", "G_J")
	p.seq("G_J", "E_DONE")

	d.msg("T_AGREE", "sup", "Return / claim")
	d.msg("T_PRR", "sup", "Returned goods")
	d.msg("sup", "T_RCV", "Refund")
	p.store("DS_GL", GL, "sys", 7, 1.3)
	p.writes("S_GL", "DS_GL")
	return d
