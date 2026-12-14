// Copyright (c) 2026, The Tiny App Company and contributors
// For license information, please see license.txt

const TEAM = "ai_assist.whatsapp.doctype.whatsapp_team_member.whatsapp_team_member.";

// Most of a team's numbers are on record already. This offers everyone who has
// a number and is not on the list yet, ticked, for an administrator to add in
// one go. Nobody is added without being shown here first.
async function add_from_users(listview) {
	const { message } = await frappe.call({ method: TEAM + "people_to_add" });
	const ready = (message && message.ready) || [];
	const without = (message && message.without_a_number) || [];
	const missing = without.length
		? __("No usable mobile number on record for: {0}.", [
				frappe.utils.escape_html(without.join(", ")),
		  ])
		: "";
	if (!ready.length) {
		frappe.msgprint({
			title: __("Nobody to add"),
			message:
				__(
					"Everyone with a mobile number on their user profile or employee record is on the list already."
				) + (missing ? "<br><br>" + missing : ""),
			indicator: "blue",
		});
		return;
	}
	const dialog = new frappe.ui.Dialog({
		title: __("Add From Users"),
		fields: [
			{
				fieldtype: "HTML",
				options: `<p class="text-muted">${__(
					"These people have a mobile number on their user profile or employee record and are not on the list yet. Untick anyone you do not want answered on WhatsApp."
				)}</p>`,
			},
			{
				fieldname: "users",
				fieldtype: "MultiCheck",
				columns: 1,
				options: ready.map((p) => ({
					label: `${frappe.utils.escape_html(
						p.member_name
					)} · +${frappe.utils.escape_html(p.phone)} · ${
						p.source === "Employee" ? __("employee record") : __("user profile")
					}`,
					value: p.user,
					checked: 1,
				})),
			},
			{
				fieldname: "allow_create",
				fieldtype: "Check",
				label: __("They can also give tasks"),
				description: __(
					"Off: they can ask questions only. You can change this for each person afterwards."
				),
			},
			{ fieldtype: "HTML", options: missing ? `<p class="text-muted">${missing}</p>` : "" },
		],
		primary_action_label: __("Add To Whitelist"),
		async primary_action(values) {
			if (!(values.users || []).length) {
				frappe.show_alert({ message: __("Nobody is ticked."), indicator: "orange" });
				return;
			}
			dialog.disable_primary_action();
			try {
				const { message: done } = await frappe.call({
					method: TEAM + "add_people",
					args: { users: values.users, allow_create: values.allow_create ? 1 : 0 },
				});
				dialog.hide();
				const added = (done && done.added) || [];
				const skipped = (done && done.skipped) || [];
				if (added.length)
					frappe.show_alert(
						{
							message: __("{0} added to the whitelist.", [added.length]),
							indicator: "green",
						},
						7
					);
				if (skipped.length)
					frappe.msgprint({
						title: __("Not added"),
						message: skipped
							.map(
								(s) =>
									`<b>${frappe.utils.escape_html(
										s.member_name
									)}</b>: ${frappe.utils.escape_html(s.why)}`
							)
							.join("<br>"),
						indicator: "orange",
					});
				listview.refresh();
			} catch (e) {
				dialog.enable_primary_action();
			}
		},
	});
	dialog.show();
}

frappe.listview_settings["WhatsApp Team Member"] = {
	onload(listview) {
		if (!frappe.user.has_role("System Manager")) return;
		listview.page.add_inner_button(__("Add From Users"), () => add_from_users(listview));
	},
	add_fields: ["enabled", "allow_create", "allow_build"],
	get_indicator(doc) {
		if (!cint(doc.enabled)) return [__("Paused"), "gray", "enabled,=,0"];
		if (cint(doc.allow_build)) return [__("Tasks and Builder"), "orange", "allow_build,=,1"];
		if (cint(doc.allow_create))
			return [__("Questions and Tasks"), "green", "allow_create,=,1"];
		return [__("Questions Only"), "blue", "allow_create,=,0"];
	},
};
