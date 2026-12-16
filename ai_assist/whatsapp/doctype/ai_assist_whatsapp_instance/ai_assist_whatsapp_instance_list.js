// No spare phone to link? The shared number is the other way in.
frappe.listview_settings["AI Assist WhatsApp Instance"] = {
	onload(listview) {
		if (!frappe.user.has_role("System Manager")) return;
		listview.page.add_inner_button(__("Use The Shared Number"), () =>
			frappe.confirm(
				__(
					"Use the shared number? It is one WhatsApp number kept connected for you, so there is nothing to scan. Each person joins it once with a code. It only replies: briefings and alerts need a number of your own."
				),
				() =>
					frappe
						.call({ method: "ai_assist.whatsapp.shared.start", freeze: true })
						.then((r) => {
							const name = (r.message || {}).instance;
							if (name)
								frappe.set_route("Form", "AI Assist WhatsApp Instance", name);
						})
			)
		);
	},
};
