frappe.listview_settings["Cheque"] = {
	add_fields: ["status", "due_date", "cheque_type", "amount"],
	get_indicator(doc) {
		const colors = {
			"In Hand": "blue",
			"In Collection": "orange",
			Collected: "green",
			Returned: "red",
			Endorsed: "purple",
			"Given Back": "gray",
			Issued: "blue",
			Cleared: "green",
			Cancelled: "red",
		};
		// The statuses in which a cheque past its due date is overdue (cheque.OVERDUE_STATUSES): a received one still to be
		// cashed, an issued one not yet cleared.
		const overdue = { Received: ["In Hand", "Returned"], Issued: ["Issued"] };
		const open = (overdue[doc.cheque_type] || []).includes(doc.status);
		if (
			doc.docstatus === 1 &&
			open &&
			doc.due_date &&
			doc.due_date < frappe.datetime.get_today()
		) {
			return [__("Overdue"), "red", `status,=,${doc.status}`];
		}
		return [__(doc.status), colors[doc.status] || "gray", `status,=,${doc.status}`];
	},
};
