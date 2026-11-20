from bpmn_dsl import Diagram

from ._common import ERP, L_PUR, L_SYS


def build():
	d = Diagram(
		"B01",
		"Supplier Sourcing (Request for Quotation to Supplier Quotation)",
		purpose="Obtain and compare offers from several suppliers before ordering, using a Request for Quotation that "
		"suppliers can answer by e-mail or through the supplier portal.",
		trigger="A purchase requirement that needs quotations (Material Request of type Purchase, Opportunity, or a "
		"buyer decision).",
		participants="Suppliers (external), Purchasing, ERPNext (incl. supplier portal).",
		completion="A supplier is selected and a Purchase Order is created from the chosen Supplier Quotation(s) "
		"(continues in B02); or no acceptable offer.",
		scope="Request for Quotation and Supplier Quotation. Supplier onboarding and Supplier Scorecard set-up are "
		"out of scope; only their effect on the RFQ is shown.",
		explain="After the RFQ is e-mailed, quotations arrive either as draft Supplier Quotations created by the "
		"supplier on the portal or as offers the buyer keys in. The loop collects quotations until the buyer decides "
		"to compare.",
		assumptions=[
			"The RFQ portal menu item is enabled (otherwise sending the RFQ fails).",
			"Suppliers have e-mail addresses on the RFQ rows with 'Send Email' ticked.",
		],
		config=[
			"Supplier Scorecard standings: Prevent RFQs (error) / Warn RFQs (warning).",
			"Buying Settings > Fixed Email (sender of RFQ e-mails); RFQ > Send Attached Files / Send Document Print.",
			"Supplier Quotation > Valid Till (daily job sets Expired; expiry is not enforced when creating a PO from "
			"the Supplier Quotation form).",
		],
		unverified=[
			"Supplier Quotation status 'Stopped' is listed but never set by code.",
			"Supplier Scorecard notification e-mails: flags exist but no sending code was found.",
		],
		sources=[
			ERP + "buying/doctype/request_for_quotation/request_for_quotation.py:62-216, 225-383, 412-515",
			ERP + "buying/doctype/supplier_quotation/supplier_quotation.py:130-222, 242-293, 341-350",
			ERP + "buying/report/supplier_quotation_comparison/",
			ERP + "templates/pages/rfq.py; templates/includes/rfq.js",
		],
	)
	d.blackbox("sup", "Suppliers")
	p = d.pool("co", "Company (ERPNext)", [L_PUR, L_SYS])
	p.start("S0", "Requirement needs quotations", "pur", 0, trigger="conditional")
	p.gw("G_M1", "", "pur", 1)
	p.task(
		"T_RFQ",
		"Create Request for Quotation (items, suppliers)",
		"pur",
		2,
		doctype="Request for Quotation",
		action="Create (Get Items From: Material Request / Opportunity / Possible Supplier, or blank), Save",
		status="-> Draft",
	)
	p.task(
		"S_SC",
		"Check suppliers: scorecard standing, duplicates",
		"sys",
		3,
		type="rule",
		doctype="Request for Quotation",
		action="validate",
		desc="Scorecard 'Prevent RFQs' blocks the supplier; 'Warn RFQs' only warns.",
		config="Supplier Scorecard standings",
	)
	p.boundary("B_SC", "Supplier blocked", "S_SC", trigger="error", side="top", offset=0.85, exception=True)
	p.task("T_RMV", "Remove or replace blocked supplier", "pur", 4, row=1, exception=True, doctype="Request for Quotation", action="Edit draft")
	p.task("T_SUB", "Submit Request for Quotation", "pur", 4, doctype="Request for Quotation", action="Submit", status="Draft -> Submitted")
	p.task(
		"S_SEND",
		"E-mail each supplier with portal link; create portal user",
		"sys",
		5,
		type="service",
		doctype="Request for Quotation, Contact, User",
		action="send_to_supplier (on submit; re-send via Tools > Send Emails to Suppliers)",
		status="Supplier rows quote status -> Pending",
		desc="Creates a website user and contact for new e-mail addresses and adds them as supplier portal users.",
	)
	p.gw("GM_Q", "", "pur", 6)
	p.catch("C_Q", "Supplier quotation arrives", "pur", 7, trigger="message")
	p.gw("G_HOW", "Submitted on the supplier portal?", "pur", 8)
	p.task(
		"T_REVSQ",
		"Review the supplier's draft Supplier Quotation and submit",
		"pur",
		9,
		doctype="Supplier Quotation",
		action="Open draft created by the portal (create_supplier_quotation), Submit",
		status="Draft -> Submitted",
	)
	p.task(
		"T_ENTER",
		"Create Supplier Quotation from the RFQ and submit",
		"pur",
		9,
		row=1,
		doctype="Supplier Quotation",
		action="RFQ > Create > Supplier Quotation (choose supplier), enter rates, Submit",
		status="-> Submitted",
	)
	p.gw("G_HM", "", "pur", 10)
	p.task(
		"S_QS",
		"Update RFQ quote status per supplier",
		"sys",
		11,
		type="service",
		doctype="Request for Quotation",
		status="Supplier row Pending -> Received when every RFQ item is quoted",
	)
	p.gw("G_MORE", "Wait for more quotations?", "pur", 12)
	p.task(
		"T_CMP",
		"Compare offers (Supplier Quotation Comparison report)",
		"pur",
		13,
		doctype="Report: Supplier Quotation Comparison",
		action="Run from RFQ > View or report list",
		desc="Includes draft quotations; expired ones only on request.",
	)
	p.gw("G_SEL", "Acceptable offer?", "pur", 14)
	p.task(
		"T_PO",
		"Create Purchase Order from selected Supplier Quotation(s)",
		"pur",
		15,
		doctype="Purchase Order",
		action="Supplier Quotation > Create > Purchase Order (or PO > Get Items From > Supplier Quotation)",
		desc="One PO can combine several quotations of the same supplier, company and currency (continues in B02).",
	)
	p.end("E_DONE", "Supplier selected (continue in B02)", "pur", 16)
	p.end("E_NONE", "No acceptable offer", "pur", 15, row=1, exception=True)

	p.chain("S0", "G_M1", "T_RFQ", "S_SC", "T_SUB", "S_SEND", "GM_Q", "C_Q", "G_HOW")
	p.seq("B_SC", "T_RMV")
	p.seq("T_RMV", "G_M1", route="up")
	p.seq("G_HOW", "T_REVSQ", "Yes")
	p.seq("G_HOW", "T_ENTER", "No (e-mail / paper)", default=True)
	p.seq("T_REVSQ", "G_HM")
	p.seq("T_ENTER", "G_HM")
	p.chain("G_HM", "S_QS", "G_MORE")
	p.seq("G_MORE", "GM_Q", "Yes", route="up", gap=30)
	p.seq("G_MORE", "T_CMP", "No", default=True)
	p.seq("T_CMP", "G_SEL")
	p.seq("G_SEL", "T_PO", "Yes", default=True)
	p.seq("G_SEL", "E_NONE", "No")
	p.seq("T_PO", "E_DONE")

	d.msg("S_SEND", "sup", "RFQ e-mail + portal link")
	d.msg("sup", "C_Q", "Quotation (portal or e-mail)")
	p.doc("D_SQ", "Supplier Quotation [Submitted]", "pur", 11, 1)
	p.writes("T_REVSQ", "D_SQ")
	return d
