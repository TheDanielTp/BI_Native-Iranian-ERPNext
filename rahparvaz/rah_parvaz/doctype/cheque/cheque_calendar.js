// Cheques on their due dates; the colour is the status.
frappe.views.calendar["Cheque"] = {
	field_map: {
		start: "due_date",
		end: "due_date",
		id: "name",
		title: "title",
		allDay: "allDay",
		color: "color",
	},
	get_events_method: "rahparvaz.cheque.reports.calendar_events",
	order_by: "due_date",
};
