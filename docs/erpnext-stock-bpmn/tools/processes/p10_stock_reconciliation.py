from bpmn_dsl import Diagram

from ._common import ERP, GL, L_SYS, PERPETUAL, RIV, SLE


def build():
	d = Diagram(
		"P10",
		"Physical Count, Stock Reconciliation and Opening Stock",
		purpose="Align system quantities and values with the physical count (or load opening balances at go-live) and "
		"book the difference to the Stock Adjustment (or Temporary Opening) account.",
		trigger="A scheduled cycle / annual count date, a discovered discrepancy, or go-live with opening balances.",
		participants="Inventory control (Stock Manager), counting team, Accounting, ERPNext.",
		completion="Stock Reconciliation submitted, quantities and valuation set, GL difference posted and later "
		"transactions reposted; or no difference found.",
		scope="Stock Reconciliation with purpose Stock Reconciliation or Opening Stock. Value-only corrections of "
		"receipts use P05; posting errors in documents use P17.",
		explain="The reconciliation sets an absolute quantity and rate per item / warehouse (and batch / serial); "
		"ERPNext computes the difference itself. A backdated reconciliation is followed by a valuation repost.",
		assumptions=[
			"Only the Stock Manager role can create Stock Reconciliation (standard permissions).",
			"Movement freeze during the count is organisational; ERPNext offers 'Stock Frozen Up To' as a tool.",
		],
		config=[
			"Stock Reconciliation > Difference Account (default Company Stock Adjustment Account; Opening Stock "
			"defaults to a Temporary account and forbids Profit and Loss accounts).",
			"Stock Settings > Stock Frozen Up To / Role Allowed to Edit Frozen Stock.",
			"Stock Settings > Use Serial / Batch Fields; reconciliation of all serials / batches.",
			"More than 100 rows are submitted and cancelled in a background job.",
		],
		unverified=[
			"GL entries of an Opening Stock reconciliation are not flagged 'Is Opening' (the doctype has no "
			"is_opening field).",
		],
		sources=[
			ERP + "stock/doctype/stock_reconciliation/stock_reconciliation.py:60-196, 487-586, 758-1056, 1109-1129, 1409-1418",
			ERP + "stock/stock_ledger.py:2104-2240 (absolute balance, next reconciliation)",
		],
	)
	p = d.pool(
		"co",
		"Company (ERPNext)",
		[
			("whm", "Inventory control (Stock Manager)"),
			("cnt", "Counting team (Stock User)"),
			("acc", "Accounting (Accounts Manager)"),
			L_SYS,
		],
	)
	p.start("S_CNT", "Count date reached or discrepancy found", "whm", 0, trigger="timer")
	p.start("S_OPEN", "Go-live: opening balances to load", "whm", 0, row=1, trigger="conditional")
	p.task(
		"T_PREP",
		"Prepare count: scope, cut-off, stop movements",
		"whm",
		1,
		doctype="Stock Settings (optional)",
		action="Optionally set Stock Frozen Up To; plan warehouses / items",
		optional="Freeze is optional",
	)
	p.task("T_COUNT", "Count goods (qty per item, batch, serial)", "cnt", 2, type="manual")
	p.task(
		"T_ENTER",
		"Create Stock Reconciliation (purpose Stock Reconciliation)",
		"whm",
		3,
		doctype="Stock Reconciliation",
		action="Create, 'Fetch Items from Warehouse', enter counted qty / rate, Save",
		status="-> Draft",
		desc="Difference Account defaults to the Company Stock Adjustment Account.",
	)
	p.task(
		"T_OPEN",
		"Create Stock Reconciliation (purpose Opening Stock)",
		"whm",
		3,
		row=1,
		doctype="Stock Reconciliation",
		action="Create, enter qty, valuation rate, batch / serial, Save",
		status="-> Draft",
		desc="Difference Account defaults to a Temporary (Opening) account; Profit and Loss accounts are rejected.",
	)
	p.task(
		"S_DIFF",
		"Compute current qty / value and difference per row",
		"sys",
		4,
		type="service",
		doctype="Stock Reconciliation",
		action="validate",
		desc="Rows without change are removed; if nothing changed, saving fails ('None of the items have any change').",
		source=ERP + "stock/doctype/stock_reconciliation/stock_reconciliation.py:487-586, 1003-1011",
	)
	p.gw("G_DIFF", "Any difference?", "sys", 5)
	p.end("E_NODIFF", "No adjustment needed", "sys", 6, row=1)
	p.task(
		"T_REVIEW",
		"Review differences and approve the adjustment",
		"acc",
		6,
		optional="Organisational review; not enforced by ERPNext",
	)
	p.gw("G_M", "", "whm", 7)
	p.task(
		"T_SUB",
		"Submit Stock Reconciliation",
		"whm",
		8,
		doctype="Stock Reconciliation",
		action="Submit",
		status="docstatus 0 -> 1",
	)
	p.task(
		"S_VAL",
		"Validate rates, serial / batch bundles, reservations",
		"sys",
		9,
		type="rule",
		doctype="Stock Reconciliation",
		desc="Valuation rate required unless zero rate allowed; serial/batch need bundles; future reconciliations of "
		"serial/batch items block backdated entries.",
	)
	p.boundary("B_VAL", "Validation error", "S_VAL", trigger="error", side="top", offset=0.85, exception=True)
	p.task("T_FIX", "Correct rows", "whm", 10, row=1, exception=True, doctype="Stock Reconciliation", action="Edit draft")
	p.task(
		"S_SLE",
		"Post SLE that sets the absolute qty and rate",
		"sys",
		10,
		type="service",
		doctype="Stock Reconciliation",
		sle="SLE with qty_after_transaction = counted qty; serial/batch: outward bundle of current stock + new "
		"inward bundle; Bin updated",
		source=ERP + "stock/doctype/stock_reconciliation/stock_reconciliation.py:758-858",
	)
	p.task(
		"S_GL",
		"Post GL: stock value difference vs Difference Account",
		"sys",
		11,
		type="service",
		doctype="GL Entry",
		gl="Dr/Cr warehouse inventory account vs Stock Adjustment (count) or Temporary Opening (opening)",
		config=PERPETUAL,
	)
	p.gw("G_BACK", "Later transactions exist (backdated)?", "sys", 12)
	p.task(
		"S_RIV",
		"Queue Repost Item Valuation (P12)",
		"sys",
		13,
		row=1,
		type="service",
		doctype="Repost Item Valuation",
		status="-> Queued",
		desc="Quantities after the date shift until the next reconciliation; values are reposted.",
	)
	p.gw("G_J", "", "sys", 14)
	p.end("E_DONE", "Book stock equals physical stock", "sys", 15)

	p.chain("S_CNT", "T_PREP", "T_COUNT", "T_ENTER", "S_DIFF")
	p.seq("S_OPEN", "T_OPEN")
	p.seq("T_OPEN", "G_M", route="hfirst")
	p.seq("S_DIFF", "G_DIFF")
	p.seq("G_DIFF", "T_REVIEW", "Yes", default=True)
	p.seq("G_DIFF", "E_NODIFF", "No")
	p.seq("T_REVIEW", "G_M")
	p.chain("G_M", "T_SUB", "S_VAL", "S_SLE", "S_GL", "G_BACK")
	p.seq("B_VAL", "T_FIX")
	p.seq("T_FIX", "G_M", route="up")
	p.seq("G_BACK", "S_RIV", "Yes")
	p.seq("G_BACK", "G_J", "No", default=True)
	p.seq("S_RIV", "G_J")
	p.seq("G_J", "E_DONE")

	p.store("DS_SLE", SLE, "sys", 10, 1.4)
	p.store("DS_GL", GL, "sys", 11.3, 1.4)
	p.store("DS_RIV", RIV, "sys", 14, 1.4)
	p.writes("S_SLE", "DS_SLE")
	p.writes("S_GL", "DS_GL")
	p.writes("S_RIV", "DS_RIV")
	p.doc("D_SR", "Stock Reconciliation [Submitted]", "whm", 8, 1)
	p.writes("T_SUB", "D_SR")
	return d
