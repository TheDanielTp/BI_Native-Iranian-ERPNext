from bpmn_dsl import Diagram

from ._common import ERP


def build():
	d = Diagram(
		"S00",
		"Order to Cash (Selling end-to-end)",
		purpose="Show the complete Selling cycle from enquiry to collected cash and how the detailed Selling "
		"processes S01-S04 hand over to each other.",
		trigger="A customer enquiry, or a customer purchase order without a prior quotation.",
		participants="Customer (external), Sales, Warehouse, Accounts Receivable.",
		completion="Order delivered and paid, or no sale (quotation lost / expired).",
		scope="Overview only; each call activity is a detailed diagram. Stock-side detail is in the Stock model "
		"(P08 delivery, P09 returns).",
		explain="Billing (S03) can start after each delivery inside S02; the overview shows the main order of "
		"hand-overs. Returns and disputes (S04) are an optional branch.",
		assumptions=[],
		config=["Selling Settings > Sales Order Required / Delivery Note Required decide which documents may be skipped."],
		unverified=[],
		sources=[ERP + "selling/, stock/doctype/delivery_note/, accounts/doctype/sales_invoice/, accounts/doctype/payment_entry/"],
	)
	d.blackbox("cust", "Customer")
	p = d.pool("co", "Company (ERPNext)", [("sal", "Sales"), ("wh", "Warehouse"), ("ar", "Accounts Receivable")])
	p.start("S0", "Customer enquiry", "sal", 0, trigger="message")
	p.task("CA_S01", "Lead and Opportunity to Quotation (S01)", "sal", 1, type="call", calls="Process_S01_co", doctype="Lead, Opportunity, Quotation")
	p.gw("G_WON", "Quotation accepted?", "sal", 2)
	p.end("E_LOST", "No sale (Lost / Expired)", "sal", 5, row=1)
	p.start("S_DIR", "Customer order without quotation", "sal", 3, row=2, trigger="message")
	p.gw("G_M", "", "sal", 4)
	p.task("CA_S02", "Sales Order to Delivery (S02)", "wh", 5, type="call", calls="Process_S02_co", doctype="Sales Order, Delivery Note")
	p.task("CA_S03", "Sales Invoice to Cash Collection (S03)", "ar", 6, type="call", calls="Process_S03_co", doctype="Sales Invoice, Payment Request, Payment Entry, Dunning")
	p.gw("G_RET", "Return or dispute?", "ar", 7)
	p.task("CA_S04", "Sales Return and Credit Note (S04)", "ar", 8, row=1, type="call", calls="Process_S04_co", doctype="Delivery Note / Sales Invoice (Is Return), Payment Entry")
	p.gw("G_J", "", "ar", 9)
	p.end("E_DONE", "Order delivered and paid", "ar", 10)

	p.chain("S0", "CA_S01", "G_WON")
	p.seq("G_WON", "G_M", "Yes", default=True)
	p.seq("G_WON", "E_LOST", "No")
	p.seq("S_DIR", "G_M", route="hfirst")
	p.chain("G_M", "CA_S02", "CA_S03", "G_RET")
	p.seq("G_RET", "G_J", "No", default=True)
	p.seq("G_RET", "CA_S04", "Yes")
	p.seq("CA_S04", "G_J")
	p.seq("G_J", "E_DONE")
	d.msg("cust", "S0", "Enquiry")
	d.msg("cust", "S_DIR", "Purchase order")
	return d
