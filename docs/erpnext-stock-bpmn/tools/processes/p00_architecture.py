from bpmn_dsl import Diagram

from ._common import ERP, GL, SLE

TITLES = {
	"P01": "P01 Material Request and Replenishment",
	"P02": "P02 Procure to Receive",
	"P03": "P03 Incoming Quality Inspection",
	"P04": "P04 Purchase Return",
	"P05": "P05 Landed Cost Allocation",
	"P06": "P06 Internal Material Transfer",
	"P07": "P07 Issue, Receipt, Repack",
	"P08": "P08 Order to Delivery",
	"P09": "P09 Sales Return",
	"P10": "P10 Count and Reconciliation",
	"P11": "P11 Batch, Serial and Expiry",
	"P12": "P12 Valuation, Reposting, Closing",
	"P13": "P13 Manufacturing Material Flow",
	"P14": "P14 Subcontracting",
	"P15": "P15 Subcontracting Inward",
	"P16": "P16 Internal / Inter-company Transfer",
	"P17": "P17 Cancellation and Correction",
}


def build():
	d = Diagram(
		"P00",
		"Stock Process Architecture",
		purpose="Show how the 17 stock processes are triggered and hand over to each other, so that each detailed "
		"diagram can be read in context.",
		trigger="Seven independent triggers: replenishment need, customer order, job-work order, sister-company need, "
		"count date / go-live, any stock posting, and a posting error.",
		participants="All departments of one company running ERPNext (lanes group the processes by owning function).",
		completion="Each trigger ends when its chain of processes ends.",
		scope="Landscape level only: every activity is a call activity that refers to the process of the same code "
		"(calledElement = Process_Pxx_co). Sequence flows here mean 'hands over to / may lead to', not a single "
		"executable instance.",
		explain="Inclusive gateways mark points where one or several follow-up processes may run. P03 is shown with "
		"its own trigger (a draft receipt that needs inspection, raised inside P02 / P14) and P11 under 'Any stock "
		"posting', because both run inside other processes rather than after them.",
		assumptions=["One ERPNext company per pool; inter-company detail is in P16."],
		config=[],
		unverified=[],
		sources=[ERP + "(see the individual process diagrams)"],
	)
	p = d.pool(
		"co",
		"Company (ERPNext Stock and related modules)",
		[
			("dem", "Demand and requisition"),
			("pro", "Procurement and supplier side"),
			("whs", "Warehouse and inventory control"),
			("mfg", "Production and subcontracting"),
			("sal", "Sales and customer side"),
			("acc", "Valuation and accounting"),
		],
	)

	def ca(cid, code, lane, col, row=0):
		p.task(cid, TITLES[code], lane, col, row=row, type="call", calls=f"Process_{code}_co", desc=f"See {code}.")
		return cid

	# chain A: replenishment
	p.start("S_A", "Replenishment need", "dem", 0, trigger="conditional")
	ca("C01", "P01", "dem", 1)
	p.gw("G_A", "Fulfilment route(s) by request type", "dem", 2, type="or")
	ca("C02", "P02", "pro", 3)
	p.gw("G_PR", "Follow-up after receipt?", "pro", 4, type="or")
	ca("C04", "P04", "pro", 5, 1)
	ca("C05", "P05", "pro", 5, 2)
	p.gw("G_PRJ", "", "pro", 6, type="or")
	ca("C06", "P06", "whs", 3)
	ca("C07", "P07", "whs", 3, 1)
	ca("C13", "P13", "mfg", 3)
	ca("C14", "P14", "mfg", 3, 1)
	p.gw("G_J", "", "whs", 7, type="or")
	p.end("E_A", "Material available or consumed", "whs", 8)
	p.chain("S_A", "C01", "G_A")
	for t in ("C02", "C06", "C07", "C13", "C14"):
		p.seq("G_A", t, {"C02": "Purchase", "C06": "Transfer", "C07": "Issue / customer provided", "C13": "Manufacture", "C14": "Subcontracting"}[t], default=(t == "C02"))
	p.seq("C02", "G_PR")
	p.seq("G_PR", "C04", "Return to supplier")
	p.seq("G_PR", "C05", "Landed charges")
	p.seq("G_PR", "G_PRJ", "None", default=True)
	p.seq("C04", "G_PRJ")
	p.seq("C05", "G_PRJ")
	p.seq("G_PRJ", "G_J")
	for t in ("C06", "C07", "C13", "C14"):
		p.seq(t, "G_J")
	p.seq("G_J", "E_A")
	# chain B: customer order
	p.start("S_B", "Customer order", "sal", 0, trigger="message")
	ca("C08", "P08", "sal", 1)
	p.gw("G_B", "Customer returns goods?", "sal", 2)
	ca("C09", "P09", "sal", 3, 1)
	p.gw("G_BJ", "", "sal", 4)
	p.end("E_B", "Order fulfilled", "sal", 5)
	p.chain("S_B", "C08", "G_B")
	p.seq("G_B", "G_BJ", "No", default=True)
	p.seq("G_B", "C09", "Yes")
	p.seq("C09", "G_BJ")
	p.seq("G_BJ", "E_B")
	# other triggers
	p.start("S_C", "Job-work order from customer", "sal", 0, row=2, trigger="message")
	ca("C15", "P15", "sal", 1, 2)
	p.end("E_C", "Job work delivered", "sal", 2, row=2)
	p.chain("S_C", "C15", "E_C")
	p.start("S_D", "Sister company needs stock", "sal", 0, row=3, trigger="conditional")
	ca("C16", "P16", "sal", 1, 3)
	p.end("E_D", "Stock transferred", "sal", 2, row=3)
	p.chain("S_D", "C16", "E_D")
	p.start("S_E", "Count date or go-live", "whs", 9, trigger="timer")
	ca("C10", "P10", "whs", 10)
	p.end("E_E", "Book stock = physical stock", "whs", 11)
	p.chain("S_E", "C10", "E_E")
	p.start("S_F", "Any stock posting submitted or cancelled", "acc", 0, trigger="conditional")
	p.gw("G_F", "Batch / serial item?", "acc", 1)
	ca("C11", "P11", "acc", 2, 1)
	p.gw("G_FJ", "", "acc", 3)
	ca("C12", "P12", "acc", 4)
	p.end("E_F", "Stock and GL consistent", "acc", 5)
	p.chain("S_F", "G_F")
	p.seq("G_F", "C11", "Yes")
	p.seq("G_F", "G_FJ", "No", default=True)
	p.seq("C11", "G_FJ")
	p.chain("G_FJ", "C12", "E_F")
	p.start("S_G", "Posting error found", "acc", 0, row=2, trigger="signal")
	ca("C17", "P17", "acc", 1, 2)
	p.end("E_G", "Error corrected", "acc", 2, row=2)
	p.chain("S_G", "C17", "E_G")

	p.store("DS_SLE", SLE, "acc", 6, 0.6)
	p.store("DS_GL", GL, "acc", 7.2, 0.6)
	p.writes("C12", "DS_SLE")
	p.writes("C12", "DS_GL")
	p.start("S_H", "Draft receipt with item requiring inspection (inside P02 / P14)", "pro", 8, trigger="conditional")
	ca("C03", "P03", "pro", 9)
	p.end("E_H", "Receipt ready to submit", "pro", 10)
	p.chain("S_H", "C03", "E_H")
	p.note(
		"N_ALL",
		"Every process that moves stock posts through P12: Stock Ledger Entries always, GL Entries with "
		"perpetual inventory.",
		"acc",
		9,
		0.3,
		attach="C12",
		width=260,
	)
	return d
