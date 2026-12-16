// Copyright (c) 2026, The Tiny App Company and contributors
// For license information, please see license.txt

// The whitelist form. It says in one line what this entry does, because the
// boxes on their own do not: "Active" with a disabled user answers nobody, and
// that is the case someone is most likely to be puzzled by.

frappe.ui.form.on("AI Assist WhatsApp Team Member", {
	refresh(frm) {
		if (frm.is_new()) {
			frm.dashboard.set_headline(
				__(
					"This number will be answered with the permissions of the user you choose, and nobody else's."
				)
			);
			return;
		}
		frappe.db.get_value("User", frm.doc.user, "enabled").then((r) => {
			const user_on = cint((r.message || {}).enabled);
			let colour = "green";
			let text = frm.doc.allow_create
				? __("Answered as {0}. Can ask questions and give tasks.", [frm.doc.user])
				: __("Answered as {0}. Can ask questions only.", [frm.doc.user]);
			if (!cint(frm.doc.enabled)) {
				colour = "gray";
				text = __("Paused. This number gets the holding text only.");
			} else if (!user_on) {
				colour = "red";
				text = __("{0} is disabled in ERPNext, so this number is not answered.", [
					frm.doc.user,
				]);
			}
			// The number is this entry's name, so the form does not repeat it as
			// a field. Say it here, where the eye lands first.
			frm.dashboard.set_headline(
				`<span class="indicator ${colour}">+${frappe.utils.escape_html(
					frm.doc.phone
				)} · ${frappe.utils.escape_html(text)}</span>`
			);
		});
	},

	phone(frm) {
		// Show the number as it will be stored, so a missing country code is seen now.
		const digits = (frm.doc.phone || "").replace(/\D/g, "").replace(/^0+/, "");
		if (digits && digits !== frm.doc.phone) frm.set_value("phone", digits);
	},
});
