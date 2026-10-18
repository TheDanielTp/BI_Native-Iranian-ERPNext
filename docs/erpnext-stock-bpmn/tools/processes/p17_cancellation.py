from bpmn_dsl import Diagram

from ._common import ERP, GL, L_SYS, RIV, SLE


def build():
	d = Diagram(
		"P17",
		"Cancellation, Amendment and Correction of Stock Transactions",
		purpose="Choose the right correction for a wrong stock transaction and, where the document itself is wrong, "
		"cancel it so that ERPNext reverses its stock and accounting effects, then re-issue it by amendment.",
		trigger="An error is found in a submitted stock document (wrong item, qty, warehouse, rate, date, party).",
		participants="Document owner (Stock / Purchase / Sales / Accounts user), Stock Manager or authorised role, "
		"ERPNext.",
		completion="Wrong effects reversed and, if needed, a corrected amended document submitted; or the issue "
		"corrected by a value / quantity adjustment or by closing the open quantity.",
		scope="Applies to every submittable stock document (Purchase Receipt, Delivery Note, Stock Entry, Stock "
		"Reconciliation, Subcontracting Receipt, invoices with Update Stock, ...). Ledger entries are never "
		"deleted or edited directly.",
		explain="The first gateway prevents unnecessary cancellations: cost-only errors go to P05, count differences "
		"to P10, and unwanted open quantities are closed instead of cancelled.",
		assumptions=[
			"Amendment naming (<name>-1) and the Cancel -> Amend flow are standard Frappe framework behaviour.",
		],
		config=[
			"Stock Settings > Stock Frozen Up To / Role Allowed to Edit Frozen Stock; Role Allowed to Create/Edit "
			"Back-dated Transactions.",
			"Accounts: Accounting Period, Period Closing Voucher, Accounts Frozen Till Date; Stock Closing Entry.",
		],
		unverified=[
			"Frappe's generic linked-document check on cancel was not inspected in Frappe core.",
			"Accounts Settings 'immutable ledger' changes how GL reversals are dated; not traced in detail.",
		],
		sources=[
			ERP + "stock/stock_ledger.py:98-225, 2243-2285 (cancel, reversal, negative stock)",
			ERP + "controllers/stock_controller.py:320-322, 1101-1191, 1536-1544, 1937-1961",
			ERP + "accounts/general_ledger.py:683-772 (make_reverse_gl_entries)",
			ERP + "stock/serial_batch_bundle.py:41-55, 343-420, 487-497",
		],
	)
	p = d.pool(
		"co",
		"Company (ERPNext)",
		[
			("own", "Document owner (Stock / Purchase / Sales / Accounts User)"),
			("whm", "Stock Manager / authorised role"),
			L_SYS,
		],
	)
	p.start("S0", "Error found in a submitted stock document", "own", 0, row=3)
	p.gw("G_KIND", "What must be corrected?", "own", 1, row=3, label="below")
	p.task(
		"CA_LCV",
		"Adjust receipt value only (P05)",
		"own",
		2,
		type="call",
		calls="Process_P05_co",
		doctype="Landed Cost Voucher / Purchase Invoice rate difference",
	)
	p.end("E_V", "Value corrected", "own", 3)
	p.task(
		"CA_REC",
		"Reconcile quantity (P10)",
		"own",
		2,
		row=1,
		type="call",
		calls="Process_P10_co",
		doctype="Stock Reconciliation",
	)
	p.end("E_Q", "Quantity corrected", "own", 3, row=1)
	p.task(
		"T_CLOSE",
		"Close / stop the open order or request",
		"own",
		2,
		row=2,
		doctype="Purchase Order, Sales Order, Material Request, Work Order, Purchase Receipt, Delivery Note",
		action="Status > Close / Stop",
		status="-> Closed / Stopped",
		sle="No SLE change; open quantities (ordered, reserved, planned, indented) released",
	)
	p.end("E_C", "Open quantity released", "own", 3, row=2)
	p.task(
		"T_DEP",
		"Cancel dependent later documents first",
		"own",
		2,
		row=3,
		doctype="Sales / Purchase Invoice, return documents, Landed Cost Voucher, ...",
		action="Cancel",
		desc="Packing Slips of a Delivery Note are cancelled automatically.",
	)
	p.gw("GM", "", "own", 3, row=3)
	p.task(
		"T_CANCEL",
		"Cancel the document",
		"own",
		4,
		row=3,
		doctype="(the stock document)",
		action="Cancel",
		status="Submitted -> Cancelled (docstatus 1 -> 2)",
	)
	p.task(
		"S_VAL",
		"Validate cancellation (links, repost, future stock, periods)",
		"sys",
		5,
		type="rule",
		desc="Blocked by: submitted linked documents; Repost Item Valuation in progress for the voucher; resulting "
		"negative stock in later entries; later use of the same serial / batch; frozen stock date, closed "
		"accounting period, Period Closing Voucher, Stock Closing Entry; reserved stock (Stock Reconciliation); "
		"completed Work Order (consumption entries).",
	)
	p.boundary("B_VAL", "Cancellation blocked", "S_VAL", trigger="error", side="top", offset=0.85, exception=True)
	p.task(
		"T_RES",
		"Resolve the blocker (cancel later documents, wait, authorise)",
		"whm",
		6,
		exception=True,
		desc="A queued repost for the voucher is skipped automatically; one in progress must finish first.",
	)
	p.task(
		"S_REV",
		"Reverse SLE, cancel bundles, restore serial status, update Bin",
		"sys",
		6,
		type="service",
		sle="Original SLEs flagged is_cancelled and reversing SLEs inserted (never deleted); Serial and Batch "
		"Bundles cancelled; Serial No status restored; Bin and source-document quantities recalculated",
	)
	p.task(
		"S_GLREV",
		"Reverse GL entries",
		"sys",
		7,
		type="service",
		doctype="GL Entry",
		gl="Original GL entries flagged cancelled and inverse entries posted",
	)
	p.task(
		"S_RIV",
		"Force Repost Item Valuation for affected items (P12)",
		"sys",
		8,
		type="service",
		doctype="Repost Item Valuation",
		status="-> Queued",
	)
	p.gw("G_AMEND", "Re-issue a corrected document?", "own", 9, row=3)
	p.task(
		"T_AMEND",
		"Amend, correct and submit (new <name>-1 document)",
		"own",
		10,
		row=3,
		doctype="(the stock document)",
		action="Amend -> Save -> Submit",
		status="New draft with amended_from -> Submitted",
		sle="Posted again through the normal process of that document",
	)
	p.end("E_AM", "Corrected document posted", "own", 11, row=3)
	p.end("E_REV", "Transaction reversed", "own", 10, row=2)

	p.chain("S0", "G_KIND")
	p.seq("G_KIND", "CA_LCV", "Value only")
	p.seq("G_KIND", "CA_REC", "Count differs, documents right")
	p.seq("G_KIND", "T_CLOSE", "Open qty not needed")
	p.seq("G_KIND", "T_DEP", "Document is wrong", default=True)
	p.seq("CA_LCV", "E_V")
	p.seq("CA_REC", "E_Q")
	p.seq("T_CLOSE", "E_C")
	p.chain("T_DEP", "GM", "T_CANCEL", "S_VAL")
	p.seq("S_VAL", "S_REV")
	p.seq("B_VAL", "T_RES")
	p.seq("T_RES", "GM", route="up")
	p.chain("S_REV", "S_GLREV", "S_RIV", "G_AMEND")
	p.seq("G_AMEND", "T_AMEND", "Yes")
	p.seq("G_AMEND", "E_REV", "No", default=True)
	p.seq("T_AMEND", "E_AM")

	p.store("DS_SLE", SLE, "sys", 6, 1.3)
	p.store("DS_GL", GL, "sys", 7.3, 1.3)
	p.store("DS_RIV", RIV, "sys", 8.6, 1.3)
	p.writes("S_REV", "DS_SLE")
	p.writes("S_GLREV", "DS_GL")
	p.writes("S_RIV", "DS_RIV")
	p.note(
		"N_LEDGER",
		"Stock Ledger and GL entries are never edited or deleted: cancellation adds reversing entries, and the "
		"amended document posts new ones.",
		"own",
		6,
		0.6,
		attach="S_REV",
		width=260,
	)
	return d
