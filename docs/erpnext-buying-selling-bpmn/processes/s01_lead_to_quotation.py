from bpmn_dsl import Diagram

from ._common import ERP, L_SAL, L_SYS


def build():
	d = Diagram(
		"S01",
		"Lead and Opportunity to Quotation",
		purpose="Turn an enquiry into a priced offer: optionally capture the enquirer as a Lead and qualify an "
		"Opportunity, then issue a Quotation and follow it until the customer accepts, declines or it expires.",
		trigger="An enquiry from a prospect or an existing customer.",
		participants="Customer / prospect (external), Sales, Sales Manager (approver), ERPNext.",
		completion="Quotation Ordered (handed over to S02), Lost (with reasons) or Expired.",
		scope="Pre-sales in the ERPNext CRM doctypes (Lead, Opportunity, Prospect) and Selling (Quotation). The "
		"optional Frappe CRM app (CRM Deal) is not installed in this bench and is not modelled.",
		explain="Lead and Opportunity are optional: a Quotation can be made straight for a Customer. After sending, "
		"an event-based gateway waits for the first of: acceptance, a change request (revision loop), a refusal, "
		"or the validity date passing.",
		assumptions=["Revisions are made with Cancel + Amend (or a new Quotation); there is no revision field."],
		config=[
			"Authorization Rule (Setup): discount / grand total limits that require an approver to submit.",
			"Selling Settings > Allow Sales Order Creation For Expired Quotation.",
			"Accounts Settings > Automatically Fetch Payment Terms.",
			"CRM Settings > Close Opportunity After Days (closes 'Replied' opportunities daily).",
		],
		unverified=[
			"Status 'Replied' on Quotation has no setter in code (treated as unreachable).",
		],
		sources=[
			ERP + "crm/doctype/lead/lead.py:225-391; crm/doctype/opportunity/opportunity.py:225-292, 403-544",
			ERP + "selling/doctype/quotation/quotation.py:160-310, 372-384, 498-643",
			ERP + "controllers/status_updater.py:21-41",
		],
	)
	d.blackbox("cust", "Customer / Prospect")
	p = d.pool("co", "Company (ERPNext)", [L_SAL, ("smgr", "Sales Manager (approver)"), L_SYS])
	p.start("S0", "Enquiry received", "sal", 0, trigger="message")
	p.gw("G_PARTY", "Existing customer?", "sal", 1)
	p.task(
		"T_LEAD",
		"Create Lead",
		"sal",
		2,
		row=1,
		doctype="Lead",
		action="Create, Save",
		status="-> Lead / Open",
		optional="Lead is optional; a Prospect can also be used",
		module="CRM",
	)
	p.gw("G_PM", "", "sal", 3)
	p.gw("G_OPP", "Track as Opportunity?", "sal", 4)
	p.task(
		"T_OPP",
		"Create Opportunity (from Lead, Customer or Prospect)",
		"sal",
		5,
		row=1,
		doctype="Opportunity",
		action="Create (Lead > Create > Opportunity, or blank), Save",
		status="-> Open; Lead -> Opportunity",
		optional="Opportunity is optional",
		module="CRM",
	)
	p.gw("G_OM", "", "sal", 6)
	p.task(
		"T_QTN",
		"Prepare Quotation: items, prices, taxes, terms, valid till",
		"sal",
		7,
		doctype="Quotation",
		action="Create from Opportunity / Lead / blank (Quotation To: Customer, Lead or Prospect), Save",
		status="-> Draft",
		desc="Pricing Rules and the selling Price List are applied automatically; alternative items possible.",
	)
	p.gw("G_AR", "Authorization Rule applies?", "sal", 8)
	p.task(
		"T_QSUB",
		"Submit Quotation",
		"sal",
		9,
		doctype="Quotation",
		action="Submit",
		status="Draft -> Open",
	)
	p.task(
		"T_APPR",
		"Approver reviews and submits Quotation",
		"smgr",
		9,
		doctype="Quotation",
		action="Submit by a user with the approving role",
		status="Draft -> Open",
		config="Authorization Rule (discount %, grand total, ...)",
		optional="Only when an Authorization Rule is configured",
	)
	p.gw("G_SM", "", "sal", 10)
	p.task(
		"S_QS",
		"Update Opportunity and Lead status to 'Quotation'",
		"sys",
		11,
		type="service",
		doctype="Opportunity, Lead",
		status="Opportunity -> Quotation; Lead -> Quotation",
		sle="None",
		gl="None",
	)
	p.task("T_SEND", "Send Quotation to the customer", "sal", 12, doctype="Quotation", action="Email / print")
	p.gw("G_EV", "Customer response", "sal", 13, type="event")
	p.catch("C_ACC", "Customer accepts", "sal", 14, trigger="message")
	p.task(
		"T_SO",
		"Create Sales Order from Quotation (S02)",
		"sal",
		15,
		doctype="Sales Order",
		action="Quotation > Create > Sales Order",
		status="Quotation -> Partially Ordered / Ordered (on SO submit); Opportunity -> Converted",
		desc="For a Lead / Prospect the Customer is created automatically. Expired quotations are refused unless "
		"allowed in Selling Settings. A Sales Invoice can also be made straight from the Quotation.",
	)
	p.end("E_WON", "Quotation ordered", "sal", 16)
	p.catch("C_CHG", "Customer asks for changes", "sal", 14, row=1, trigger="message")
	p.task(
		"T_REV",
		"Cancel and amend the Quotation (new revision)",
		"sal",
		15,
		row=1,
		doctype="Quotation",
		action="Cancel, Amend",
		status="Open -> Cancelled; new draft <name>-1",
	)
	p.catch("C_REJ", "Customer declines", "sal", 14, row=2, trigger="message")
	p.task(
		"T_LOST",
		"Set as Lost (lost reasons, competitors)",
		"sal",
		15,
		row=2,
		doctype="Quotation",
		action="Set as Lost (declare_enquiry_lost)",
		status="Open -> Lost; Opportunity -> Lost; Lead -> Lost Quotation",
		desc="Not allowed once the Quotation is (partially) ordered. Reasons from 'Quotation Lost Reason'.",
		exception=True,
	)
	p.end("E_LOST", "Quotation lost", "sal", 16, row=2)
	p.catch("C_EXP", "Valid Till date passed", "sys", 14, trigger="timer")
	p.task(
		"S_EXP",
		"Daily job sets Quotation to Expired",
		"sys",
		15,
		type="service",
		doctype="Quotation",
		action="set_expired_status (daily scheduler)",
		status="Open -> Expired (if no submitted Sales Order)",
	)
	p.end("E_EXP", "Quotation expired", "sys", 16)

	p.chain("S0", "G_PARTY")
	p.seq("G_PARTY", "G_PM", "Yes", default=True)
	p.seq("G_PARTY", "T_LEAD", "No")
	p.seq("T_LEAD", "G_PM")
	p.seq("G_PM", "G_OPP")
	p.seq("G_OPP", "T_OPP", "Yes")
	p.seq("G_OPP", "G_OM", "No", default=True)
	p.seq("T_OPP", "G_OM")
	p.chain("G_OM", "T_QTN", "G_AR")
	p.seq("G_AR", "T_QSUB", "No", default=True)
	p.seq("G_AR", "T_APPR", "Yes")
	p.seq("T_QSUB", "G_SM")
	p.seq("T_APPR", "G_SM")
	p.chain("G_SM", "S_QS", "T_SEND", "G_EV")
	for c in ("C_ACC", "C_CHG", "C_REJ", "C_EXP"):
		p.seq("G_EV", c)
	p.chain("C_ACC", "T_SO", "E_WON")
	p.seq("C_CHG", "T_REV")
	p.seq("T_REV", "G_OM", route="up")
	p.chain("C_REJ", "T_LOST", "E_LOST")
	p.chain("C_EXP", "S_EXP", "E_EXP")

	d.msg("cust", "S0", "Enquiry")
	d.msg("T_SEND", "cust", "Quotation")
	d.msg("cust", "C_ACC", "Order / acceptance", dx=0)
	p.doc("D_Q", "Quotation [Open]", "sal", 11, 1)
	p.writes("T_SEND", "D_Q")
	return d
