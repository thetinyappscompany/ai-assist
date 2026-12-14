// Copyright (c) 2026, The Tiny App Company and contributors
// For license information, please see license.txt

// The whitelist form. It says in one line what this entry does, because the
// boxes on their own do not: "Active" with a disabled user answers nobody, and
// that is the case someone is most likely to be puzzled by.

frappe.ui.form.on("WhatsApp Team Member", {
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

	// The person's number is usually on record already. Choosing them offers
	// it, with where it came from, and an administrator saves it or corrects it.
	// Something already typed is left alone; something this form filled in
	// itself is replaced when a different person is chosen.
	async user(frm) {
		if (!frm.is_new()) return;
		const mine = frm.filled_in || {};
		const free = (field) => !frm.doc[field] || frm.doc[field] === mine[field];
		if (!frm.doc.user) {
			for (const field of ["member_name", "phone"])
				if (frm.doc[field] && frm.doc[field] === mine[field]) frm.set_value(field, "");
			frm.set_intro("");
			return;
		}
		const user = frm.doc.user;
		const { message: found } = await frappe.call({
			method: "ai_assist.whatsapp.doctype.whatsapp_team_member.whatsapp_team_member.details_for",
			args: { user },
		});
		if (!found || frm.doc.user !== user) return;
		frm.filled_in = {};
		if (free("member_name") && found.member_name) {
			frm.filled_in.member_name = found.member_name;
			await frm.set_value("member_name", found.member_name);
		}
		const from =
			found.source === "Employee" ? __("their employee record") : __("their user profile");
		const number_is_free = free("phone");
		frm.set_intro("");
		if (found.taken_by) {
			if (number_is_free && frm.doc.phone) await frm.set_value("phone", "");
			frm.set_intro(
				__("The number on {0} is already on this list, for {1}.", [from, found.taken_by]),
				"orange"
			);
		} else if (found.phone && number_is_free) {
			frm.filled_in.phone = found.phone;
			await frm.set_value("phone", found.phone);
			frm.set_intro(
				__("+{0} was taken from {1}. Check it is the number they use on WhatsApp.", [
					found.phone,
					from,
				]),
				"blue"
			);
		} else if (!found.phone && number_is_free) {
			if (frm.doc.phone) await frm.set_value("phone", "");
			frm.set_intro(
				found.unreadable
					? __(
							"The number on {0} is not a full mobile number, so type it here with the country code.",
							[from]
					  )
					: __(
							"There is no mobile number on this person's user profile or employee record, so type it here."
					  ),
				"orange"
			);
		}
	},

	phone(frm) {
		// Show the number as it will be stored, so a missing country code is seen now.
		const digits = (frm.doc.phone || "").replace(/\D/g, "").replace(/^0+/, "");
		if (digits && digits !== frm.doc.phone) frm.set_value("phone", digits);
	},
});
