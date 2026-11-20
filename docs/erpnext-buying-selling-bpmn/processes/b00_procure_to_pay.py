from bpmn_dsl import Diagram

from ._common import ERP


def build():
	d = Diagram(
		"B00",
		"Procure to Pay (Buying end-to-end)",
		purpose="Show the complete Buying cycle from a purchase need to the paid supplier invoice and how the detailed "
		"Buying processes B01-B04 hand over to each other.",
		trigger="A purchase need: Material Request of type Purchase (manual or automatic re-order) or a buyer decision.",
		participants="Supplier (external), Purchasing, Warehouse, Accounts Payable.",
		completion="Goods received and the supplier paid; or returns settled.",
		scope="Overview only; each call activity is a detailed diagram. The Material Request itself and the stock "
		"side of receiving are in the Stock model (P01, P02, P03).",
		explain="Sourcing (B01) is optional: a Purchase Order can be raised directly from a Material Request or for a "
		"known supplier. Invoicing (B03) can also happen before receipt (invoice against the Purchase Order).",
		assumptions=[],
		config=["Buying Settings > Purchase Order Required / Purchase Receipt Required decide which documents may be skipped."],
		unverified=[],
		sources=[ERP + "buying/, stock/doctype/purchase_receipt/, accounts/doctype/purchase_invoice/, accounts/doctype/payment_entry/"],
	)
	d.blackbox("sup", "Supplier")
	p = d.pool("co", "Company (ERPNext)", [("pur", "Purchasing"), ("wh", "Warehouse"), ("ap", "Accounts Payable")])
	p.start("S0", "Purchase need (Material Request or buyer)", "pur", 0, trigger="conditional")
	p.gw("G_SRC", "Quotations needed?", "pur", 1)
	p.task("CA_B01", "Supplier Sourcing: RFQ to Supplier Quotation (B01)", "pur", 2, row=1, type="call", calls="Process_B01_co", doctype="Request for Quotation, Supplier Quotation")
	p.gw("G_M", "", "pur", 3)
	p.task("CA_B02", "Purchase Order to Receipt (B02)", "wh", 4, type="call", calls="Process_B02_co", doctype="Purchase Order, Purchase Receipt")
	p.task("CA_B03", "Supplier Invoice to Payment (B03)", "ap", 5, type="call", calls="Process_B03_co", doctype="Purchase Invoice, Payment Entry, Payment Request, Payment Order")
	p.gw("G_RET", "Return or claim to supplier?", "ap", 6)
	p.task("CA_B04", "Purchase Return and Debit Note (B04)", "ap", 7, row=1, type="call", calls="Process_B04_co", doctype="Purchase Receipt / Purchase Invoice (Is Return), Payment Entry")
	p.gw("G_J", "", "ap", 8)
	p.end("E_DONE", "Goods received and supplier paid", "ap", 9)

	p.chain("S0", "G_SRC")
	p.seq("G_SRC", "CA_B01", "Yes")
	p.seq("G_SRC", "G_M", "No (known supplier / price)", default=True)
	p.seq("CA_B01", "G_M")
	p.chain("G_M", "CA_B02", "CA_B03", "G_RET")
	p.seq("G_RET", "G_J", "No", default=True)
	p.seq("G_RET", "CA_B04", "Yes")
	p.seq("CA_B04", "G_J")
	p.seq("G_J", "E_DONE")
	d.msg("CA_B01", "sup", "RFQ / quotations", dx=-20)
	d.msg("CA_B02", "sup", "Purchase Order / goods", dx=-20)
	d.msg("CA_B03", "sup", "Invoice / payment", dx=-20)
	return d
