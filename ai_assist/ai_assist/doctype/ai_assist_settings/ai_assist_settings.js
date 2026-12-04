// Copyright (c) 2026, The Tiny App Company and contributors
// For license information, please see license.txt

// Connecting a site is a page of its own now, so this form's job is only to
// point at it. Nobody fetches a key by hand any more: the site asks for its
// own and stores it without a person ever reading it.
//
// What is left here is what the site's owner actually decides: whether calls
// are logged and how long the content is kept. The licence plumbing underneath
// is hidden, because none of it is a question anyone needs to answer.

frappe.ui.form.on("AI Assist Settings", {
	refresh(frm) {
		const connected = !!frm.doc.control_site && !frm.is_new();

		frm.add_custom_button(__("Setup & Status"), () => frappe.set_route("ai-assist-setup"));

		// Until the site is connected nothing answers at all, so that case
		// gets the banner rather than a button someone has to go looking for.
		if (!connected) {
			frm.dashboard.set_headline(
				__("AI Assist is not set up on this site yet.") +
					' <a href="/app/ai-assist-setup">' +
					__("Connect this site") +
					"</a>."
			);
		} else if (frm.doc.model_managed) {
			// The provider boxes are gone on a connected site. Saying so beats
			// leaving someone to wonder whether something broke.
			frm.dashboard.set_headline(
				__(
					"The AI model for this site is supplied with your plan and kept up to date for you."
				) +
					' <a href="/app/ai-assist-setup">' +
					__("Setup & Status") +
					"</a>."
			);
		}
	},
});
