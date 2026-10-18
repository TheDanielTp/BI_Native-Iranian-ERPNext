"""Shared names so every diagram uses the same wording for lanes, ledgers and source paths."""

ERP = "apps/erpnext/erpnext/"  # prefix for source references (ERPNext v16.32.3)

# lane labels: department (typical ERPNext role)
L_SYS = ("sys", "ERPNext (automatic system actions)")
L_WH = ("wh", "Warehouse (Stock User)")
L_WHM = ("whm", "Inventory control (Stock Manager)")
L_PUR = ("pur", "Purchasing (Purchase User)")
L_QC = ("qc", "Quality Control (Quality Inspection user)")
L_SAL = ("sal", "Sales (Sales User)")
L_ACC = ("acc", "Accounting (Accounts User)")
L_MFG = ("mfg", "Production (Manufacturing User)")
L_PLAN = ("plan", "Planning (Manufacturing / Stock Manager)")
L_REQ = ("req", "Requesting department (any user with Material Request access)")
L_LOG = ("log", "Logistics / Dispatch (Stock User)")

# data store names (persistent records)
SLE = "Stock Ledger Entry"
BIN = "Bin (warehouse quantities)"
GL = "GL Entry (General Ledger)"
SBB = "Serial and Batch Bundle"
RIV = "Repost Item Valuation queue"
SRE = "Stock Reservation Entry"
SCB = "Stock Closing Balance"

PERPETUAL = "Only when Company > Enable Perpetual Inventory is on; otherwise no GL Entry is made"


def ledger_stores(p, col_sle, col_gl, col_bin=None, row=1, lane="sys", prefix=""):
	"""Place the common ledger data stores in the system lane and return their ids."""
	ids = {}
	ids["sle"] = p.store(f"{prefix}DS_SLE", SLE, lane, col_sle, row, store=SLE)
	if col_bin is not None:
		ids["bin"] = p.store(f"{prefix}DS_BIN", BIN, lane, col_bin, row, store=BIN)
	if col_gl is not None:
		ids["gl"] = p.store(f"{prefix}DS_GL", GL, lane, col_gl, row, store=GL)
	return ids
