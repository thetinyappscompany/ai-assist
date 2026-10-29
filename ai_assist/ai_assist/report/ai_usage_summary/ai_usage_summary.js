// Copyright (c) 2026, The Tiny App Company and contributors
// For license information, please see license.txt

frappe.query_reports["AI Usage Summary"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.add_days(frappe.datetime.get_today(), -30),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "group_by",
			label: __("Group By"),
			fieldtype: "Select",
			// Model is omitted for anyone who is not an TTAC Operator; the
			// server refuses it too, so this is convenience, not the control.
			options: frappe.user_roles.includes("TTAC Operator")
				? ["User", "Model", "Channel", "Day", "Agent"]
				: ["User", "Channel", "Day", "Agent"],
			default: "User",
			reqd: 1,
		},
		{ fieldname: "user", label: __("User"), fieldtype: "Link", options: "User" },
		{
			fieldname: "channel",
			label: __("Channel"),
			fieldtype: "Select",
			options: ["", "Desk", "WhatsApp", "API", "Background"],
		},
		{
			fieldname: "model",
			label: __("Model"),
			fieldtype: "Data",
			// Which model answered is ours to know, not the customer's.
			hidden: !frappe.user_roles.includes("TTAC Operator"),
		},
	],

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		// An unpriced call reads as a free one, which is the single most
		// misleading thing this report could do — flag it rather than hide it.
		if (column.fieldname === "unrated" && data && data.unrated > 0) {
			value = `<span style="color:var(--text-on-orange,#9c4d16)">${value}</span>`;
		}
		if (column.fieldname === "failed" && data && data.failed > 0) {
			value = `<span style="color:var(--text-on-orange,#9c4d16)">${value}</span>`;
		}
		return value;
	},
};
