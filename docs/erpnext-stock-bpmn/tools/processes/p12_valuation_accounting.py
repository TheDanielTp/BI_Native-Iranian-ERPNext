from bpmn_dsl import Diagram

from ._common import BIN, ERP, GL, L_SYS, RIV, SCB, SLE


def build():
	d = Diagram(
		"P12",
		"Inventory Valuation, Reposting and Period Closing",
		purpose="Explain how every stock posting is valued, how the stock ledger is linked to the general ledger, how "
		"backdated postings and cancellations are re-valued later, and how stock periods are closed.",
		trigger="Any document that posts Stock Ledger Entries is submitted or cancelled; period end.",
		participants="ERPNext (posting engine and scheduler), Inventory control, Accounting.",
		completion="Stock Ledger and GL are consistent for all later transactions; closed periods are frozen.",
		scope="The valuation and accounting mechanics shared by P02-P11 and P13-P17. Document-specific accounts "
		"(SRBNB, COGS, Stock Adjustment, Difference account) are named in those diagrams.",
		explain="Left: valuation and posting of one stock ledger entry. Middle: the asynchronous Repost Item "
		"Valuation loop for backdated postings and cancellations. Right: period closing.",
		assumptions=[
			"Perpetual inventory: when Company > Enable Perpetual Inventory is off, only the Stock Ledger is "
			"maintained and no stock GL Entry is created.",
		],
		config=[
			"Valuation method: Item > Valuation Method, else Company > Valuation Method, else Stock Settings, "
			"else FIFO (Item can only change to Moving Average after transactions).",
			"Batch-wise valuation per Batch (Stock Settings > Do Not Use Batch-wise Valuation for Moving Average).",
			"Company > Enable Perpetual Inventory; Warehouse > Account (inventory account per warehouse); Company "
			"> Enable Item-wise Inventory Account.",
			"Stock Reposting Settings: item-based reposting, time slot, parallel reposting, notify role.",
			"Stock Settings > Stock Frozen Up To / Role Allowed to Create/Edit Back-dated Transactions.",
			"Accounts Settings > Book Stock Expense GL Entries (v16 optional memo pair).",
		],
		unverified=[
			"Exact ordering of Stock Closing Entry and Period Closing Voucher is not enforced; the freeze needs both.",
		],
		sources=[
			ERP + "stock/utils.py:359-368 (valuation method resolution)",
			ERP + "stock/stock_ledger.py:58-141, 954-978, 1561-1693 (freeze, valuation queues)",
			ERP + "controllers/stock_controller.py:320-347, 754-824, 1937-1961, 2313-2583 (GL, repost creation)",
			ERP + "stock/doctype/repost_item_valuation/repost_item_valuation.py:138-211, 291-460, 688-768",
			ERP + "stock/doctype/stock_closing_entry/stock_closing_entry.py:79-216",
		],
	)
	p = d.pool(
		"co",
		"Company (ERPNext)",
		[("whm", "Inventory control (Stock Manager)"), ("acc", "Accounting (Accounts Manager)"), L_SYS],
	)
	p.start("S0", "Stock document submitted or cancelled", "sys", 0, trigger="conditional")
	p.task(
		"S_METH",
		"Resolve valuation method (Item > Company > Stock Settings)",
		"sys",
		1,
		type="rule",
		source=ERP + "stock/utils.py:359-368",
	)
	p.gw("G_METH", "Valuation method?", "sys", 2)
	p.task("S_FIFO", "FIFO: consume oldest queue layers", "sys", 3, type="service", desc="Batch-wise valued batches use their own rate.")
	p.task("S_LIFO", "LIFO: consume newest queue layers", "sys", 3, row=1, type="service")
	p.task("S_MA", "Moving Average: recompute average rate", "sys", 3, row=2, type="service")
	p.gw("G_MM", "", "sys", 4)
	p.task(
		"S_SLE",
		"Write SLE (qty, rate, stock value difference); update Bin",
		"sys",
		5,
		type="service",
		doctype="Stock Ledger Entry, Bin",
		sle="actual qty, qty after transaction, incoming / outgoing rate, valuation rate, stock value difference; "
		"Bin.actual_qty, valuation_rate, stock_value",
	)
	p.gw("G_PERP", "Perpetual inventory enabled?", "sys", 6)
	p.task(
		"S_GL",
		"Post GL: warehouse inventory account vs contra account",
		"sys",
		7,
		type="service",
		doctype="GL Entry",
		gl="One pair per SLE: Dr/Cr warehouse account by stock value difference; contra = voucher account "
		"(SRBNB, COGS, Stock Adjustment, Difference, additional cost ...)",
	)
	p.gw("G_PM", "", "sys", 8, row=1)
	p.gw("G_FUT", "Backdated, cancelled or queue item repeated?", "sys", 9)
	p.end("E_POSTED", "Ledgers posted", "sys", 10, row=1)
	p.task(
		"S_RIV",
		"Create Repost Item Valuation (item-based)",
		"sys",
		10,
		type="service",
		doctype="Repost Item Valuation",
		status="-> Queued (duplicates -> Skipped)",
		desc="Always created on cancellation; on submit only if later SLEs exist or the queue condition applies. "
		"Blocked for dates in closed accounting / stock periods.",
	)
	p.gw("GM_W", "", "sys", 11)
	p.catch("C_TIMER", "Scheduler run within allowed time slot", "sys", 12, trigger="timer")
	p.task(
		"S_REPOST",
		"Repost later SLEs and regenerate their GL",
		"sys",
		13,
		type="service",
		doctype="Repost Item Valuation",
		status="Queued -> In Progress -> Completed / Failed",
		sle="Valuation of all later SLEs of the item-warehouse recalculated",
		gl="GL of affected vouchers regenerated",
	)
	p.gw("G_RES", "Repost result?", "sys", 14)
	p.end("E_REPOSTED", "Later transactions re-valued", "sys", 15)
	p.task(
		"T_INV",
		"Investigate failure (role notified) and fix data",
		"whm",
		15,
		exception=True,
		doctype="Repost Item Valuation",
		action="Read error log",
		config="Stock Reposting Settings > Notify Reposting Error to Role",
	)
	p.task("T_RESTART", "Restart reposting", "whm", 16, exception=True, doctype="Repost Item Valuation", action="Restart Reposting", status="Failed -> Queued")
	# period closing
	p.start("S_PE", "Period end", "acc", 17, trigger="timer")
	p.task(
		"T_CMP",
		"Compare stock value with account balances",
		"acc",
		18,
		doctype="Report: Stock and Account Value Comparison",
		optional="Recommended check",
	)
	p.task(
		"T_SCE",
		"Create and submit Stock Closing Entry (date range)",
		"acc",
		19,
		doctype="Stock Closing Entry",
		action="Create, Submit",
		status="Draft -> Queued",
	)
	p.task(
		"S_SCB",
		"Build Stock Closing Balance snapshots (background job)",
		"sys",
		20,
		type="service",
		doctype="Stock Closing Entry, Stock Closing Balance",
		status="Queued -> In Progress -> Completed / Failed",
	)
	p.task(
		"T_PCV",
		"Submit Period Closing Voucher",
		"acc",
		21,
		doctype="Period Closing Voucher",
		action="Create, Submit",
		module="Accounts",
	)
	p.end("E_CLOSED", "Stock postings up to the closing date frozen", "acc", 22)

	p.chain("S0", "S_METH", "G_METH")
	p.seq("G_METH", "S_FIFO", "FIFO", default=True)
	p.seq("G_METH", "S_LIFO", "LIFO")
	p.seq("G_METH", "S_MA", "Moving Average")
	for t in ("S_FIFO", "S_LIFO", "S_MA"):
		p.seq(t, "G_MM")
	p.chain("G_MM", "S_SLE", "G_PERP")
	p.seq("G_PERP", "S_GL", "Yes", default=True)
	p.seq("G_PERP", "G_PM", "No")
	p.seq("S_GL", "G_PM")
	p.seq("G_PM", "G_FUT")
	p.seq("G_FUT", "S_RIV", "Yes")
	p.seq("G_FUT", "E_POSTED", "No", default=True)
	p.chain("S_RIV", "GM_W", "C_TIMER", "S_REPOST", "G_RES")
	p.seq("G_RES", "E_REPOSTED", "Completed", default=True)
	p.seq("G_RES", "T_INV", "Failed")
	p.seq("T_INV", "T_RESTART")
	p.seq("T_RESTART", "GM_W", route="down")
	p.chain("S_PE", "T_CMP", "T_SCE", "S_SCB", "T_PCV", "E_CLOSED")

	p.store("DS_SLE", SLE, "sys", 5, 2)
	p.store("DS_BIN", BIN, "sys", 6, 2)
	p.store("DS_GL", GL, "sys", 7.3, 2)
	p.store("DS_RIV", RIV, "sys", 10, 2)
	p.store("DS_SCB", SCB, "sys", 20, 1.2)
	p.writes("S_SLE", "DS_SLE")
	p.writes("S_SLE", "DS_BIN")
	p.writes("S_GL", "DS_GL")
	p.writes("S_RIV", "DS_RIV")
	p.store("DS_SLE2", SLE, "sys", 13, 1.3)
	p.writes("S_REPOST", "DS_SLE2")
	p.writes("S_SCB", "DS_SCB")
	p.note(
		"N_FREEZE",
		"Postings on or before a date are frozen when a Period Closing Voucher exists and a Completed Stock "
		"Closing Entry covers it. 'Stock Frozen Up To' is an additional manual freeze.",
		"whm",
		20,
		0.2,
		attach="E_CLOSED",
		width=260,
	)
	p.note(
		"N_PERP",
		"Without perpetual inventory only the Stock Ledger is kept; no stock GL Entry is posted.",
		"acc",
		6.5,
		0.2,
		attach="G_PERP",
		width=210,
	)
	return d
