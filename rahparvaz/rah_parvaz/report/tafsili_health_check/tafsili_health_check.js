frappe.query_reports["Tafsili Health Check"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date" },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
		{
			fieldname: "check",
			label: __("Check"),
			fieldtype: "Select",
			options: [
				{ value: "", label: "" },
				{
					value: "postings_outside_rules",
					label: __("Postings outside the current rules"),
				},
				{ value: "party_vs_leaf", label: __("Party and Tafsili account disagree") },
				{ value: "masters_without_leaf", label: __("Masters without a Tafsili account") },
				{ value: "leaves_without_master", label: __("Tafsili accounts without a master") },
				{ value: "duplicate_titles", label: __("Duplicate Tafsili titles") },
				{ value: "master_state", label: __("Master and Tafsili account state differ") },
				{ value: "system_accounts", label: __("System accounts with a mandatory layer") },
				{ value: "contrary_balances", label: __("Balances against the account's nature") },
				{
					value: "dormant_with_balance",
					label: __("Disabled Tafsili accounts with a balance"),
				},
				{ value: "foreign_groups", label: __("Groups of another company in a layer") },
				{
					value: "unbalanced_cancellations",
					label: __("Cancellations that do not net to zero"),
				},
				{ value: "refusals", label: __("Recent refusals") },
			],
		},
	],
};
