// Copyright (c) 2026, The Tiny App Company and contributors
// For license information, please see license.txt

// A contact is anyone who has written to this number. Whether the assistant
// answers them is decided on the team whitelist, not here, so this form says
// which it is and offers the one click that changes it.

frappe.ui.form.on("AI Assist WhatsApp Contact", {
	refresh(frm) {
		if (frm.is_new() || !frappe.user.has_role("System Manager")) return;

		frappe
			.call({
				method: "ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member.ai_assist_whatsapp_team_member.status_for",
				args: { phone: frm.doc.phone },
			})
			.then((r) => {
				const m = r.message || {};
				if (m.name) {
					const what = !cint(m.enabled)
						? __("On the team whitelist, paused.")
						: cint(m.allow_create)
						? __("On the team whitelist as {0}: questions and tasks.", [m.user])
						: __("On the team whitelist as {0}: questions only.", [m.user]);
					frm.dashboard.set_headline(
						`<span class="indicator ${
							cint(m.enabled) ? "green" : "gray"
						}">${frappe.utils.escape_html(
							what
						)}</span> <a href="/app/ai-assist-whatsapp-team-member/${encodeURIComponent(
							m.name
						)}">${__("Open")}</a>`
					);
					return;
				}
				frm.dashboard.set_headline(
					`<span class="indicator gray">${__(
						"Not on the team whitelist. The assistant does not answer this number."
					)}</span>`
				);
				frm.add_custom_button(__("Add To Team Whitelist"), () => {
					frappe.new_doc("AI Assist WhatsApp Team Member", {
						phone: frm.doc.phone,
						member_name: frm.doc.full_name || frm.doc.push_name || "",
					});
				});
			});
	},
});
