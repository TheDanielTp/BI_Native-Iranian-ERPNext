from bpmn_dsl import Diagram

from ._common import ERP, GL, L_ACC, L_SYS, PERPETUAL, RIV, SLE


def build():
	d = Diagram(
		"P05",
		"Landed Cost Allocation",
		purpose="Add freight, customs duty, insurance and similar charges to the valuation of goods already received, "
		"so that inventory and cost of goods sold carry the full landed cost.",
		trigger="A freight / customs / service invoice arrives, or landed charges are known, after the receipt was "
		"submitted.",
		participants="Service vendor (external), Accounting, ERPNext.",
		completion="Landed Cost Voucher submitted; receipt rows re-valued; later transactions reposted.",
		scope="Landed Cost Voucher against Purchase Receipt, Purchase Invoice with Update Stock, Stock Entry (finished "
		"rows) or Subcontracting Receipt. Charges entered as 'Valuation' taxes on the receipt itself are part of P02.",
		explain="The voucher does not create a new receipt: it rewrites the valuation of the selected receipt rows, "
		"rebuilds that receipt's own stock and GL entries immediately, and queues a repost only for later "
		"transactions of the same items.",
		assumptions=["Perpetual inventory is enabled (the voucher is meaningless for GL otherwise)."],
		config=["Landed Cost Voucher > Distribute Charges Based On (Qty / Amount / Distribute Manually)."],
		unverified=[
			"The v16 'Vendor Invoices' table records claimed amounts on the service invoices; no check that it "
			"equals the distributed charges was found, and it posts no GL of its own.",
		],
		sources=[
			ERP + "stock/doctype/landed_cost_voucher/landed_cost_voucher.py:92-158, 289-388, 492-516",
			ERP + "controllers/stock_controller.py:1236-1276 (landed cost GL)",
		],
	)
	d.blackbox("ven", "Freight / customs / service vendor")
	p = d.pool("co", "Company (ERPNext)", [L_ACC, L_SYS])
	p.start("S0", "Landed charges become known", "acc", 0, trigger="message")
	p.task(
		"T_PI",
		"Book service invoice (non-stock items, no Update Stock)",
		"acc",
		1,
		doctype="Purchase Invoice",
		action="Create, Submit",
		gl="Dr expense / service account, Cr Creditors",
		optional="Charges may also be entered directly on the voucher",
		module="Accounts",
	)
	p.task(
		"T_LCV",
		"Create Landed Cost Voucher (receipts, charges, basis)",
		"acc",
		2,
		doctype="Landed Cost Voucher",
		action="Create, Get Items From Receipts, add Taxes and Charges (expense account per charge), Save",
		desc="Receipt types: Purchase Receipt, Purchase Invoice (Update Stock), Stock Entry, Subcontracting Receipt. "
		"v16: link the vendor invoices in 'Vendor Invoices'.",
	)
	p.task(
		"S_VAL",
		"Validate receipts, company, distribution, draft assets",
		"sys",
		5,
		type="rule",
		doctype="Landed Cost Voucher",
		action="validate / before_submit",
		source=ERP + "stock/doctype/landed_cost_voucher/landed_cost_voucher.py:121-158, 352-388",
	)
	p.boundary("B_VAL", "Validation error", "S_VAL", trigger="error", side="top", offset=0.85, exception=True)
	p.task("T_FIX", "Correct charges or receipt selection", "acc", 6, row=1, exception=True, doctype="Landed Cost Voucher", action="Edit draft")
	p.gw("G_M", "", "acc", 3)
	p.task("T_SUB", "Submit Landed Cost Voucher", "acc", 4, doctype="Landed Cost Voucher", action="Submit")
	p.task(
		"S_UPD",
		"Write landed cost and new valuation rate on receipt rows",
		"sys",
		6,
		type="service",
		doctype="Purchase Receipt / Purchase Invoice / Stock Entry / Subcontracting Receipt",
		action="update_landed_cost_voucher_amount, valuation rate recalculation",
		desc="Also updates purchase rate on serial numbers (Purchase Receipt / Invoice) and the vendor invoices' "
		"claimed amount.",
	)
	p.task(
		"S_REPOST",
		"Rebuild the receipt's SLE and GL immediately with the new rate",
		"sys",
		7,
		type="service",
		action="docstatus 2 -> 1 internally: update_stock_ledger(via_landed_cost_voucher) + make_gl_entries",
		sle="Receipt SLEs re-written with the higher incoming rate",
		gl="Dr Stock In Hand, Cr the voucher's charge (expense) accounts",
		config=PERPETUAL,
		source=ERP + "stock/doctype/landed_cost_voucher/landed_cost_voucher.py:307-350",
	)
	p.gw("G_FUT", "Later transactions for these items exist?", "sys", 8)
	p.task(
		"S_RIV",
		"Queue Repost Item Valuation (P12)",
		"sys",
		9,
		row=1,
		type="service",
		doctype="Repost Item Valuation",
		status="-> Queued",
		desc="Re-values issues and deliveries made after the receipt (COGS / consumption).",
	)
	p.gw("G_J", "", "sys", 10)
	p.end("E_DONE", "Inventory carries the landed cost", "sys", 11)

	p.chain("S0", "T_PI", "T_LCV", "G_M")
	p.seq("G_M", "T_SUB")
	p.chain("T_SUB", "S_VAL")
	p.seq("S_VAL", "S_UPD")
	p.seq("B_VAL", "T_FIX")
	p.seq("T_FIX", "G_M", route="up")
	p.chain("S_UPD", "S_REPOST", "G_FUT")
	p.seq("G_FUT", "S_RIV", "Yes")
	p.seq("G_FUT", "G_J", "No", default=True)
	p.seq("S_RIV", "G_J")
	p.seq("G_J", "E_DONE")
	d.msg("ven", "S0", "Freight / duty invoice")

	p.store("DS_SLE", SLE, "sys", 6.5, 1.4)
	p.store("DS_GL", GL, "sys", 7.5, 1.6)
	p.store("DS_RIV", RIV, "sys", 10, 1.6)
	p.writes("S_REPOST", "DS_SLE")
	p.writes("S_REPOST", "DS_GL")
	p.writes("S_RIV", "DS_RIV")
	return d
