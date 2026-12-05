// Copyright (c) 2026, The Tiny App Company and contributors
// For license information, please see license.txt

frappe.ui.form.on("AI Assist Briefing", {
	refresh(frm) {
		frm.set_query("send_to", () => ({ filters: { enabled: 1 } }));
		if (frm.is_new()) {
			frm.set_intro(
				__(
					"Write a question once and choose when. The answer is sent to this person's WhatsApp each time, with what they are allowed to see. Each answer uses credits like any other question, unless it is one of the instant ones."
				),
				"blue"
			);
			return;
		}
		frm.add_custom_button(__("Send Now"), () => {
			if (frm.is_dirty()) {
				frappe.msgprint(__("Save it first."));
				return;
			}
			frappe.call({
				method: "ai_assist.ai_assist.doctype.ai_assist_briefing.ai_assist_briefing.send_now",
				args: { name: frm.doc.name },
				freeze: true,
				callback(r) {
					if (!r.message) return;
					frappe.show_alert({
						message: __("On its way to {0}. This page will show how it went.", [
							r.message.to,
						]),
						indicator: "green",
					});
					setTimeout(() => frm.reload_doc(), 15000);
				},
			});
		});
	},
});
