from bpmn_dsl import Diagram

from ._common import ERP, GL, L_AR, L_SAL, L_SYS, L_WH, PERPETUAL


def build():
	d = Diagram(
		"S04",
		"Sales Return and Credit Note",
		purpose="Handle goods coming back from a customer or a price / quality adjustment: bring returned stock back, "
		"issue a Credit Note, and either offset it against open invoices or refund the customer.",
		trigger="The customer returns goods or disputes an invoice.",
		participants="Customer (external), Sales, Warehouse, Accounts Receivable, ERPNext.",
		completion="Credit Note submitted and settled (offset against invoices or refunded).",
		scope="Commercial and accounting side of returns. Stock valuation of returned goods is detailed in the Stock "
		"model (P09). There is no RMA document in standard ERPNext.",
		explain="The route depends on how the goods left: a Delivery Note return plus a separate Credit Note, or one "
		"Credit Note with Update Stock when the original invoice updated stock. A price-only adjustment needs no "
		"stock document. The 'Update Outstanding for Self' flag (default on) decides whether the credit note keeps "
		"its own balance.",
		assumptions=["Perpetual inventory is enabled for the stock legs."],
		config=[
			"Delivery Note (return) > Issue Credit Note (creates and submits the return invoice automatically).",
			"Sales Invoice (return) > Update Outstanding for Self (default 1); Update Billed Amount in Sales Order "
			"(default 0).",
			"Company > Default Warehouse for Sales Return.",
		],
		unverified=[],
		sources=[
			ERP + "controllers/sales_and_purchase_return.py:78-83, 441-645",
			ERP + "accounts/doctype/sales_invoice/sales_invoice.py:481-483, 1675, 2290-2296",
			ERP + "controllers/accounts_controller.py:208-240 (update_outstanding_for_self forced on)",
			ERP + "stock/doctype/delivery_note/delivery_note.py:461-462, 656-671",
			ERP + "accounts/doctype/payment_entry/payment_entry.py:3280-3290 (refund = Pay)",
		],
	)
	d.blackbox("cust", "Customer")
	p = d.pool("co", "Company (ERPNext)", [L_SAL, L_WH, L_AR, L_SYS])
	p.start("S0", "Customer returns goods or disputes invoice", "sal", 0, trigger="message")
	p.task("T_AUTH", "Agree return or price adjustment", "sal", 1, type="manual", desc="No standard RMA document.")
	p.gw("G_GOODS", "Goods physically returned?", "sal", 2)
	p.gw("G_US", "Did the original invoice update stock?", "wh", 3)
	p.task(
		"T_DNR",
		"Receive goods; submit Sales Return (Delivery Note)",
		"wh",
		4,
		doctype="Delivery Note (Is Return)",
		action="Delivery Note > Create > Sales Return, Submit",
		status="-> Return; original Delivery Note -> Return Issued at 100%",
		sle="Inward SLE at the original outgoing rate",
		gl="Dr Stock In Hand, Cr Cost of Goods Sold",
		config=PERPETUAL,
		module="Stock",
	)
	p.task(
		"T_CN",
		"Create Credit Note from the Sales Invoice",
		"ar",
		5,
		doctype="Sales Invoice (Is Return)",
		action="Sales Invoice > Create > Return / Credit Note, Submit",
		desc="Can be created automatically by ticking 'Issue Credit Note' on the return Delivery Note.",
	)
	p.task(
		"T_CNUS",
		"Receive goods; submit Credit Note with Update Stock",
		"ar",
		4,
		row=1,
		doctype="Sales Invoice (Is Return, Update Stock)",
		action="Sales Invoice > Create > Return / Credit Note, keep Update Stock, Submit",
		sle="Inward SLE at the original outgoing rate",
		gl="Dr Stock, Cr COGS (stock leg) in addition to the credit entries",
		desc="Update Stock on a return is allowed only if the original invoice had Update Stock.",
	)
	p.task(
		"T_CNP",
		"Submit Credit Note without stock (price / quality adjustment)",
		"ar",
		4,
		row=2,
		doctype="Sales Invoice (Is Return)",
		action="Return / Credit Note with adjusted qty or rate, Submit",
		sle="None",
	)
	p.gw("G_CNM", "", "ar", 6)
	p.task(
		"S_GL",
		"Post GL: Dr Income and Taxes, Cr Debtors",
		"sys",
		7,
		type="service",
		doctype="GL Entry, Payment Ledger Entry",
		gl="Dr Income / Taxes, Cr Debtors",
		status="Credit Note -> Return; original -> Credit Note Issued only when its outstanding reaches zero",
	)
	p.gw("G_SELF", "Update Outstanding for Self?", "ar", 8)
	p.task(
		"S_RED",
		"Credit applied to original invoice; outstanding reduced",
		"sys",
		9,
		row=1,
		type="service",
		doctype="Sales Invoice",
		gl="Credit posted against the original invoice (against_voucher)",
		desc="Forced back to 'self' if the credit exceeds the original's outstanding.",
	)
	p.gw("G_SETTLE", "Refund or offset?", "ar", 9)
	p.task(
		"T_REF",
		"Refund customer: Payment Entry (Pay) from the Credit Note",
		"ar",
		10,
		doctype="Payment Entry",
		action="Credit Note > Create > Payment (payment type Pay), Submit",
		gl="Dr Debtors, Cr Bank / Cash",
		module="Accounts",
	)
	p.task(
		"T_REC",
		"Offset against open invoices with Payment Reconciliation",
		"ar",
		10,
		row=1,
		doctype="Payment Reconciliation",
		action="Get unreconciled entries, allocate credit note to invoices, Reconcile",
		module="Accounts",
	)
	p.gw("G_J", "", "ar", 11)
	p.end("E_DONE", "Customer balance corrected", "ar", 12)

	p.chain("S0", "T_AUTH", "G_GOODS")
	p.seq("G_GOODS", "G_US", "Yes", default=True)
	p.seq("G_GOODS", "T_CNP", "No")
	p.seq("G_US", "T_DNR", "No (delivered by Delivery Note)", default=True)
	p.seq("G_US", "T_CNUS", "Yes")
	p.seq("T_DNR", "T_CN")
	p.seq("T_CN", "G_CNM")
	p.seq("T_CNUS", "G_CNM")
	p.seq("T_CNP", "G_CNM")
	p.chain("G_CNM", "S_GL", "G_SELF")
	p.seq("G_SELF", "G_SETTLE", "Yes (default)", default=True)
	p.seq("G_SELF", "S_RED", "No")
	p.seq("S_RED", "G_J", route="hfirst")
	p.seq("G_SETTLE", "T_REF", "Refund")
	p.seq("G_SETTLE", "T_REC", "Offset", default=True)
	p.seq("T_REF", "G_J")
	p.seq("T_REC", "G_J")
	p.seq("G_J", "E_DONE")

	d.msg("cust", "S0", "Return / complaint")
	d.msg("T_CN", "cust", "Credit Note")
	d.msg("T_REF", "cust", "Refund")

	p.store("DS_GL", GL, "sys", 7, 1.3)
	p.writes("S_GL", "DS_GL")
	return d
