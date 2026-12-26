frappe.listview_settings["Cheque"] = {
	add_fields: ["status", "due_date", "agreement_date", "nature", "cheque_type", "amount"],
	get_indicator(doc) {
		const colors = {
			"In Hand": "blue",
			"In Collection": "orange",
			Collected: "green",
			Returned: "red",
			"In Legal Action": "red",
			"Written Off": "darkgrey",
			Endorsed: "purple",
			"Given Back": "gray",
			Issued: "blue",
			Cleared: "green",
			Cancelled: "red",
		};
		// The statuses in which a cheque past its date is overdue (cheque.OVERDUE_STATUSES): a received one still to be
		// cashed, an issued one not yet cleared. The date the parties agreed on comes before the due date; a cheque held as
		// a guarantee is not to be cashed.
		const overdue = { Received: ["In Hand", "Returned"], Issued: ["Issued"] };
		const open = (overdue[doc.cheque_type] || []).includes(doc.status);
		const expected = doc.agreement_date || doc.due_date;
		if (
			doc.docstatus === 1 &&
			open &&
			doc.nature !== "Guarantee" &&
			expected &&
			expected < frappe.datetime.get_today()
		) {
			return [__("Overdue"), "red", `status,=,${doc.status}`];
		}
		return [__(doc.status), colors[doc.status] || "gray", `status,=,${doc.status}`];
	},
};
