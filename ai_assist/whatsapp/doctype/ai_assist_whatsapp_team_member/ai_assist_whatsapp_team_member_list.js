// Copyright (c) 2026, The Tiny App Company and contributors
// For license information, please see license.txt

frappe.listview_settings["AI Assist WhatsApp Team Member"] = {
	add_fields: ["enabled", "allow_create", "allow_build"],
	get_indicator(doc) {
		if (!cint(doc.enabled)) return [__("Paused"), "gray", "enabled,=,0"];
		if (cint(doc.allow_build)) return [__("Tasks and Builder"), "orange", "allow_build,=,1"];
		if (cint(doc.allow_create))
			return [__("Questions and Tasks"), "green", "allow_create,=,1"];
		return [__("Questions Only"), "blue", "allow_create,=,0"];
	},
};
