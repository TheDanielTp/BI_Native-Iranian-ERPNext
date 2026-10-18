from bpmn_dsl import Diagram

from ._common import BIN, ERP, GL, L_ACC, L_SAL, L_SYS, L_WH, PERPETUAL, SLE


def build():
	d = Diagram(
		"P09",
		"Sales Return and Credit Note",
		purpose="Take back goods from a customer, put them back into stock at the right value, reverse cost of goods "
		"sold and, where the delivery was invoiced, issue a credit note.",
		trigger="A customer asks to return delivered goods.",
		participants="Customer (external), Sales, Warehouse, Accounting, ERPNext.",
		completion="Return document submitted, stock and COGS reversed, credit note issued when applicable, and the "
		"goods dispositioned.",
		scope="Returns against a Delivery Note or a Sales Invoice with Update Stock, and standalone returns. There is "
		"no RMA document in standard ERPNext; the authorisation step is manual. Refund payments are outside scope.",
		explain="The return route mirrors the original delivery document. A return Delivery Note can create its own "
		"credit note automatically ('Issue Credit Note').",
		assumptions=["Perpetual inventory is enabled."],
		config=[
			"Company > Default Warehouse for Sales Return.",
			"Delivery Note (return) > Issue Credit Note.",
			"Selling Settings > Don't Reserve Sales Order Qty on Sales Return; Set Zero Rate for Expired Batch.",
		],
		unverified=["Quality Inspection is not validated for returns; inspection of returned goods is a manual step."],
		sources=[
			ERP + "controllers/sales_and_purchase_return.py:441-645, 752-833",
			ERP + "controllers/selling_controller.py:500-659 (return incoming rate)",
			ERP + "stock/doctype/delivery_note/delivery_note.py:210-240, 461-462, 656-671",
		],
	)
	d.blackbox("cust", "Customer")
	p = d.pool("co", "Company (ERPNext)", [L_SAL, L_WH, L_ACC, L_SYS])
	p.start("S0", "Customer requests a return", "sal", 0, trigger="message")
	p.task("T_AUTH", "Authorise return (no standard RMA document)", "sal", 1, type="manual")
	p.catch("C_RCV", "Returned goods arrive", "wh", 2, trigger="message")
	p.task("T_CHK", "Check condition of returned goods", "wh", 3, type="manual")
	p.gw("G_ORIG", "Goods were delivered on?", "wh", 4)
	p.task(
		"T_DNR",
		"Create Sales Return from the Delivery Note",
		"wh",
		5,
		doctype="Delivery Note (Is Return)",
		action="Delivery Note > Create > Sales Return (make_return_doc), Save",
		status="-> Draft (Return Against = original, negative qty)",
	)
	p.task(
		"T_STD",
		"Create standalone return Delivery Note (no Return Against)",
		"wh",
		5,
		row=1,
		doctype="Delivery Note (Is Return)",
		action="New Delivery Note, tick Is Return",
		desc="Valued at the current valuation rate (fallback: selling rate).",
		exception=True,
	)
	p.task(
		"T_CNUS",
		"Create Credit Note with Update Stock from the Sales Invoice",
		"acc",
		5,
		doctype="Sales Invoice (Is Return, Update Stock)",
		action="Sales Invoice > Create > Return / Credit Note, Submit",
		status="Original invoice -> Credit Note Issued",
		desc="Update Stock on the return is only allowed if the original invoice updated stock.",
	)
	p.task(
		"S_CNUS",
		"Post inward SLE and GL (stock, COGS, income, debtors)",
		"sys",
		6,
		row=2,
		type="service",
		doctype="Sales Invoice (Is Return)",
		sle="Inward SLE at the original outgoing rate",
		gl="Dr Stock In Hand, Cr Cost of Goods Sold; Dr Income / Taxes, Cr Debtors",
		config=PERPETUAL + " (stock leg)",
	)
	p.gw("G_RM", "", "wh", 6)
	p.task(
		"T_SUB",
		"Set return warehouse and submit return Delivery Note",
		"wh",
		7,
		doctype="Delivery Note (Is Return)",
		action="Submit",
		status="-> Return; original Delivery Note -> Return Issued at 100%",
		config="Company > Default Warehouse for Sales Return",
	)
	p.doc("D_RET", "Delivery Note (return) [Return]", "wh", 7, 1)
	p.writes("T_SUB", "D_RET")
	p.task(
		"S_SLE",
		"Post inward SLE at the original outgoing rate; update order",
		"sys",
		8,
		type="service",
		doctype="Delivery Note (Is Return)",
		sle="Inward SLE; rate = original outgoing valuation (Moving Average items without serial/batch: current "
		"rate); Bin.actual_qty up",
		status="Sales Order returned qty; original per_returned",
		source=ERP + "controllers/selling_controller.py:500-659",
	)
	p.task(
		"S_GL",
		"Post GL: Dr Stock In Hand, Cr Cost of Goods Sold",
		"sys",
		9,
		type="service",
		doctype="GL Entry",
		gl="Dr warehouse inventory account, Cr item expense (COGS) account",
		config=PERPETUAL,
	)
	p.gw("G_CN", "Credit note?", "acc", 10)
	p.task(
		"T_CN",
		"Create and submit Credit Note from the Sales Invoice",
		"acc",
		11,
		row=1,
		doctype="Sales Invoice (Is Return)",
		action="Create from return Delivery Note or original invoice, Submit",
		gl="Dr Income / Taxes, Cr Debtors",
		module="Accounts",
	)
	p.task(
		"S_AUTOCN",
		"Create and submit return Sales Invoice automatically",
		"sys",
		11,
		row=1,
		type="service",
		doctype="Sales Invoice (Is Return)",
		action="make_return_invoice on Delivery Note submit",
		config="Delivery Note > Issue Credit Note",
		optional="Only when 'Issue Credit Note' is ticked",
	)
	p.gw("G_CNM", "", "acc", 12)
	p.gw("G_J", "", "acc", 13)
	p.gw("G_DISP", "Returned goods saleable?", "wh", 14)
	p.end("E_RESTOCK", "Returned stock available for sale", "wh", 15)
	p.task(
		"CA_MOVE",
		"Move to quarantine or write off (P06 / P07)",
		"wh",
		15,
		row=1,
		type="call",
		calls="Process_P06_co",
		doctype="Stock Entry (Material Transfer / Material Issue)",
	)
	p.end("E_QUAR", "Returned stock quarantined or written off", "wh", 16, row=1)

	p.chain("S0", "T_AUTH", "C_RCV", "T_CHK", "G_ORIG")
	p.seq("G_ORIG", "T_DNR", "Delivery Note", default=True)
	p.seq("G_ORIG", "T_STD", "No reference")
	p.seq("G_ORIG", "T_CNUS", "Sales Invoice with Update Stock")
	p.seq("T_DNR", "G_RM")
	p.seq("T_STD", "G_RM")
	p.chain("G_RM", "T_SUB", "S_SLE", "S_GL", "G_CN")
	p.seq("G_CN", "G_CNM", "Not invoiced", default=True)
	p.seq("G_CN", "T_CN", "Manual credit note")
	p.seq("G_CN", "S_AUTOCN", "Issue Credit Note ticked")
	p.seq("T_CN", "G_CNM")
	p.seq("S_AUTOCN", "G_CNM", route="hfirst")
	p.seq("G_CNM", "G_J")
	p.seq("T_CNUS", "S_CNUS")
	p.seq("S_CNUS", "G_J", route="hfirst")
	p.seq("G_J", "G_DISP")
	p.seq("G_DISP", "E_RESTOCK", "Yes", default=True)
	p.seq("G_DISP", "CA_MOVE", "No")
	p.seq("CA_MOVE", "E_QUAR")

	d.msg("cust", "S0", "Return request")
	d.msg("cust", "C_RCV", "Returned goods")
	d.msg("T_CN", "cust", "Credit Note")

	p.store("DS_BIN", BIN, "sys", 7.3, 1)
	p.store("DS_SLE", SLE, "sys", 8.3, 1)
	p.store("DS_GL", GL, "sys", 9.4, 1)
	p.writes("S_SLE", "DS_SLE")
	p.writes("S_SLE", "DS_BIN")
	p.writes("S_GL", "DS_GL")
	p.note(
		"N_QI",
		"Returns skip Quality Inspection validation; check returned goods manually.",
		"sal",
		3,
		0.3,
		attach="T_CHK",
		width=200,
	)
	return d
