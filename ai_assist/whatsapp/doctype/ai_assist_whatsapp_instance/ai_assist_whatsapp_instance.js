// Operator UI: pair a number by QR, hand the tenant their credentials.
frappe.ui.form.on("AI Assist WhatsApp Instance", {
	refresh(frm) {
		if (frm.is_new()) return;

		if (frm.doc.status !== "Connected") {
			frm.add_custom_button(__("Pair Number"), () => pair(frm)).addClass("btn-primary");
		} else {
			frm.add_custom_button(__("Disconnect"), () =>
				frappe.confirm(
					__("Unlink this WhatsApp number? The client stops sending and receiving."),
					() =>
						frappe
							.call({
								method: "ai_assist.whatsapp.api.logout",
								args: { instance: frm.doc.name },
							})
							.then(() => frm.reload_doc())
				)
			);
		}
		frm.add_custom_button(__("Show Client Credentials"), () => showCredentials(frm));
		// Who this number takes questions and tasks from is one list, not a
		// setting on each contact, and this is the form people look for it on.
		frm.add_custom_button(__("Team Whitelist"), () =>
			frappe.set_route("List", "AI Assist WhatsApp Team Member")
		);

		const colour =
			{ Connected: "green", Pairing: "orange", Disconnected: "red" }[frm.doc.status] ||
			"gray";
		frm.dashboard.set_headline(
			`<span class="indicator ${colour}">${__(frm.doc.status)}${
				frm.doc.phone_number ? " — " + frappe.utils.escape_html(frm.doc.phone_number) : ""
			}</span>`
		);
	},
});

function pair(frm) {
	frappe.dom.freeze(__("Starting session…"));
	frappe
		.call({ method: "ai_assist.whatsapp.api.pair", args: { instance: frm.doc.name } })
		.then((r) => {
			frappe.dom.unfreeze();
			const qr = (r.message || {}).qr;
			frm.__wa_qr_image = (r.message || {}).qr_image;
			if (!qr) {
				frappe.msgprint(__("No QR returned — check that the gateway service is running."));
				return;
			}
			showQR(frm, qr);
		})
		.catch(() => frappe.dom.unfreeze());
}

function showQR(frm, qr) {
	// Rendered client-side from the pairing string; nothing is sent to a third party.
	const d = new frappe.ui.Dialog({
		title: __("Scan with WhatsApp"),
		fields: [{ fieldtype: "HTML", fieldname: "qr" }],
		primary_action_label: __("Done"),
		primary_action: () => {
			d.hide();
			frm.reload_doc();
		},
	});
	d.fields_dict.qr.$wrapper.html(`
		<div style="text-align:center">
			<div id="wa-qr" style="display:inline-block;padding:12px;background:#fff;border-radius:8px"></div>
			<p class="text-muted" style="margin-top:12px">
				${__("WhatsApp → Settings → Linked Devices → Link a Device")}
			</p>
			<p class="text-muted small">${__("This window updates when the scan succeeds.")}</p>
		</div>`);
	const img = frm.__wa_qr_image;
	if (img) {
		d.fields_dict.qr.$wrapper
			.find("#wa-qr")
			.html(`<img src="${img}" width="264" height="264" alt="WhatsApp pairing QR">`);
	} else {
		d.fields_dict.qr.$wrapper.find("#wa-qr").text(qr);
	}
	d.show();

	// Poll until the session flips to Connected, then close.
	const poll = setInterval(() => {
		frappe.db.get_value("AI Assist WhatsApp Instance", frm.doc.name, "status").then((r) => {
			if ((r.message || {}).status === "Connected") {
				clearInterval(poll);
				d.hide();
				frappe.show_alert({ message: __("WhatsApp connected"), indicator: "green" });
				frm.reload_doc();
			}
		});
	}, 3000);
	d.onhide = () => clearInterval(poll);
}

function showCredentials(frm) {
	frappe
		.call({
			method: "ai_assist.whatsapp.api.client_credentials",
			args: { instance: frm.doc.name },
		})
		.then((r) => {
			const c = r.message || {};
			const base = window.location.origin;
			frappe.msgprint({
				title: __("Client Credentials"),
				indicator: "blue",
				message: `
				<p>${__("Give these to the client site. The secret is shown here only.")}</p>
				<table class="table table-bordered small">
					<tr><td><b>Gateway URL</b></td><td><code>${base}</code></td></tr>
					<tr><td><b>Instance</b></td><td><code>${frappe.utils.escape_html(frm.doc.name)}</code></td></tr>
					<tr><td><b>API Key</b></td><td><code>${frappe.utils.escape_html(c.api_key || "")}</code></td></tr>
					<tr><td><b>API Secret</b></td><td><code>${frappe.utils.escape_html(
						c.api_secret || ""
					)}</code></td></tr>
					<tr><td><b>Webhook Secret</b></td><td><code>${frappe.utils.escape_html(
						c.webhook_secret || ""
					)}</code></td></tr>
				</table>
				<p class="text-muted small">${__("Send a message:")}</p>
				<pre style="white-space:pre-wrap">curl -X POST ${base}/api/method/ai_assist.whatsapp.api.send \\
  -H "X-WA-Key: ${frappe.utils.escape_html(c.api_key || "")}" \\
  -H "X-WA-Secret: &lt;secret&gt;" \\
  -H "Content-Type: application/json" \\
  -d '{"to":"919999999999","text":"Hello from ERPNext"}'</pre>`,
			});
		});
}
