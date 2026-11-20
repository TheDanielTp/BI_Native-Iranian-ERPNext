# ERPNext Buying and Selling modules: BPMN 2.0 process model

Business-process model of the ERPNext **Buying** and **Selling** modules: the procure-to-pay and order-to-cash
cycles, including the points where they hand over to the **Stock** and **Accounts** modules.

| | |
|---|---|
| ERPNext version analysed | **v16.32.3** (`apps/erpnext`), Frappe 16.31.0 |
| Method | Source code read for every status, validation and ledger claim; file:line references are in each process |
| Deliverables | 10 `.bpmn` files (BPMN 2.0 XML with diagram layout), process inventory, task-to-DocType mapping, this guide, a browser viewer |
| Companion model | [../erpnext-stock-bpmn](../erpnext-stock-bpmn/README.md) covers the stock side in more depth: receiving, inspection, picking, packing, returns valuation, subcontracting, inter-company |

## Contents

| File | What it holds |
|---|---|
| [bpmn/](bpmn/) | One editable BPMN 2.0 file per process |
| [PROCESS_INVENTORY.md](PROCESS_INVENTORY.md) | For each process: purpose, trigger, participants, completion, scope, how to read the diagram, assumptions, configuration switches, unverified points, source references |
| [TASK_MAPPING.md](TASK_MAPPING.md) | Every activity mapped to its role, DocType, action, status change, stock effect, GL effect and configuration |
| [viewer/index.html](viewer/index.html) | Read-only viewer (bpmn-js). Click an element to see its ERPNext details |
| [processes/](processes/) | Diagram sources. They are built with the shared generator in `../erpnext-stock-bpmn/tools/` |

## The processes and their purpose

### Buying module

| ID | Process | Purpose |
|---|---|---|
| [B00](bpmn/B00_Procure_to_Pay_Buying_end_to_end.bpmn) | **Procure to Pay** (end-to-end overview) | Shows the whole buying cycle, from purchase need to paid supplier, and how B01-B04 connect. |
| [B01](bpmn/B01_Supplier_Sourcing_Request_for_Quotation_to_Supplier_Quotation.bpmn) | **Supplier Sourcing** | Collects and compares offers from several suppliers before ordering. The Request for Quotation goes out by e-mail, and suppliers can answer through the supplier portal. |
| [B02](bpmn/B02_Purchase_Order_to_Receipt.bpmn) | **Purchase Order to Receipt** | Places a binding order and handles any approval, supplier block or advance payment. Goods can then be received in one or several Purchase Receipts. |
| [B03](bpmn/B03_Supplier_Invoice_to_Payment.bpmn) | **Supplier Invoice to Payment** | Books the supplier invoice after a three-way match (order, receipt, invoice). It keeps the payable to the payment terms, with an optional payment hold, and pays by Payment Entry or a bank payment run. |
| [B04](bpmn/B04_Purchase_Return_and_Debit_Note.bpmn) | **Purchase Return and Debit Note** | Returns goods or claims an allowance, issues a Debit Note, and settles it by offset against open invoices or by a refund from the supplier. |

### Selling module

| ID | Process | Purpose |
|---|---|---|
| [S00](bpmn/S00_Order_to_Cash_Selling_end_to_end.bpmn) | **Order to Cash** (end-to-end overview) | Shows the whole selling cycle, from enquiry to collected cash, and how S01-S04 connect. |
| [S01](bpmn/S01_Lead_and_Opportunity_to_Quotation.bpmn) | **Lead and Opportunity to Quotation** | Turns an enquiry into a priced offer, with optional Lead and Opportunity tracking. It follows the Quotation until it is accepted, revised, lost or expired. |
| [S02](bpmn/S02_Sales_Order_to_Delivery.bpmn) | **Sales Order to Delivery** | Confirms the order under the credit-limit control, collects an optional advance, and delivers in one or several Delivery Notes. |
| [S03](bpmn/S03_Sales_Invoice_to_Cash_Collection.bpmn) | **Sales Invoice to Cash Collection** | Bills the customer on payment terms, records receipts, and follows up overdue invoices with Payment Requests or Dunning. |
| [S04](bpmn/S04_Sales_Return_and_Credit_Note.bpmn) | **Sales Return and Credit Note** | Takes goods back or grants an allowance, issues a Credit Note, and offsets it against open invoices or refunds the customer. |

Each process's trigger, completion condition, scope and a short walkthrough of the diagram are in
[PROCESS_INVENTORY.md](PROCESS_INVENTORY.md).

## Notation used

The conventions match the Stock model (see its [README](../erpnext-stock-bpmn/README.md#modelling-conventions)).

**Pools and lanes**
- One pool for the company running ERPNext. Its lanes are departments, named with the typical ERPNext role:
  - Purchase User / Manager
  - Stock User
  - Accounts User
  - Sales User / Manager
- The bottom lane, **"ERPNext (automatic system actions)"**, holds the steps the system performs by itself:
  validations, ledger postings, status updates and scheduler jobs.
- The supplier and the customer are collapsed pools. They are linked by message flows.

**Task colours**

| Task | Colour |
|---|---|
| User task (a person works on an ERPNext document) | white |
| Manual task (off-system work) | amber |
| Service or business-rule task (automatic ERPNext action) | blue |
| Optional or configuration-dependent step | grey |
| Exception path | red |
| Call activity (a detailed process elsewhere in this model) | thick border |

**Gateways and events**
- **Exclusive gateways** ask a question. The usual answer is the **default flow**, shown with a slash marker.
- **Event-based gateways** (S01, S03) wait for whichever external event comes first.
- **Error boundary events** on validation tasks show the path taken when ERPNext refuses to submit.

## Standard behaviour vs configuration

Unless a step is marked otherwise, it is standard v16 behaviour. The settings below change the flow. In the
diagrams they appear as grey (optional) tasks, as gateway conditions, or as text annotations.

| Area | Setting (location) | Effect on the process |
|---|---|---|
| Mandatory predecessors | Buying Settings > Purchase Order Required / Purchase Receipt Required; Selling Settings > Sales Order Required / Delivery Note Required. All four can be exempted per Supplier or Customer | Decide whether invoices and receipts may skip the order or receipt (B03, S03). Update Stock on a Sales Invoice waives the Delivery Note requirement |
| Price consistency | Buying / Selling Settings > Maintain Same Rate (Stop / Warn, override role) | Blocks or warns on rate changes from quotation to order to receipt / delivery to invoice (B02, B03, S02, S03) |
| Approval | Authorization Rule | Blocks submission by unauthorised users. There is no "pending approval" status (B02, S01). A Frappe Workflow can be added but is not standard |
| Supplier control | Supplier Scorecard standing (Prevent / Warn RFQs and POs); Supplier > On Hold (All / Invoices / Payments) with release date; frozen / disabled supplier | RFQ and PO blocked or warned (B01, B02). Invoices or payments blocked until the release date (B03) |
| Customer credit | Customer > Credit Limit (else Customer Group, else Company); Bypass Credit Limit Check at Sales Order; Accounts Settings > Role allowed to bypass credit limit; Overdue Billing Threshold (v16) | Credit check on Sales Order, Delivery Note and Sales Invoice submit (S02, S03) |
| Over-delivery / billing | Stock Settings over-delivery/receipt allowance; Accounts Settings > Over Billing Allowance and role | Tolerance on receipts, deliveries and invoices |
| Payment terms and advances | Accounts Settings > Automatically Fetch Payment Terms, Allocate Advances Automatically; Company > Book Advance Payments in Separate Party Account | Due dates and schedule are inherited from the order; advances are applied on the invoice automatically or manually |
| Payment documents | Payment Request (optional, Inward e-mail / Outward bank request), Payment Order (optional bank run), Dunning Type | Optional collection and payment steps (B02, B03, S02, S03) |
| Returns | Return invoice > Update Outstanding for Self (default **on**); Update Billed Amount in Sales / Purchase Order (default off) | Whether a credit / debit note keeps its own balance (settled by reconciliation or refund) or reduces the original invoice (B04, S04) |
| Quotation validity | Selling Settings > Allow Sales Order Creation for Expired Quotation; daily expiry jobs for Quotation and Supplier Quotation | Expired quotations block Sales Orders unless allowed. For Supplier Quotations, expiry is not enforced on the Purchase Order |
| Perpetual inventory | Company > Enable Perpetual Inventory | Stock documents post GL (Stock / SRBNB / COGS) only when on |

## Interaction with the Stock and Accounts modules

| Document | Module | Stock effect | Accounting effect (perpetual inventory) |
|---|---|---|---|
| Request for Quotation, Supplier Quotation, Quotation, Opportunity, Lead | Buying / Selling / CRM | none | none |
| Purchase Order | Buying | Bin ordered qty | none (advance payments post separately) |
| Sales Order | Selling | Bin reserved qty (+ optional Stock Reservation Entry) | none |
| Purchase Receipt | Stock | Stock in | Dr Stock In Hand / Cr Stock Received But Not Billed (SRBNB) |
| Purchase Invoice (no Update Stock) | Accounts | none | Dr SRBNB (stock items) or expense, Dr taxes / Cr Creditors (and TDS) |
| Delivery Note | Stock | Stock out | Dr Cost of Goods Sold / Cr Stock In Hand |
| Sales Invoice (no Update Stock) | Accounts | none | Dr Debtors / Cr Income, Cr taxes |
| Invoices with Update Stock | Accounts + Stock | Stock in / out | Both of the above in one document |
| Payment Entry | Accounts | none | Pay: Dr Creditors / Cr Bank. Receive: Dr Bank / Cr Debtors. Automatic exchange gain/loss Journal Entry |
| Payment Request, Payment Order, Dunning | Accounts | none | none themselves. A Dunning's fee and interest are booked when it is paid; Payment Order creates bank Journal Entries |
| Credit / Debit Note | Accounts (+ Stock with Update Stock) | optional stock in / out | Reverse of the invoice entries |

Every receivable and payable posting also writes a **Payment Ledger Entry**. Outstanding amounts and Payment
Reconciliation are based on it.

## Document status lifecycles (v16.32.3)

| DocType | Statuses and main transitions |
|---|---|
| Lead | Lead / Open → Opportunity → Quotation → Converted; Lost Quotation; Interested, Replied, Do Not Contact (manual) |
| Opportunity | Open → Quotation → Converted; Lost; Closed (manual, or daily job after "Replied") |
| Quotation | Draft → Open → Partially Ordered → Ordered; Lost; Expired (daily job); Cancelled |
| Sales Order | Draft → To Deliver and Bill → To Bill / To Deliver → Completed; To Pay (Payment Request outstanding); On Hold, Closed; Cancelled |
| Sales Invoice | Draft → Unpaid → Partly Paid → Paid; Overdue (daily job); Return / Credit Note Issued; "... and Discounted" variants with Invoice Discounting; Internal Transfer; Cancelled |
| Dunning | Draft → Unresolved → Resolved (automatic when the invoices are paid); Cancelled |
| Request for Quotation | Draft → Submitted; Cancelled. Per supplier: quote status Pending → Received |
| Supplier Quotation | Draft → Submitted; Expired (daily job); Cancelled. "Stopped" exists but is never set |
| Purchase Order | Draft → To Receive and Bill → To Bill / To Receive → Completed; To Pay; On Hold, Closed; Cancelled. "Delivered" is drop-ship only |
| Purchase Invoice | Draft → Unpaid → Partly Paid → Paid; Overdue; Return / Debit Note Issued; Internal Transfer; Cancelled. The payment hold is a flag, not a status |
| Payment Request | Inward: Draft → Requested → Partially Paid → Paid. Outward: Draft → Initiated → Payment Ordered (in a Payment Order) → Partially Paid → Paid. Also Failed; Cancelled |
| Payment Entry, Payment Order | Draft → Submitted → Cancelled |

## Deliberately not modelled

- **POS** (POS Invoice / POS Closing) and **Invoice Discounting.**
- **Online payment gateways.** They need the separate `payments` app, which is not installed in this bench.
- **Frappe CRM "CRM Deal".** It needs the separate `crm` app (not installed).
- **Drop shipping, internal / inter-company sales and purchases, and subcontracting.** These are covered in the
  Stock model (P08, P16, P14).
- **Blanket Order administration, Supplier Scorecard set-up, and Tax Withholding (TDS) configuration.** Only
  their effect on the flows is shown.

## Behaviour not verified

These points are also listed with the relevant process in [PROCESS_INVENTORY.md](PROCESS_INVENTORY.md):

- **Purchase Order "To Pay".** The status updater sets it, but it is missing from the field's options.
  Advance-payment status is driven only by Payment Requests: a Payment Entry made without a Payment Request
  leaves it unchanged. This also applies to "To Pay" on the Sales Order. (B02, S02)
- **Sending a Purchase Order.** It uses the generic Frappe e-mail and the supplier portal; there is no
  ERPNext-specific send step. (B02)
- **Held Purchase Invoice.** No block was seen when a Payment Entry is allocated manually to an invoice that
  is on hold without a release date. (B03)
- **Payment Order Journal Entries.** It is not confirmed whether submitting the bank Journal Entries generated
  by a Payment Order marks the Payment Requests Paid. (B03)
- **Unused statuses.** "Replied" on Quotation and "Stopped" on Supplier Quotation have no setter in the code. (S01, B01)
- **Supplier Scorecard notification e-mails.** The flags exist, but no sending code was found. (B01)

## Validation

All 10 files pass the same checks as the Stock model:

1. Structural check with `validate.py`:
   - IDs and references;
   - `incoming` / `outgoing` lists;
   - lanes;
   - one diagram element per model element.
2. Parsing with `bpmn-moddle` gives no warnings.
3. `bpmnlint` with the recommended rules gives no errors and no warnings.
4. Every file imports into bpmn-js 17.11.1 without warnings and was checked visually.

To regenerate and validate from the `docs/` folder:

```bash
sh erpnext-stock-bpmn/tools/check.sh ../../erpnext-buying-selling-bpmn
```
