// Copyright (c) 2026, The Tiny App Company and contributors
// For license information, please see license.txt

function offer_fields(frm) {
	if (!frm.doc.document_type) {
		frm.set_df_property("field", "options", [""]);
		return;
	}
	frappe.call({
		method: "ai_assist.ai_assist.doctype.ai_assist_alert.ai_assist_alert.fields_for",
		args: { doctype: frm.doc.document_type },
		callback(r) {
			frm.set_df_property(
				"field",
				"options",
				[{ value: "", label: "" }].concat(r.message || [])
			);
		},
	});
}

frappe.ui.form.on("AI Assist Alert", {
	setup(frm) {
		// Only the documents alerts listen to are offered. Until the list has
		// arrived nothing is, so a kind that would never fire cannot be picked.
		frm.watchable = [];
		frm.set_query("document_type", () => ({
			filters: { name: ["in", frm.watchable.length ? frm.watchable : [""]] },
		}));
		frappe.call({
			method: "ai_assist.ai_assist.doctype.ai_assist_alert.ai_assist_alert.watchable",
			callback(r) {
				frm.watchable = r.message || [];
			},
		});
		frm.set_query("recipients", () => ({ filters: { enabled: 1 } }));
	},
	refresh(frm) {
		offer_fields(frm);
		if (frm.is_new()) {
			frm.set_intro(
				__(
					"Choose one of the everyday business documents and what happens to it, and who should hear. They get a WhatsApp message the moment it happens. No credits are used."
				),
				"blue"
			);
			return;
		}
		frm.add_custom_button(__("Send a Test"), () => {
			if (frm.is_dirty()) {
				frappe.msgprint(__("Save it first."));
				return;
			}
			frappe.call({
				method: "ai_assist.ai_assist.doctype.ai_assist_alert.ai_assist_alert.send_test",
				args: { name: frm.doc.name },
				freeze: true,
				callback(r) {
					const out = r.message || {};
					if (out.told) {
						frappe.show_alert({
							message: __("Sent to {0} about {1}.", [
								out.told === 1 ? __("one person") : __("{0} people", [out.told]),
								out.about,
							]),
							indicator: "green",
						});
					} else {
						frappe.msgprint({
							title: __("Nothing was sent"),
							message: out.problem || __("Nobody on the list could be told."),
							indicator: "orange",
						});
					}
					frm.reload_doc();
				},
			});
		});
	},
	document_type(frm) {
		frm.set_value("field", "");
		offer_fields(frm);
	},
});
