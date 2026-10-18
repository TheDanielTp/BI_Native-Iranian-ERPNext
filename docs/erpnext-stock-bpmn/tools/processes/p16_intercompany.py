from bpmn_dsl import Diagram

from ._common import ERP, GL, PERPETUAL, SLE


def build():
	d = Diagram(
		"P16",
		"Internal and Inter-company Stock Transfer",
		purpose="Move stock between two companies of the group, or between branches of one company that are set up "
		"as internal customer / supplier, using Delivery Note and Purchase Receipt so that each side keeps its own "
		"documents.",
		trigger="A sister company or branch needs stock held by another one.",
		participants="Receiving company / branch, supplying company / branch (both in ERPNext).",
		completion="Delivery Note and Purchase Receipt submitted; invoices exchanged where required.",
		scope="Internal Customer / Internal Supplier transactions. 'Internal transfer' in ERPNext means the internal "
		"party represents the same company (valuation-rate transfer, no profit); a party representing a different "
		"company is a normal sale / purchase between the two companies. Simple warehouse moves inside one company "
		"use Stock Entry (P06).",
		explain="Two expanded pools, one per company / branch, linked by message flows. Gateways ask whether the two "
		"sides are different companies, because that switches valuation and accounts.",
		assumptions=[
			"Customer 'Is Internal Customer' + 'Represents Company' and Supplier 'Is Internal Supplier' are set up "
			"(only one internal customer per represented company).",
			"Both companies use the same currency (validated for inter-company invoices).",
			"Perpetual inventory is enabled.",
		],
		config=[
			"Company > Default In-Transit Warehouse (defaulted on the form for same-company transfers).",
			"Stock Settings > Allow Internal Transfers at Arm's Length Price.",
			"Company > Unrealized Profit / Loss Account (taxes on internal invoices).",
		],
		unverified=[
			"In-transit defaulting is client-side only; the server does not enforce a transit warehouse.",
			"For different companies the receiving rate follows the order / invoice price (internal-transfer rate "
			"logic applies only to the same company).",
		],
		sources=[
			ERP + "controllers/accounts_controller.py:2900-2915 (is_internal_transfer)",
			ERP + "controllers/selling_controller.py:624-750, 876-887 (target warehouse, rates)",
			ERP + "controllers/buying_controller.py:636-684, 828-852",
			ERP + "stock/doctype/delivery_note/delivery_note.py:1171-1345 (make_inter_company_purchase_receipt)",
			ERP + "stock/doctype/purchase_receipt/purchase_receipt.py:523-541",
			ERP + "accounts/doctype/sales_invoice/sales_invoice.py:1673-1764, 2562-2659",
		],
	)
	r = d.pool(
		"rcv",
		"Receiving company / branch (ERPNext)",
		[
			("pur", "Purchasing (Purchase User)"),
			("wh", "Warehouse (Stock User)"),
			("acc", "Accounting (Accounts User)"),
			("sys", "ERPNext (automatic system actions)"),
		],
		process_name="Receive internal transfer",
	)
	s = d.pool(
		"snd",
		"Supplying company / branch (ERPNext)",
		[
			("sal", "Sales (Sales User)"),
			("wh", "Warehouse (Stock User)"),
			("acc", "Accounting (Accounts User)"),
			("sys", "ERPNext (automatic system actions)"),
		],
		process_name="Supply internal transfer",
	)
	# ---------------- receiving side
	r.start("R_S", "Stock needed from sister company", "pur", 0)
	r.task(
		"R_PO",
		"Create and submit Purchase Order to internal supplier",
		"pur",
		2,
		row=1,
		doctype="Purchase Order",
		action="Create, Submit",
		optional="A Purchase Order is optional for internal transfers",
		module="Buying",
	)
	r.gw("R_G0", "Order with a Purchase Order?", "pur", 1)
	r.gw("R_GM0", "", "pur", 3)
	r.catch("R_C", "Goods arrive", "wh", 7, trigger="message")
	r.task(
		"R_PR",
		"Create Purchase Receipt from the Delivery Note",
		"wh",
		8,
		doctype="Purchase Receipt",
		action="Delivery Note > Create > Inter Company / Internal Purchase Receipt (make_inter_company_purchase_receipt); Submit",
		desc="DN target warehouse becomes PR From Warehouse; rate = DN incoming rate for same-company transfers.",
	)
	r.task(
		"R_SLE",
		"Post SLE: out of transit (same company), into warehouse",
		"sys",
		9,
		type="service",
		doctype="Purchase Receipt",
		sle="Same company: out of From Warehouse (transit) and into target at the sender's incoming rate. "
		"Different company: normal inward SLE at the purchase rate.",
	)
	r.task(
		"R_GL",
		"Post GL: Dr stock, Cr transit account or SRBNB",
		"sys",
		10,
		type="service",
		doctype="GL Entry",
		gl="Same company: Dr target warehouse account, Cr From Warehouse (transit) account. Different company: "
		"Dr stock, Cr Stock Received But Not Billed.",
		config=PERPETUAL,
	)
	r.gw("R_G", "Purchase Invoice needed?", "acc", 11)
	r.task(
		"R_PI",
		"Submit Purchase Invoice from the internal Sales Invoice",
		"acc",
		12,
		row=1,
		doctype="Purchase Invoice",
		action="Sales Invoice > Create > Inter Company Purchase Invoice (make_inter_company_purchase_invoice); Submit",
		gl="Different company: Dr SRBNB, Cr Creditors. Same company: no Creditors / expense; taxes to Unrealized "
		"Profit / Loss.",
		module="Accounts",
	)
	r.gw("R_GM", "", "acc", 13)
	r.end("R_E", "Stock received", "acc", 14)
	r.chain("R_S", "R_G0")
	r.seq("R_G0", "R_PO", "Yes")
	r.seq("R_G0", "R_GM0", "No (informal request)", default=True)
	r.seq("R_PO", "R_GM0")
	r.seq("R_GM0", "R_C", route="hfirst")
	r.chain("R_C", "R_PR", "R_SLE", "R_GL", "R_G")
	r.seq("R_G", "R_PI", "Yes (always for a different company)")
	r.seq("R_G", "R_GM", "No", default=True)
	r.seq("R_PI", "R_GM")
	r.seq("R_GM", "R_E")
	# ---------------- supplying side
	s.start("S_S", "Internal order / transfer request received", "sal", 2, trigger="message")
	s.gw("S_G", "Sales Order used?", "sal", 3)
	s.task(
		"S_SO",
		"Create and submit Sales Order to internal customer",
		"sal",
		4,
		row=1,
		doctype="Sales Order",
		action="Purchase Order > Create > Inter Company Sales Order (make_inter_company_sales_order), Submit",
		optional="Sales Order is optional",
		module="Selling",
	)
	s.gw("S_GM", "", "sal", 5)
	s.task(
		"S_DN",
		"Submit Delivery Note to internal customer",
		"wh",
		6,
		doctype="Delivery Note",
		action="Create (from Sales Order or blank), set Target Warehouse (same company, e.g. transit), Submit",
		desc="Rate forced to valuation rate for same-company transfers unless arm's-length pricing is allowed.",
	)
	s.task(
		"S_SLE",
		"Post SLE: out of source (and into target warehouse)",
		"sys",
		7,
		type="service",
		doctype="Delivery Note",
		sle="Outward SLE; with a Target Warehouse (same company) a second inward SLE into it at the outgoing rate",
	)
	s.task(
		"S_GL",
		"Post GL: Dr target / COGS, Cr source stock",
		"sys",
		8,
		type="service",
		doctype="GL Entry",
		gl="Same company with target warehouse: Dr target (transit) account, Cr source account. Different "
		"company: Dr COGS, Cr stock.",
		config=PERPETUAL,
	)
	s.gw("S_G2", "Invoice the transfer?", "acc", 9)
	s.task(
		"S_SI",
		"Create and submit Sales Invoice to internal customer",
		"acc",
		10,
		row=1,
		doctype="Sales Invoice",
		action="Delivery Note > Create > Sales Invoice, Submit",
		gl="Different company: Dr Debtors, Cr Income. Same company: no Debtors / Income; taxes to Unrealized "
		"Profit / Loss.",
		module="Accounts",
	)
	s.gw("S_GM2", "", "acc", 11)
	s.end("S_E", "Goods shipped and documented", "acc", 12)
	s.chain("S_S", "S_G")
	s.seq("S_G", "S_SO", "Yes")
	s.seq("S_G", "S_GM", "No", default=True)
	s.seq("S_SO", "S_GM")
	s.chain("S_GM", "S_DN", "S_SLE", "S_GL", "S_G2")
	s.seq("S_G2", "S_SI", "Yes (always for a different company)")
	s.seq("S_G2", "S_GM2", "No", default=True)
	s.seq("S_SI", "S_GM2")
	s.seq("S_GM2", "S_E")

	d.msg("R_PO", "S_S", "Internal order")
	d.msg("S_DN", "R_C", "Goods + Delivery Note")
	d.msg("S_SI", "R_PI", "Internal Sales Invoice")

	r.store("R_DS_SLE", SLE, "sys", 9, 1.3)
	r.store("R_DS_GL", GL, "sys", 10.3, 1.3)
	r.writes("R_SLE", "R_DS_SLE")
	r.writes("R_GL", "R_DS_GL")
	s.store("S_DS_SLE", SLE, "sys", 7, 1.3)
	s.store("S_DS_GL", GL, "sys", 8.3, 1.3)
	s.writes("S_SLE", "S_DS_SLE")
	s.writes("S_GL", "S_DS_GL")
	return d
