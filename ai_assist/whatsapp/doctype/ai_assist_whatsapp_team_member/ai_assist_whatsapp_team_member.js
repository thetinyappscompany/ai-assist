// Copyright (c) 2026, The Tiny App Company and contributors
// For license information, please see license.txt

// The whitelist form. It says in one line what this entry does, because the
// boxes on their own do not: "Active" with a disabled user answers nobody, and
// that is the case someone is most likely to be puzzled by.

const DETAILS =
	"ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member.ai_assist_whatsapp_team_member.details_for";

// What a person's roles amount to, in a line. The roles decide what is seen
// and created on every message; this says so where the entry is made.
function roles_line(found, starting) {
	const roles = found.roles || [];
	const shown = roles.slice(0, 6).map((r) => frappe.utils.escape_html(__(r)));
	if (roles.length > 6) shown.push(__("and {0} more", [roles.length - 6]));
	const named = roles.length ? __("Roles: {0}.", [shown.join(", ")]) : __("No roles yet.");
	if (!starting) {
		return named + " " + __("On WhatsApp they see and create only what these roles allow.");
	}
	return (
		named +
		" " +
		(found.can_give_tasks
			? __("These let them create documents, so Can Give Tasks is on.")
			: __("None of these can create documents, so Can Give Tasks is off."))
	);
}

// Builder itself refuses anyone without the role, so the box would do nothing.
function show_what_roles_allow(frm, found) {
	frm.set_df_property("allow_build", "read_only", found.can_build ? 0 : 1);
	frm.set_df_property(
		"allow_build",
		"label",
		found.can_build
			? __("Can Change How The ERP Works")
			: __("Can Change How The ERP Works (needs the System Manager or AI Builder role)")
	);
}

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
		frappe.call({ method: DETAILS, args: { user: frm.doc.user } }).then((r) => {
			const found = r.message;
			if (!found || !found.roles) return;
			show_what_roles_allow(frm, found);
			frm.set_intro("");
			frm.set_intro(roles_line(found, false), "blue");
		});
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

	// The person's user is where an entry starts: their name and number come
	// from their profile, and what they may do from their roles. All of it is
	// offered for an administrator to save or correct. A name or number typed
	// by hand is left alone; one this form filled in itself is replaced when a
	// different person is chosen.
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
		const { message: found } = await frappe.call({ method: DETAILS, args: { user } });
		if (!found || !found.roles || frm.doc.user !== user) return;
		frm.filled_in = {};
		if (free("member_name") && found.member_name) {
			frm.filled_in.member_name = found.member_name;
			await frm.set_value("member_name", found.member_name);
		}
		// One notice, because the form shows only the last one it is given.
		const number_is_free = free("phone");
		let about_number = "";
		let colour = "blue";
		if (found.taken_by) {
			if (number_is_free && frm.doc.phone) await frm.set_value("phone", "");
			about_number = __(
				"The number on their user profile is already on this list, for {0}.",
				[frappe.utils.escape_html(found.taken_by)]
			);
			colour = "orange";
		} else if (found.phone && number_is_free) {
			frm.filled_in.phone = found.phone;
			await frm.set_value("phone", found.phone);
			about_number = __(
				"+{0} was taken from their user profile. Check it is the number they use on WhatsApp.",
				[found.phone]
			);
		} else if (!found.phone && number_is_free) {
			if (frm.doc.phone) await frm.set_value("phone", "");
			about_number = found.unreadable
				? __(
						"The Mobile No on their user profile is not a full mobile number, so type it here with the country code."
				  )
				: __("There is no Mobile No on their user profile, so type the number here.");
			colour = "orange";
		}
		show_what_roles_allow(frm, found);
		await frm.set_value("allow_create", found.can_give_tasks ? 1 : 0);
		if (!found.can_build && cint(frm.doc.allow_build)) await frm.set_value("allow_build", 0);
		frm.set_intro("");
		frm.set_intro(
			[about_number, roles_line(found, true)].filter(Boolean).join("<br>"),
			colour
		);
	},

	phone(frm) {
		// Show the number as it will be stored, so a missing country code is seen now.
		const digits = (frm.doc.phone || "").replace(/\D/g, "").replace(/^0+/, "");
		if (digits && digits !== frm.doc.phone) frm.set_value("phone", digits);
	},
});
