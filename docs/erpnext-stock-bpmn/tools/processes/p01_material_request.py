from bpmn_dsl import Diagram

from ._common import BIN, ERP, L_SYS


def build():
	d = Diagram(
		"P01",
		"Material Request and Replenishment",
		purpose="Capture an internal requirement for material (manual, automatic re-order or production planning) "
		"and route it to the process that fulfils it: purchase, transfer, issue, manufacture, subcontract or "
		"receipt of customer-provided material.",
		trigger="A user identifies a need; the daily re-order job finds projected qty at or below the re-order level; "
		"or a Production Plan requests raw materials.",
		participants="Requesting department, fulfilling functions (purchasing, warehouse, production), ERPNext scheduler.",
		completion="Material Request is Ordered / Transferred / Issued / Received (fully fulfilled) or Stopped.",
		scope="Starts with the requirement and ends when the request is fulfilled or stopped. The fulfilment itself "
		"is delegated to P02, P06, P07, P13 and P14 (call activities). A Material Request never posts Stock "
		"Ledger or GL entries; it only changes Bin.indented_qty and therefore projected qty.",
		explain="Three start events feed one request. After submission the type decides the fulfilling process; "
		"the request can be fulfilled in several partial steps (loop) or stopped.",
		assumptions=[
			"No approval workflow is part of standard ERPNext; a Frappe Workflow can be added (shown as optional).",
			"Material Request type Subcontracting is not counted in Bin.indented_qty.",
		],
		config=[
			"Stock Settings > Auto Indent (auto_indent) and Notify by Email on Material Request creation (reorder_email_notify).",
			"Item > Auto Re-order table (warehouse, re-order level, re-order qty, request type Purchase / Transfer / "
			"Material Issue / Manufacture).",
			"Stock Settings > mr_qty_allowance (over-fulfilment by Stock Entry); Buying Settings > over_order_allowance.",
		],
		unverified=[
			"Server-side blocking of a Purchase Order against a Stopped Material Request was not found; only the "
			"Material Request form hides the buttons.",
		],
		sources=[
			ERP + "stock/doctype/material_request/material_request.py (status rules, make_* mappers, raise_work_orders)",
			ERP + "controllers/status_updater.py:115-148 (Material Request status conditions)",
			ERP + "stock/reorder_item.py (auto re-order, daily_maintenance scheduler)",
			ERP + "stock/stock_balance.py:153-183 (indented qty)",
		],
	)
	p = d.pool(
		"co",
		"Company (ERPNext)",
		[
			("req", "Requesting department (Stock User / Purchase User)"),
			("mgr", "Stock / Purchase Manager"),
			("ful", "Fulfilling functions (Purchasing / Warehouse / Production)"),
			L_SYS,
		],
	)
	# --- three triggers
	p.start("S_MAN", "Material need identified", "req", 0)
	p.task(
		"T_CREATE",
		"Create Material Request (type, items, date, warehouse)",
		"req",
		1,
		doctype="Material Request",
		action="Create, Save",
		status="-> Draft",
		desc="Types: Purchase, Material Transfer, Material Issue, Manufacture, Subcontracting, Customer Provided "
		"(Customer is mandatory for Customer Provided).",
	)
	p.task(
		"T_APPROVE",
		"Approve request (optional Frappe Workflow)",
		"mgr",
		2,
		optional="Not part of standard ERPNext; only if a Workflow is configured",
		doctype="Material Request",
		action="Workflow transition",
	)
	p.task(
		"T_SUBMIT",
		"Submit Material Request",
		"req",
		3,
		doctype="Material Request",
		action="Submit",
		status="Draft -> Pending",
		sle="No SLE; Bin.indented_qty increases (decreases for type Material Issue)",
		gl="None",
		source=ERP + "stock/doctype/material_request/material_request.py:281-287, 429-448",
	)
	p.start("S_TIMER", "Daily scheduler (Auto Indent enabled)", "sys", 0, trigger="timer")
	p.task(
		"S_REORDER",
		"Compare projected qty with Item re-order levels per warehouse",
		"sys",
		1,
		type="service",
		action="reorder_item() in daily_maintenance",
		config="Stock Settings > Auto Indent",
		source=ERP + "stock/reorder_item.py:21-67; hooks.py daily_maintenance",
	)
	p.gw("G_LOW", "Projected qty at or below re-order level?", "sys", 2)
	p.end("E_NOREQ", "No request needed", "sys", 2, row=1)
	p.task(
		"S_AUTO",
		"Auto-create and submit Material Request (optional e-mail)",
		"sys",
		3,
		type="service",
		doctype="Material Request",
		action="Insert + Submit (auto_created_via_reorder = 1)",
		status="-> Pending",
		sle="Bin.indented_qty increases",
		desc="Qty = max(re-order qty, deficiency). Never creates Subcontracting or Customer Provided requests.",
		source=ERP + "stock/reorder_item.py:236-312",
	)
	p.start("S_PP", "Production Plan requests raw materials (P13)", "ful", 2, row=2, trigger="conditional")
	p.task(
		"T_PPMR",
		"Make Material Request from Production Plan",
		"ful",
		3,
		row=2,
		doctype="Material Request",
		action="Created by Production Plan > Make Material Request; submitted only if 'Submit Material Request' is set",
		status="-> Draft or Pending",
		module="Manufacturing",
		source=ERP + "manufacturing/doctype/production_plan/production_plan.py:963-1030",
	)
	p.gw("G_M", "", "req", 4)
	p.gw("G_M2", "", "req", 5)
	p.gw("G_TYPE", "Material Request type?", "req", 6)
	ca = [
		("CA_PUR", "Procure (P02)", "Purchase", "P02", 0),
		("CA_TRF", "Transfer (P06)", "Material Transfer", "P06", 1),
		("CA_ISS", "Issue (P07)", "Material Issue", "P07", 2),
		("CA_MFG", "Manufacture (P13)", "Manufacture", "P13", 3),
		("CA_SUB", "Subcontract (P14)", "Subcontracting", "P14", 4),
		("CA_CP", "Receive customer material (P07)", "Customer Provided", "P07", 5),
	]
	for cid, name, mtype, proc, row in ca:
		p.task(
			cid,
			name,
			"ful",
			7,
			row=row,
			type="call",
			calls=f"Process_{proc}_co",
			doctype={
				"Purchase": "Purchase Order (also Request for Quotation, Supplier Quotation)",
				"Material Transfer": "Stock Entry (Material Transfer) / Pick List",
				"Material Issue": "Stock Entry (Material Issue)",
				"Manufacture": "Work Order (draft, via raise_work_orders) / Production Plan",
				"Subcontracting": "Purchase Order (Is Subcontracted)",
				"Customer Provided": "Stock Entry (Material Receipt, zero valuation)",
			}[mtype],
			status="Material Request ordered_qty / received_qty updated by the fulfilling document",
		)
	p.gw("G_J", "", "ful", 8)
	p.task(
		"S_STATUS",
		"Update ordered / received qty and request status",
		"sys",
		9,
		type="service",
		doctype="Material Request",
		action="update_completed_qty / update_prevdoc_status (on submit of PO, PR, Stock Entry, Work Order)",
		status="Pending -> Partially Ordered / Partially Received -> Ordered / Transferred / Issued / Received",
		sle="Bin.indented_qty recalculated",
		source=ERP + "controllers/status_updater.py:115-148",
	)
	p.gw("G_DONE", "Request fully fulfilled?", "sys", 10)
	p.end("E_DONE", "Request fulfilled (Ordered / Transferred / Issued / Received)", "sys", 11)
	p.gw("G_MORE", "Remaining qty still needed?", "mgr", 10)
	p.task(
		"T_STOP",
		"Stop Material Request",
		"mgr",
		11,
		doctype="Material Request",
		action="Status > Stop (re-open possible)",
		status="-> Stopped",
		sle="Stopped requests are excluded from Bin.indented_qty",
	)
	p.end("E_STOP", "Request stopped", "mgr", 12)

	p.chain("S_MAN", "T_CREATE", "T_APPROVE", "T_SUBMIT", "G_M")
	p.chain("S_TIMER", "S_REORDER", "G_LOW")
	p.seq("G_LOW", "S_AUTO", "Yes")
	p.seq("G_LOW", "E_NOREQ", "No", default=True)
	p.seq("S_AUTO", "G_M", route="hfirst")
	p.chain("S_PP", "T_PPMR")
	p.seq("T_PPMR", "G_M", route="hfirst")
	p.chain("G_M", "G_M2", "G_TYPE")
	for cid, _n, mtype, _p, _r in ca:
		p.seq("G_TYPE", cid, mtype, default=(mtype == "Purchase"))
		p.seq(cid, "G_J")
	p.chain("G_J", "S_STATUS", "G_DONE")
	p.seq("G_DONE", "E_DONE", "Yes")
	p.seq("G_DONE", "G_MORE", "No", default=True)
	p.seq("G_MORE", "G_M2", "Yes (next partial fulfilment)", route="up", default=True)
	p.seq("G_MORE", "T_STOP", "No")
	p.seq("T_STOP", "E_STOP")

	p.doc("D_MR", "Material Request [Pending]", "req", 3, 1)
	p.writes("T_SUBMIT", "D_MR")
	p.store("DS_BIN", BIN, "sys", 4, 1)
	p.writes("S_AUTO", "DS_BIN")
	p.writes("S_STATUS", "DS_BIN")
	p.note(
		"N_BIN",
		"Material Request posts no Stock Ledger or GL entry; it only raises Bin.indented_qty, which feeds projected qty "
		"and therefore the next re-order check.",
		"mgr",
		4,
		0.3,
		attach="T_SUBMIT",
		width=240,
	)
	return d
