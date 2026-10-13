// Copyright (c) 2026, Reformiqo and contributors
// For license information, please see license.txt

// The Licence section is where someone lands when nothing is answering, so it
// has to say what to do rather than only what is wrong. Everything here is
// about one question: where does the key come from.

frappe.ui.form.on("AI Assist Settings", {
	refresh(frm) {
		frappe.call({ method: "ai_assist.ai.licence.portal_url" }).then((r) => {
			const url = r.message;
			if (!url) return;

			frm.add_custom_button(__("Get an API Key"), () => window.open(url, "_blank"));

			// With no key nothing answers at all, so that case gets the banner
			// rather than a button someone has to go looking for.
			if (!frm.doc.control_token) {
				frm.dashboard.set_headline(
					__("AI Assist is not answering yet. It has no API key.") +
						` <a href="${frappe.utils.escape_html(url)}" target="_blank">` +
						__("Generate one") +
						"</a>."
				);
			}
		});
	},
});
