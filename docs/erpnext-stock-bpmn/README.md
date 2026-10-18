# ERPNext Stock module: BPMN 2.0 process model

Business-process model of the ERPNext **Stock (Inventory)** module and the stock-relevant parts of Buying,
Selling, Manufacturing, Subcontracting and Accounts. It is meant for process analysis, operational
documentation and ERP implementation planning.

| | |
|---|---|
| ERPNext version analysed | **v16.32.3** (`apps/erpnext`, tag `v16.32.3`), Frappe 16.31.0 |
| Method | Source code read for every lifecycle, ledger and validation claim (file:line references in each process) |
| Deliverables | 18 `.bpmn` files (BPMN 2.0 XML with BPMN DI), process inventory, task-to-DocType mapping, this guide, a browser viewer |
| Validation | 3 independent checks plus a bpmn-js import of every file; all pass (see [Validation](#validation)) |

## Contents

| File | Deliverable |
|---|---|
| [PROCESS_INVENTORY.md](PROCESS_INVENTORY.md) | **A.** Each process's ID, name, purpose, trigger, participants, completion condition, scope and boundaries, how to read the diagram, assumptions, configuration switches, unverified points and source references |
| [bpmn/](bpmn/) | **B + C.** One editable BPMN 2.0 file per process, plus `P00` for the overall architecture |
| [TASK_MAPPING.md](TASK_MAPPING.md) | **D.** Every activity mapped to its performer, DocType, action, status transition, Stock Ledger / Bin effect, GL effect, options and module dependency |
| This README | **D.** Modelling conventions, the ledger-effect matrix, document status lifecycles, exclusions and the consolidated list of unverified behaviour |
| [viewer/index.html](viewer/index.html) | Read-only viewer (bpmn-js). Click an element to see its ERPNext documentation; it can also export SVG |
| [tools/](tools/) | Generator (`build.py`, `bpmn_dsl.py`, `processes/*.py`) and validators (`validate.py`, `moddle_check.cjs`, `.bpmnlintrc`) |

## Process list

| ID | Process | Main DocTypes |
|---|---|---|
| [P00](bpmn/P00_Stock_Process_Architecture.bpmn) | Stock process architecture (landscape) | Call activities to P01-P17 |
| [P01](bpmn/P01_Material_Request_and_Replenishment.bpmn) | Material Request and replenishment (manual, auto re-order, Production Plan) | Material Request, Item Reorder |
| [P02](bpmn/P02_Procure_to_Receive.bpmn) | Procure to receive (partial receipts, PI with Update Stock route) | Purchase Order, Purchase Receipt, Purchase Invoice |
| [P03](bpmn/P03_Incoming_Quality_Inspection_and_Rejected_Materials.bpmn) | Incoming quality inspection and rejected materials | Quality Inspection, Purchase Receipt |
| [P04](bpmn/P04_Purchase_Return_to_Supplier_and_Debit_Note.bpmn) | Purchase return and debit note | Purchase Receipt (Is Return), Purchase Invoice (Is Return) |
| [P05](bpmn/P05_Landed_Cost_Allocation.bpmn) | Landed cost allocation | Landed Cost Voucher |
| [P06](bpmn/P06_Internal_Material_Transfer_between_Warehouses.bpmn) | Warehouse-to-warehouse transfer, direct or via transit | Stock Entry (Material Transfer), Pick List |
| [P07](bpmn/P07_Material_Issue_Material_Receipt_and_Repack.bpmn) | Material Issue, Material Receipt, Repack | Stock Entry |
| [P08](bpmn/P08_Order_to_Delivery.bpmn) | Order to delivery (reservation, picking, packing, delivery, invoice) | Sales Order, Stock Reservation Entry, Pick List, Delivery Note, Packing Slip, Delivery Trip, Shipment, Sales Invoice |
| [P09](bpmn/P09_Sales_Return_and_Credit_Note.bpmn) | Sales return and credit note | Delivery Note (Is Return), Sales Invoice (Is Return) |
| [P10](bpmn/P10_Physical_Count_Stock_Reconciliation_and_Opening_Stock.bpmn) | Physical count, reconciliation, opening stock | Stock Reconciliation |
| [P11](bpmn/P11_Batch_Serial_Number_and_Expiry_Management.bpmn) | Batch, serial and expiry lifecycle | Serial and Batch Bundle, Batch, Serial No |
| [P12](bpmn/P12_Inventory_Valuation_Reposting_and_Period_Closing.bpmn) | Valuation, GL integration, reposting, period closing | Stock Ledger Entry, GL Entry, Repost Item Valuation, Stock Closing Entry |
| [P13](bpmn/P13_Manufacturing_Material_Flow_Work_Order_to_Finished_Goods.bpmn) | Manufacturing material flow | Production Plan, Work Order, Job Card, Stock Entry |
| [P14](bpmn/P14_Subcontracting_Outsourced_Manufacturing.bpmn) | Subcontracting (outsourced manufacturing) | Purchase Order, Subcontracting Order, Stock Entry, Subcontracting Receipt |
| [P15](bpmn/P15_Subcontracting_Inward_Job_Work_for_Customers.bpmn) | Subcontracting inward / customer job work (**v16 only**) | Subcontracting Inward Order, Stock Entry |
| [P16](bpmn/P16_Internal_and_Inter_company_Stock_Transfer.bpmn) | Internal and inter-company transfer | Delivery Note, Purchase Receipt, Sales / Purchase Invoice |
| [P17](bpmn/P17_Cancellation_Amendment_and_Correction_of_Stock_Transactions.bpmn) | Cancellation, amendment and correction | Any submittable stock document |

`P00` shows how the processes connect. Each process's own trigger, scope and diagram walkthrough are in
[PROCESS_INVENTORY.md](PROCESS_INVENTORY.md).

## Opening and editing the files

- **Camunda Modeler** (desktop, free) or **demo.bpmn.io** (browser): open any `bpmn/*.bpmn` file. Every element
  has a position (BPMN DI), so the diagram renders as it does in the viewer. Element colours use the
  `bioc:` and OMG `color:` attributes; tools that do not support them simply ignore them.
- **Other BPMN 2.0 tools** (Signavio, Bizagi, Visual Paradigm, ADONIS ...) import the standard
  `bpmn:` / `bpmndi:` content. Colours and the `documentation` text may or may not be shown.
- **Viewer**: serve this folder over HTTP, e.g. `python -m http.server 8765 --directory docs/erpnext-stock-bpmn`,
  then open `http://localhost:8765/viewer/index.html`. It loads bpmn-js 17.11.1 from unpkg.
- **Keeping the model maintainable.** The `.bpmn` files are generated. To change a process, edit
  `tools/processes/pXX_*.py` and run `python tools/build.py`. Positions are computed on a grid, which keeps
  waypoints and lanes consistent. A one-off fix made in a modeller will be overwritten by the next
  generation; if you would rather maintain the model in a modeller from now on, stop using the generator.

```bash
python docs/erpnext-stock-bpmn/tools/build.py
```

## Modelling conventions

**Pools and lanes**
- One pool per company running ERPNext. Lanes are departments, each labelled with the ERPNext role
  that typically performs the work (Stock User, Purchase User, Quality Manager ...).
- The bottom lane, **"ERPNext (automatic system actions)"**, holds everything the software does by itself
  on save, submit, or in a scheduler job.
- Suppliers, customers, carriers, subcontractors and service vendors are collapsed (black-box) pools.
  They are connected only by **message flows**.
- P16 has two expanded pools, one per company or branch.

**Task types and colours**

| BPMN task type | Meaning here | Fill |
|---|---|---|
| User task | A person creates, saves, submits, cancels or amends an ERPNext document | white |
| Manual task | Physical or off-system work: unloading, counting, picking, packing, handing over | amber |
| Service task | Automatic ERPNext processing: stock ledger posting, GL posting, Bin update, document generation | blue |
| Business rule task | Automatic ERPNext validation, usually with an **error boundary event** for the failure path | blue |
| Call activity (thick border) | Delegates to another process in this model; `calledElement = Process_Pxx_co` | white |
| Any task, grey fill | **Optional or configuration-dependent** step that can be skipped | grey |
| Red fill / red event | Exception path: correction after a failed validation, rejected goods, refused delivery | red |

**Other notation**
- **Gateways.** Exclusive gateways carry a question as their name. Each outgoing flow has a condition
  (natural-language `conditionExpression`), and the usual path is the **default flow** (slash marker).
  Inclusive gateways appear only in `P00`. Parallel gateways are not used, because ERPNext stock steps run
  one after another on submit.
- **Events.**
  - Message start and catch events mark arrivals from external parties.
  - Timer events mark scheduler jobs (re-order, reposting) and calendar triggers (counts, period end).
  - Conditional events mark state-driven triggers.
  - Error boundary events mark failed validations.
- **Data objects** are ERPNext documents. Their name gives the status they reach, for example
  `Purchase Receipt [To Bill]`.
- **Data stores (green)** are the persistent records:
  - Stock Ledger Entry
  - Bin (warehouse quantities)
  - GL Entry
  - Serial and Batch Bundle
  - Stock Reservation Entry
  - Repost Item Valuation queue
  - Stock Closing Balance
- **Text annotations** explain configuration-dependent behaviour.
- **Element documentation.** Every activity's `<bpmn:documentation>` holds these fields; the same text
  appears in [TASK_MAPPING.md](TASK_MAPPING.md):
  - `ERPNext DocType`
  - `Action`
  - `Status transition`
  - `Stock Ledger / Bin`
  - `General Ledger`
  - `Configuration`
  - `Optional`
  - `Version note`
  - `Source reference`

## Where quantities and values change (verified)

Stock Ledger Entries (SLE) and GL Entries are different things:
- **SLE** changes physical quantity and stock value.
- **GL** is posted only when **Company > Enable Perpetual Inventory** is on. It then uses one pair of
  entries per SLE: the warehouse's inventory account against the contra account of the voucher
  (`controllers/stock_controller.py:754-824`).

Many planning documents change only **Bin** counters, which feed projected quantity.

| Document | Bin counter only (no SLE) | SLE | GL with perpetual inventory |
|---|---|---|---|
| Material Request | `indented_qty` (+ for Purchase / Transfer / Manufacture / Customer Provided, - for Material Issue; Subcontracting not counted) | - | - |
| Purchase Order, Subcontracting Order | `ordered_qty` (SCO also `reserved_qty_for_sub_contract`) | - | - |
| Sales Order | `reserved_qty` (not drop-ship lines) | - | - |
| Stock Reservation Entry | `reserved_stock` | - | - |
| Work Order / Production Plan | `planned_qty`, `reserved_qty_for_production` / `reserved_qty_for_production_plan` | - | - |
| Pick List, Quality Inspection, Packing Slip, Delivery Trip, Shipment | - | - | - |
| Purchase Receipt | `ordered_qty` down | inward (rejected qty to Rejected Warehouse at zero rate by default) | Dr Stock In Hand / Cr Stock Received But Not Billed (+ valuation taxes, landed cost) |
| Purchase Invoice without Update Stock | - | - | Dr SRBNB / Cr Creditors |
| Purchase Invoice with Update Stock | - | inward | Dr Stock In Hand / Cr Creditors |
| Delivery Note | `reserved_qty` down | outward (packed items for bundles) | Dr Cost of Goods Sold / Cr Stock In Hand (no "delivered but not billed" account) |
| Sales Invoice without / with Update Stock | - | - / outward | Dr Debtors / Cr Income (+ Dr COGS / Cr Stock with Update Stock) |
| Stock Entry | - | per purpose (13 purposes) | warehouse accounts vs **Difference Account**; transfers net between warehouse accounts |
| Stock Reconciliation | - | sets absolute qty / rate | vs Stock Adjustment (count) or Temporary Opening (opening stock) |
| Landed Cost Voucher | - | re-writes the receipt's SLE | Dr Stock / Cr charge accounts; later transactions reposted |
| Subcontracting Receipt | - | FG in, consumed materials out of supplier warehouse | Dr FG stock / Cr consumed stock and service cost |
| Repost Item Valuation | - | re-values later SLEs | regenerates later GL |
| Stock Closing Entry | - | - (Stock Closing Balance snapshot) | - |

## Document status lifecycles (v16.32.3)

| DocType | Statuses and main transitions |
|---|---|
| Material Request | Draft → Pending → Partially Ordered / Partially Received → Ordered / Transferred / Issued / Received; Stopped (manual, re-open possible); Cancelled. `transfer_status`: Not Started → In Transit → Completed |
| Purchase Order | Draft → To Receive and Bill → To Bill / To Receive → Completed; On Hold, Closed (manual); To Pay (advance requested). "Delivered" exists but is not set by v16 code |
| Purchase Receipt | Draft → To Bill → Partly Billed → Completed; Return (the return document), Return Issued (original fully returned); Closed; Cancelled |
| Quality Inspection | Draft → Submitted with status Accepted or Rejected; Cancelled |
| Sales Order | Draft → To Deliver and Bill → To Bill / To Deliver → Completed; On Hold, Closed (manual); To Pay |
| Stock Reservation Entry | Draft → Reserved / Partially Reserved → Partially Delivered → Delivered; Partially Used / Closed (production flows); Cancelled |
| Pick List | Draft → Open → Partly Delivered / Partially Transferred → Completed; Cancelled |
| Delivery Note | Draft → To Bill → Partially Billed → Completed; Return, Return Issued; Closed; Cancelled |
| Delivery Trip | Draft → Scheduled → In Transit → Completed; Cancelled |
| Stock Entry | No status field: docstatus Draft / Submitted / Cancelled; list shows "In Transit" for Add-to-Transit entries not fully received |
| Work Order | Draft → Not Started (or Stock Reserved / Stock Partially Reserved) → In Process → Completed; Stopped, Closed; Cancelled |
| Job Card | Open → Work In Progress / Material Transferred / On Hold → Completed (submitted); Cancelled |
| Production Plan | Draft → Submitted → Material Requested / In Process → Completed; Closed; Cancelled |
| Subcontracting Order | Draft → Open → Partial Material Transferred / Material Transferred → Partially Received → Completed; Closed; Cancelled |
| Subcontracting Receipt | Draft → Completed; Return, Return Issued; Closed; Cancelled |
| Subcontracting Inward Order (v16) | Draft → Open → Ongoing → Produced → Delivered / Returned; Closed; Cancelled (per-step transitions not verified) |
| Repost Item Valuation | Queued → In Progress → Completed / Failed (retry) / Skipped (duplicate) / Cancelled |
| Stock Closing Entry | Draft → Queued → In Progress → Completed / Failed; Cancelled |

## What is deliberately not modelled

| Item | Reason |
|---|---|
| Master Production Schedule → MRP (v16) | On submit it enqueues `make_mrp`, but no such function exists in v16.32.3, so this is not a working flow |
| Legacy subcontracting on Purchase Receipt | Only exists for migrated POs (`is_old_subcontracting_flow`); new POs cannot use it |
| `stock/doctype/sales_bom` | Only a README remains (the feature is now Product Bundle). It is not a DocType |
| Approval workflows, RMA documents | Not part of standard ERPNext. Optional Frappe Workflow approval is shown in P01 only as an optional step |
| "Send to Warehouse / Receive at Warehouse" | Dead legacy code paths in Stock Entry |
| Serial No status "Expired", PO status "Delivered", Shipment "Booked / Completed" | Listed as options, but no v16 core code sets them |
| Warranty / AMC maintenance status of serials, assets after receipt, POS | Not stock-movement processes (asset items on a receipt are only mentioned in the mapping) |

## Behaviour not verified, and issues found in the code

These points are repeated next to the relevant process in [PROCESS_INVENTORY.md](PROCESS_INVENTORY.md):

- **Purchase price variance.** When a Purchase Invoice price differs from the receipt and
  *Set Landed Cost Based on PI Rate* is off, no variance posting was found. The difference is assumed to
  remain in Stock Received But Not Billed. (P02)
- **Rejected-QI flow.** The exact handling of a rejected inspection under the default "Stop" setting is a
  business choice; the code simply blocks submission of that row. (P03)
- **Transit warehouse type.** The server does not enforce a Transit-type target warehouse for
  Add-to-Transit; only the form filters on it. (P06)
- **Batch expiry checks.** These read the legacy `batch_no` field. Whether a batch chosen only inside a
  Serial and Batch Bundle is checked for expiry was not confirmed. (P11)
- **Manufacturing.** Two points are open:
  - where non-scrap secondary items (co-/by-products) land on Manufacture;
  - whether the Production Plan status "Not Started" is ever set. (P13)
- **Subcontracting GL.** The GL of the service Purchase Invoice / auto-created Purchase Receipt was not
  traced in detail. (P14)
- **Subcontracting Inward.** Per-step status transitions and the billing GL of the Subcontracting Inward
  Order were not traced. (P15)
- **Inter-company rates.** For inter-company transfers between *different* companies, rates follow
  normal pricing; the internal-transfer valuation rate applies only to the same company. (P16)
- **Frappe core.** Two points were not checked in Frappe core:
  - the generic linked-document cancel check;
  - the effect of the immutable-ledger setting on reversal dates. (P17)
- **Code issue found.** The putaway capacity check (`controllers/stock_controller.py:1891-1899`) tests
  `rule.get("disabled")`, but the Putaway Rule field is `disable`. Disabled putaway rules therefore still
  enforce their capacity. This is a defect in ERPNext v16.32.3. It affects Purchase Receipt, Stock Entry,
  Purchase Invoice with Update Stock and Stock Reconciliation (P02, P06, P07, P10) whenever any putaway
  rule exists.

## Validation

Every file in `bpmn/` passes all of the following:

1. **`tools/validate.py`** (structural, stdlib only). It checks:
   - well-formed XML and unique IDs;
   - every IDREF resolves (`sourceRef`, `targetRef`, `processRef`, `attachedToRef`, `dataStoreRef`,
     `dataObjectRef`, `default`, `bpmnElement`, `flowNodeRef`, `incoming`, `outgoing`);
   - `incoming` / `outgoing` lists match the sequence flows;
   - sequence flows stay inside one process, and message flows cross participants;
   - start, end and gateway arity is correct;
   - every flow node belongs to exactly one lane;
   - every semantic element has exactly one DI shape or edge with bounds or at least two waypoints.
2. **`tools/moddle_check.cjs`.** Each file is parsed with `bpmn-moddle` 9 (the parser behind bpmn-js and
   Camunda Modeler). There are zero import warnings.
3. **`bpmnlint` 11** with the `recommended` rule set (`tools/.bpmnlintrc`). There are zero errors and zero
   warnings. `no-inclusive-gateway` is switched off because P00 uses inclusive gateways on purpose.
4. **Rendering.** All 18 files were imported in bpmn-js 17.11.1 (`viewer/index.html`, "Import all")
   without warnings, and each was checked visually.

Re-run all checks with `sh tools/check.sh`. Set `BPMN_NODE_MODULES` to a `node_modules` folder that contains
`bpmn-moddle` and `bpmnlint`.

The XML was **not** validated against the OMG BPMN 2.0 XSD, because the XSD files are not bundled here.
The bpmn-moddle schema check covers the same element and attribute structure.
