// Operator UI: pair a number by QR, hand the tenant their credentials.
frappe.ui.form.on("AI Assist WhatsApp Instance", {
	refresh(frm) {
		if (frm.is_new()) return;
		// The shared number is not ours to link, disconnect or hand out keys
		// for. Its form is about joining it.
		if (frm.doc.shared) return shared_number(frm);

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
			.html(
				`<img src="${frappe.utils.escape_html(
					img
				)}" width="264" height="264" alt="WhatsApp pairing QR">`
			);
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

// ── the shared number ────────────────────────────────────────────────────────
function shared_number(frm) {
	const ask = (method) =>
		frappe
			.call({ method: "ai_assist.whatsapp.shared." + method, freeze: true })
			.then((r) => r.message || {});

	frm.add_custom_button(__("Team Whitelist"), () =>
		frappe.set_route("List", "AI Assist WhatsApp Team Member")
	);
	if (!frm.doc.enabled) {
		frm.set_intro(__("You have stopped using the shared number."), "orange");
		frm.add_custom_button(__("Use The Shared Number"), () =>
			ask("start").then(() => frm.reload_doc())
		).addClass("btn-primary");
		return;
	}

	frm.add_custom_button(__("Join Link"), () => ask("state").then(join_dialog)).addClass(
		"btn-primary"
	);
	frm.add_custom_button(__("New Join Code"), () =>
		frappe.confirm(
			__(
				"Make a new join code? People who have already joined stay joined. The old link stops working for anyone new."
			),
			() => ask("new_code").then(() => frm.reload_doc())
		)
	);
	frm.add_custom_button(__("Stop Using The Shared Number"), () =>
		frappe.confirm(
			__(
				"Stop using the shared number? Everyone who joined it for this company stops being answered there."
			),
			() => ask("stop").then(() => frm.reload_doc())
		)
	);

	const colour =
		{ Connected: "green", Pairing: "orange", Disconnected: "red" }[frm.doc.status] || "gray";
	frm.dashboard.set_headline(
		`<span class="indicator ${colour}">${__(frm.doc.status)}${
			frm.doc.phone_number ? " — +" + frappe.utils.escape_html(frm.doc.phone_number) : ""
		}</span>`
	);
	frm.set_intro(
		__(
			"This is the shared number. Each person sends {0} to it once, from their own phone, and is then answered here if they are on the WhatsApp team list. It only replies, and every reply starts with this site's address: briefings and alerts need a number of your own.",
			[`<b>JOIN ${frappe.utils.escape_html(frm.doc.join_code || "")}</b>`]
		),
		"blue"
	);

	// What this record shows is a copy. Ask once per opening whether it is
	// still true, and redraw only if it was not.
	if (frm.__shared_checked === frm.doc.name) return;
	frm.__shared_checked = frm.doc.name;
	frappe.call({ method: "ai_assist.whatsapp.shared.state" }).then((r) => {
		const now = r.message || {};
		const status = now.connected ? "Connected" : "Disconnected";
		if (status !== frm.doc.status || (now.join_code || "") !== (frm.doc.join_code || ""))
			frm.reload_doc();
	});
}

function join_dialog(res) {
	const esc = frappe.utils.escape_html;
	const team = res.team || [];
	const joined = team.filter((m) => m.joined).length;
	const d = new frappe.ui.Dialog({
		title: __("Send this to your team"),
		fields: [{ fieldtype: "HTML", fieldname: "body" }],
		primary_action_label: __("Copy The Link"),
		primary_action: () => frappe.utils.copy_to_clipboard(res.link),
	});
	d.fields_dict.body.$wrapper.html(`
		<div style="text-align:center">
			${
				res.qr
					? `<img src="${res.qr}" width="220" height="220" alt="${__(
							"Code that opens the chat with the join message typed"
					  )}" style="padding:10px;background:#fff;border-radius:8px">`
					: ""
			}
			<h4 style="margin-top:12px">${esc(res.number || "")}</h4>
			<p class="text-muted">${__(
				"Each person opens this link on their phone and sends the message it types:"
			)}</p>
			<p><b>${esc(res.join_message || "")}</b></p>
			<p><a href="${esc(res.link || "")}" target="_blank" rel="noopener">${esc(res.link || "")}</a></p>
		</div>
		${
			team.length
				? `<p class="text-muted small" style="margin-top:12px">${__(
						"{0} of {1} people on the team list have joined.",
						[joined, team.length]
				  )}</p>
				<table class="table table-bordered small"><tbody>${team
					.map(
						(m) =>
							`<tr><td>${esc(m.member_name)}</td><td>${
								m.joined
									? `<span class="indicator green">${__("Joined")}</span>`
									: `<span class="indicator gray">${__("Not yet")}</span>`
							}</td></tr>`
					)
					.join("")}</tbody></table>`
				: `<p class="text-muted small" style="margin-top:12px">${__(
						"Nobody is on the WhatsApp team list yet. Joining lets nobody in by itself: add each person there."
				  )}</p>`
		}`);
	d.show();
}
