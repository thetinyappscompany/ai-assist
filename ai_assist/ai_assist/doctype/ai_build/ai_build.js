// The review screen. A change set is only as safe as the diff somebody reads
// before saying yes, so this form is mostly that diff: per step, the fields
// that move, old value beside new. Nothing here writes; the buttons call the
// engine, which is where the rights and the risk ceiling are enforced.

frappe.ui.form.on("AI Build", {
	refresh(frm) {
		// A set that has been applied, taken back or thrown away is history:
		// editing it would describe a change that never happened that way.
		if (!["Draft", "Ready"].includes(frm.doc.status)) frm.disable_save();
		render_diff(frm);
		frm.page.clear_primary_action();
		frm.page.clear_secondary_action();

		if (["Ready", "Failed"].includes(frm.doc.status)) {
			frm.page.set_primary_action(__("Apply to this ERP"), () => confirm_apply(frm));
			frm.add_custom_button(__("Discard"), () => {
				frappe.confirm(
					__("Throw this change away? Nothing has been applied, so nothing is undone."),
					() => {
						frappe.call({
							method: "ai_assist.builder.api.discard",
							args: { name: frm.doc.name },
							freeze: true,
							callback: () => frm.reload_doc(),
						});
					}
				);
			});
		}

		if (frm.doc.status === "Applied") {
			frm.add_custom_button(__("Take it back"), () => {
				frappe.confirm(
					__("Put everything back the way it was before this change?"),
					() => {
						frappe.call({
							method: "ai_assist.builder.api.revert",
							args: { name: frm.doc.name },
							freeze: true,
							freeze_message: __("Putting it back..."),
							callback: () => frm.reload_doc(),
						});
					}
				);
			});
		}

		const colour = { Safe: "green", Careful: "orange", Code: "red" }[frm.doc.risk];
		if (colour) frm.page.set_indicator(__(frm.doc.risk), colour);
	},
});

function confirm_apply(frm) {
	const warning =
		{
			Safe: __("This only adds a way to look at data you already have."),
			Careful: __(
				"This changes how the ERP behaves for everyone who uses it. You can take it back."
			),
			Code: __("This one runs code on your site. Read every step before you apply it."),
		}[frm.doc.risk] || "";

	frappe.confirm(`${frappe.utils.escape_html(frm.doc.title)}<br><br>${warning}`, () => {
		frappe.call({
			method: "ai_assist.builder.api.apply",
			args: { name: frm.doc.name, channel: "Desk" },
			freeze: true,
			freeze_message: __("Applying..."),
			callback: (r) => {
				if (r.message && r.message.ok) {
					frappe.show_alert({ message: __("Done. It is live."), indicator: "green" });
				}
				frm.reload_doc();
			},
		});
	});
}

function value_cell(v) {
	if (v === null || v === undefined || v === "")
		return `<span class="text-muted">${__("not set")}</span>`;
	const text = typeof v === "object" ? JSON.stringify(v, null, 1) : String(v);
	return `<code style="white-space:pre-wrap">${frappe.utils.escape_html(text)}</code>`;
}

function render_diff(frm) {
	const wrapper = frm.get_field("diff_html").$wrapper;
	wrapper.html(`<div class="text-muted">${__("Reading the change...")}</div>`);

	frappe.call({
		method: "ai_assist.builder.api.review",
		args: { name: frm.doc.name },
		callback: (r) => {
			const data = r.message;
			if (!data || !data.steps || !data.steps.length) {
				wrapper.html(`<div class="text-muted">${__("No steps.")}</div>`);
				return;
			}
			const verb = { Create: __("Add"), Update: __("Change"), Delete: __("Remove") };
			const html = data.steps
				.map((step) => {
					const target = frappe.utils.escape_html(
						[step.doctype, step.name].filter(Boolean).join(" ")
					);
					const rows = (step.changes || [])
						.map(
							(c) => `
					<tr>
						<td style="width:22%"><b>${frappe.utils.escape_html(c.field)}</b></td>
						<td style="width:39%">${value_cell(c.from)}</td>
						<td style="width:39%">${value_cell(c.to)}</td>
					</tr>`
						)
						.join("");
					const state =
						step.state && step.state !== "Pending"
							? ` <span class="text-muted">(${frappe.utils.escape_html(
									step.state
							  )})</span>`
							: "";
					return `
					<div class="mb-4">
						<div class="mb-2">
							<b>${step.idx}. ${verb[step.action] || step.action} ${target}</b>${state}
							<div class="text-muted">${frappe.utils.escape_html(step.note || "")}</div>
						</div>
						<table class="table table-bordered table-sm" style="font-size:12px">
							<thead><tr>
								<th>${__("Field")}</th><th>${__("Now")}</th><th>${__("After")}</th>
							</tr></thead>
							<tbody>${
								rows ||
								`<tr><td colspan="3" class="text-muted">${__(
									"No field changes."
								)}</td></tr>`
							}</tbody>
						</table>
					</div>`;
				})
				.join("");
			wrapper.html(html);
		},
	});
}
